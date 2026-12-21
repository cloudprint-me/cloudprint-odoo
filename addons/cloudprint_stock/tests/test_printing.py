import base64
import os
from unittest.mock import patch
from uuid import uuid4

import requests
from odoo import Command
from odoo.exceptions import AccessError, LockError, UserError
from odoo.tests import TransactionCase, new_test_user

from ..config import Endpoints
from .common import PRINTER, RECEIPT, make_picking, printer, response


class TestPrinting(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.enterClassContext(
            patch.dict(
                os.environ,
                CLOUDPRINT_MODE="demo",
                CLOUDPRINT_CONNECTOR_API="http://connector:8193",
                CLOUDPRINT_CONNECTOR_PUBLIC="http://127.0.0.1:8193",
            )
        )
        cls.endpoints = Endpoints(cls.env)
        cls.company = cls.env.company
        cls.company.write(
            {
                "cp_link_id": "a" * 48,
                "cp_link_secret": "b" * 64,
                "cp_link_demo": True,
                "cp_endpoint_key": cls.endpoints.key,
                "cp_account_id": "warehouse",
                "cp_default_printer": PRINTER,
            }
        )
        cls.worker = new_test_user(cls.env, login="picker", groups="stock.group_stock_user")
        cls.other = new_test_user(cls.env, login="packer", groups="stock.group_stock_user")
        cls.picking = make_picking(cls.company).with_user(cls.worker)

    def setUp(self):
        super().setUp()
        self.device = printer()
        self.receipt = response({"print_job_id": RECEIPT, "printer_id": PRINTER.upper()}, 201)
        self.sent = []
        self.http = self.enterContext(patch("requests.request", side_effect=self.request))

    def request(self, method, url, **kwargs):
        self.assertFalse(kwargs["allow_redirects"])
        self.assertEqual(kwargs["timeout"], (5, 25))
        if url.endswith("/token"):
            self.assertEqual(kwargs["headers"]["Authorization"], "Bearer " + "b" * 64)
            return response({"token": "short-lived", "route": self.endpoints.route})
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer short-lived")
        if url.endswith("/printers"):
            return response({"printers": [self.device], "next_cursor": None})
        self.assertEqual((method, url), ("POST", "http://demo-cloudprint:8192/api/v1/print-jobs/from-base64"))
        self.sent.append((kwargs["headers"]["Idempotency-Key"], kwargs["json"]))
        if isinstance(self.receipt, Exception):
            raise self.receipt
        return self.receipt

    def wizard(self, picking=None):
        action = (picking or self.picking).action_cp_print()
        return (picking or self.picking).env[action["res_model"]].browse(action["res_id"])

    def dispatch(self):
        self.env["cloudprint.stock.job"]._cron_dispatch()

    def test_confirm_once_and_retry_identical_document(self):
        wizard = self.wizard()
        wizard.action_send()
        wizard.action_send()
        job = self.picking.cp_job_id.sudo()
        self.assertEqual(job.create_uid, self.worker)
        self.assertEqual(job.picking_id.id, self.picking.id)
        self.assertEqual(
            self.env["cloudprint.stock.job"].search_count([("picking_id", "=", self.picking.id)]), 1
        )
        self.receipt = requests.Timeout("private diagnostics")
        self.dispatch()
        self.assertEqual(job.state, "error")
        self.assertNotIn("private diagnostics", job.error)
        self.assertTrue(job.payload)
        with self.assertRaises(UserError):
            self.wizard().action_send()
        self.picking.action_cp_retry()
        self.picking.sudo().move_ids.product_id.name = "Changed after confirmation"
        self.receipt = response({"print_job_id": RECEIPT, "printer_id": PRINTER.upper()}, 201)
        self.dispatch()
        self.assertEqual(job.receipt, RECEIPT)
        self.assertFalse(job.payload)
        self.assertTrue(self.sent[0] == self.sent[1])
        key, body = self.sent[0]
        self.assertEqual(key, wizard.request_key)
        self.assertEqual(key, job.request_key)
        self.assertTrue(base64.b64decode(body["document_base64"]).startswith(b"%PDF-"))
        self.assertEqual(body["printer_id"], PRINTER)
        self.assertEqual(body["document_filename"], f"packing-slip-{self.picking.id}.pdf")

    def test_wizard_owner_and_shipment_are_fixed(self):
        wizard = self.wizard()
        with self.assertRaises(AccessError):
            wizard.with_user(self.other).action_send()
        with self.assertRaises(AccessError):
            wizard.write({"picking_id": make_picking(self.company).id})
        with self.assertRaises(AccessError):
            wizard.write({"request_key": str(uuid4())})

    def test_option_is_a_server_snapshot(self):
        wizard = self.wizard()
        with self.assertRaises(AccessError):
            wizard.printer_id.write({"external_id": str(uuid4())})

    def test_cannot_detach_print_history(self):
        self.wizard().action_send()
        with self.assertRaises(AccessError):
            self.picking.write({"cp_job_id": False})

    def test_user_context_does_not_set_queue_defaults(self):
        self.wizard().with_context(default_state="accepted", default_receipt="injected").action_send()
        self.assertEqual(self.picking.cp_state, "queued")
        self.assertFalse(self.picking.cp_receipt)

    def test_invalid_receipt_retains_pdf(self):
        self.wizard().action_send()
        self.receipt = response({"print_job_id": "invalid", "printer_id": PRINTER}, 201)
        self.dispatch()
        self.assertEqual(self.picking.cp_state, "error")
        self.assertTrue(self.picking.cp_job_id.sudo().payload)

    def test_cancel_after_confirmation(self):
        self.wizard().action_send()
        self.picking.sudo().action_cancel()
        self.dispatch()
        self.assertEqual(len(self.sent), 0)
        self.assertEqual(self.picking.cp_state, "error")

    def test_changed_account_rejects_open_wizard_and_queued_job(self):
        wizard = self.wizard()
        self.wizard().action_send()
        self.company.cp_account_id = "workshop"
        with self.assertRaises(UserError):
            wizard.action_send()
        self.dispatch()
        self.assertEqual(len(self.sent), 0)
        self.assertEqual(self.picking.cp_state, "error")

    def test_changed_destinations_block_queued_job_even_after_reconnecting_same_account(self):
        with patch.dict(
            os.environ,
            CLOUDPRINT_MODE="live",
            CLOUDPRINT_CONNECTOR_API="https://connector.example.test",
            CLOUDPRINT_CONNECTOR_PUBLIC="https://connect.example.test",
        ):
            original = Endpoints(self.env)
            self.company.write({"cp_link_demo": False, "cp_endpoint_key": original.key})
            self.endpoints = original
            self.wizard().action_send()
            job = self.picking.cp_job_id.sudo()
            saved = (job.request_key, job.payload)
            self.http.reset_mock()
            for key in (
                "CLOUDPRINT_API_URL",
                "CLOUDPRINT_ACCOUNT_URL",
                "CLOUDPRINT_CONNECTOR_PUBLIC",
                "CLOUDPRINT_CONNECTOR_API",
            ):
                with self.subTest(key=key), patch.dict(os.environ, {key: "https://new.example.test"}):
                    self.assertFalse(self.company._cp_identity())
                    with self.assertRaises(UserError):
                        self.company._cp_client()
            with patch.dict(os.environ, CLOUDPRINT_API_URL="https://new.example.test"):
                self.company.cp_endpoint_key = Endpoints(self.env).key
                self.dispatch()
                self.assertEqual(job.state, "error")
                with self.assertRaises(UserError):
                    self.picking.action_cp_retry()
                self.assertTrue(saved == (job.request_key, job.payload))
            self.http.assert_not_called()
            self.company.cp_endpoint_key = original.key
            self.picking.action_cp_retry()
            self.assertEqual(job.state, "queued")

    def test_token_with_wrong_or_missing_route_never_reaches_a_printer(self):
        for extra in ({}, {"route": "unexpected", "api_url": "https://other.example.test"}):
            self.http.reset_mock()
            self.http.side_effect = [response({"token": "short-lived", **extra})]
            with self.assertRaises(UserError):
                self.wizard()
            self.assertEqual(self.http.call_count, 1)

    def test_unrelated_company(self):
        company = self.env["res.company"].create({"name": "Second"})
        picking = (
            make_picking(company).with_user(self.worker).with_context(allowed_company_ids=[self.company.id])
        )
        with self.assertRaises(AccessError):
            picking._slip()
        with self.assertRaises(AccessError):
            picking.action_cp_print()
        self.http.assert_not_called()

    def test_receipt_requires_same_printer_on_each_retry(self):
        self.wizard().action_send()
        job = self.picking.cp_job_id.sudo()
        original = (job.request_key, job.payload)
        for data in ({"print_job_id": RECEIPT}, {"print_job_id": RECEIPT, "printer_id": str(uuid4())}):
            self.receipt = response(data, 201)
            self.dispatch()
            self.assertEqual(job.state, "error")
            self.assertFalse(job.receipt)
            self.assertTrue(original == (job.request_key, job.payload))
            self.picking.action_cp_retry()
        self.receipt = response({"print_job_id": RECEIPT.upper(), "printer_id": PRINTER.upper()}, 201)
        self.dispatch()
        self.assertEqual(job.receipt, RECEIPT)
        self.assertFalse(job.payload)
        self.assertTrue(self.sent[0] == self.sent[1] == self.sent[2])

    def test_only_creator_can_retry(self):
        self.wizard().action_send()
        self.receipt = response({}, 502)
        self.dispatch()
        with self.assertRaises(AccessError):
            self.picking.with_user(self.other).action_cp_retry()
        self.assertEqual(self.picking.cp_state, "error")

    def test_lost_access_stops_cron(self):
        self.wizard().action_send()
        self.worker.active = False
        self.http.reset_mock()
        self.dispatch()
        self.http.assert_not_called()
        self.assertEqual(self.picking.cp_state, "error")

    def test_selection_must_belong_to_wizard_and_still_exist(self):
        wizard = self.wizard()
        original = wizard.printer_id
        wizard.printer_id = self.wizard().printer_id
        with self.assertRaises(UserError):
            wizard.action_send()
        wizard.printer_id = original
        self.device["printer_id"] = str(uuid4())
        with self.assertRaises(UserError):
            wizard.action_send()
        self.assertFalse(self.picking.cp_job_id)

    def test_worker_cannot_edit_or_read_secrets(self):
        with self.assertRaises(AccessError):
            self.picking.action_cp_settings()
        with self.assertRaises(AccessError):
            self.company.with_user(self.worker).read(["cp_link_secret"])
        with self.assertRaises(AccessError):
            self.picking.env["cloudprint.stock.wizard"].create({"picking_id": self.picking.id})
        self.wizard().action_send()
        with self.assertRaises(AccessError):
            self.picking.cp_job_id.read(["payload"])
        with self.assertRaises(AccessError):
            self.picking.cp_job_id.write({"state": "error"})
        with self.assertRaises(AccessError):
            self.picking.with_context(default_cp_job_id=self.picking.cp_job_id.id).copy()

    def test_second_company_and_company_scoped_records(self):
        second = self.env["res.company"].create(
            {
                "name": "Second",
                "cp_link_id": "c" * 48,
                "cp_link_secret": "b" * 64,
                "cp_link_demo": True,
                "cp_endpoint_key": self.endpoints.key,
                "cp_account_id": "warehouse",
                "cp_print_lang": "ja",
            }
        )
        self.worker.write({"company_ids": [Command.link(second.id)]})
        picking = (
            make_picking(second)
            .with_user(self.worker)
            .with_context(allowed_company_ids=[self.company.id, second.id])
        )
        self.assertEqual(picking.env.company, self.company)
        self.assertEqual(picking._check_cloudprint("read").env.company, second)
        self.assertTrue(picking.cp_connected)
        self.assertIn(b"%PDF-", picking._slip()[:8])
        wizard = self.wizard(picking)
        wizard.action_send()
        job = picking.cp_job_id
        self.assertEqual(job.company_id, second)
        for record in (job, wizard, wizard.printer_id):
            with self.assertRaises(AccessError):
                record.with_context(allowed_company_ids=[self.company.id]).read(["id", "create_uid"])
        self.dispatch()
        self.assertEqual(job.receipt, RECEIPT)
        self.assertIn("/flows/" + "c" * 48 + "/token", self.http.call_args_list[-2].args[1])

    def test_cron_entrypoint(self):
        self.wizard().action_send()
        self.registry_enter_test_mode()
        self.env.ref("cloudprint_stock.cron_dispatch").method_direct_trigger()
        self.env.invalidate_all()
        self.assertEqual(self.picking.cp_state, "accepted", self.picking.cp_error)
        self.assertEqual(self.picking.cp_receipt, RECEIPT)
        self.assertEqual(len(self.sent), 1)

    def test_confirm_again_while_dispatch_holds_shipment_lock(self):
        wizard = self.wizard()
        wizard.action_send()
        with patch.object(type(self.picking), "lock_for_update", side_effect=LockError("busy")):
            self.assertEqual(wizard.action_send()["tag"], "reload")

    def test_missing_printers_and_mode_mismatch_do_not_open_wizard(self):
        self.http.side_effect = [
            response({"token": "short-lived", "route": self.endpoints.route}),
            response({"printers": [], "next_cursor": None}),
        ]
        with self.assertRaises(UserError):
            self.picking.action_cp_print()
        self.http.reset_mock()
        self.company.cp_link_demo = False
        self.assertFalse(self.picking.cp_connected)
        with self.assertRaises(UserError):
            self.picking.action_cp_print()
        self.http.assert_not_called()

    def test_cannot_preview_an_empty_picking(self):
        self.picking.sudo().move_ids.unlink()
        with self.assertRaises(UserError):
            self.picking._slip()
        self.http.assert_not_called()

    def test_stale_confirmation_does_not_create_new_job_after_dispatch(self):
        first = self.wizard()
        stale = self.wizard(self.picking.with_user(self.other))
        first.action_send()
        self.dispatch()
        with self.assertRaises(UserError):
            stale.action_send()
        self.assertEqual(self.picking.cp_state, "accepted")
        self.wizard().action_send()
        self.assertEqual(self.picking.cp_state, "queued")

    def test_unconfirmed_job_survives_switch_to_another_account(self):
        self.wizard().action_send()
        job = self.picking.cp_job_id
        self.receipt = requests.Timeout()
        self.dispatch()
        self.company.cp_account_id = "workshop"
        with self.assertRaises(UserError):
            self.wizard().action_send()
        with self.assertRaises(UserError):
            self.picking.action_cp_retry()
        self.assertEqual(self.picking.cp_job_id, job)
        self.assertEqual(job.state, "error")
        self.assertTrue(job.sudo().payload)

    def test_settings_admin_cannot_download_another_users_queued_pdf(self):
        self.wizard().action_send()
        job = self.picking.cp_job_id.with_user(self.env.ref("base.user_admin"))
        self.assertEqual(job.state, "queued")
        with self.assertRaises(AccessError):
            job.read(["payload"])

    def test_company_identity_cannot_be_relabelled_in_regular_orm_write(self):
        company = self.company.with_user(self.env.ref("base.user_admin"))
        with self.assertRaises(AccessError):
            company.write({"cp_account_id": "unrelated"})
        with self.assertRaises(AccessError):
            company.write({"cp_endpoint_key": "unrelated"})

    def test_moving_a_draft_does_not_expose_previous_company_job(self):
        self.wizard().action_send()
        job = self.picking.cp_job_id.sudo()
        second = self.env["res.company"].create({"name": "New warehouse"})
        warehouse = self.env["stock.warehouse"].search([("company_id", "=", second.id)], limit=1)
        picking = self.picking.sudo()
        picking.move_ids.unlink()
        picking.write({"picking_type_id": warehouse.out_type_id.id})
        self.assertEqual(picking.company_id, second)
        self.assertEqual(job.company_id, self.company)
        self.assertFalse(picking.cp_job_id)
        self.dispatch()
        self.assertEqual(len(self.sent), 0)

    def test_rejected_post_allows_correction_and_new_printer(self):
        wizard = self.wizard()
        stale = self.wizard()
        wizard.action_send()
        rejected = self.picking.cp_job_id.sudo()
        self.receipt = response({"message": "private diagnostics"}, 422)
        self.dispatch()
        self.assertIn("422", rejected.error)
        self.assertNotIn("private diagnostics", rejected.error)
        wizard.action_send()
        with self.assertRaises(UserError):
            stale.action_send()
        self.picking.action_cp_retry()
        self.assertEqual(self.picking.cp_job_id, rejected)
        self.assertEqual(rejected.state, "error")
        self.assertFalse(rejected.payload)
        self.picking.sudo().move_ids.product_uom_qty = 10
        new_printer = str(uuid4())
        self.device["printer_id"] = new_printer
        self.wizard().action_send()
        self.receipt = response({"print_job_id": RECEIPT, "printer_id": new_printer}, 201)
        self.dispatch()
        self.assertEqual(self.picking.cp_receipt, RECEIPT)
        self.assertNotEqual(self.sent[0][0], self.sent[1][0])
        self.assertNotEqual(self.sent[0][1]["document_base64"], self.sent[1][1]["document_base64"])
        self.assertEqual(self.sent[1][1]["printer_id"], new_printer)

    def test_rejected_reprint_keeps_previous_receipt_separate(self):
        self.wizard().action_send()
        self.dispatch()
        accepted = self.picking.cp_job_id
        self.wizard().action_send()
        self.receipt = response({}, 422)
        self.dispatch()
        self.assertEqual(accepted.receipt, RECEIPT)
        self.assertFalse(self.picking.cp_job_id.receipt)
        self.assertIn(RECEIPT, self.picking.cp_error)
        self.wizard().action_send()
        self.assertEqual(self.picking.cp_state, "queued")

    def test_uncertain_job_cannot_be_reset_by_later_rejection(self):
        self.wizard().action_send()
        job = self.picking.cp_job_id.sudo()
        original = (job.request_key, job.payload)
        for reply in (response({}, 409), response({}, 502), requests.Timeout(), response({}, 422)):
            self.receipt = reply
            self.dispatch()
            self.assertEqual(job.state, "error")
            self.assertTrue((job.request_key, job.payload) == original)
            with self.assertRaises(UserError):
                self.wizard()
            self.picking.action_cp_retry()
        self.assertTrue(all(attempt == self.sent[0] for attempt in self.sent))

    def test_token_error_does_not_count_as_rejected_print(self):
        self.wizard().action_send()
        job = self.picking.cp_job_id.sudo()
        self.http.side_effect = [response({}, 422)]
        self.dispatch()
        self.assertTrue(job.payload)
        self.assertEqual(job.state, "error")
        self.assertFalse(self.sent)
        self.http.side_effect = self.request
        with self.assertRaises(UserError):
            self.wizard()
        self.picking.action_cp_retry()
        self.receipt = response({}, 422)
        self.dispatch()
        self.assertEqual(len(self.sent), 1)
        self.wizard().action_send()
        self.assertNotEqual(job, self.picking.cp_job_id)

    def test_bad_document_status_allows_replacement(self):
        for status in (400, 413, 415):
            with self.subTest(status=status):
                self.wizard().action_send()
                self.receipt = response({}, status)
                self.dispatch()
                self.assertTrue(self.picking.cp_rejected)
                self.assertIn(str(status), self.picking.cp_error)

    def test_cron_rollback_after_post_never_restarts_with_new_key(self):
        self.wizard().action_send()
        self.registry_enter_test_mode()
        cron = self.env.ref("cloudprint_stock.cron_dispatch")
        self.receipt = RuntimeError("interrupted after POST")
        with self.assertLogs("odoo.addons.base.models.ir_cron", level="ERROR"):
            result = cron.method_direct_trigger()
        self.assertEqual(result["tag"], "display_exception")
        self.env.invalidate_all()
        self.assertEqual(self.picking.cp_state, "queued")
        self.receipt = response({}, 422)
        self.assertTrue(cron.method_direct_trigger())
        self.env.invalidate_all()
        self.assertEqual(self.picking.cp_state, "error")
        self.assertTrue(self.picking.cp_job_id.sudo().payload)
        self.assertTrue(self.sent[0] == self.sent[1])
        with self.assertRaises(UserError):
            self.wizard()

    def test_move_cannot_hide_ambiguous_dispatch(self):
        self.wizard().action_send()
        self.receipt = requests.Timeout()
        self.dispatch()
        picking = self.picking.sudo()
        pending = picking.cp_job_id
        second = self.env["res.company"].create({"name": "New warehouse"})
        warehouse = self.env["stock.warehouse"].search([("company_id", "=", second.id)], limit=1)
        picking.move_ids.unlink()
        with self.assertRaises(UserError):
            picking.write({"picking_type_id": warehouse.out_type_id.id})
        self.assertEqual(picking.cp_job_id, pending)
        self.assertTrue(pending.payload)

    def test_expired_cron_budget_does_not_consume_first_submission(self):
        self.wizard().action_send()
        cron = self.env.ref("cloudprint_stock.cron_dispatch")
        with patch.object(type(cron), "_commit_progress", return_value=0):
            self.env["cloudprint.stock.job"].with_context(cron_id=cron.id)._cron_dispatch()
        self.assertFalse(self.sent)
        self.receipt = response({}, 422)
        self.dispatch()
        self.assertTrue(self.picking.cp_rejected)
        self.wizard().action_send()
        self.assertEqual(self.picking.cp_state, "queued")
