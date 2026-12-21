import os
from unittest.mock import patch

import requests
from lxml import html
from odoo.exceptions import UserError
from odoo.tests import HttpCase, new_test_user

from ..connection import complete_connection, start_connection
from ..locales import catalog
from .common import PRINTER, RECEIPT, make_picking, printer, response


class TestSettings(HttpCase):
    def setUp(self):
        super().setUp()
        self.enterContext(
            patch.dict(
                os.environ,
                CLOUDPRINT_MODE="demo",
                CLOUDPRINT_CONNECTOR_API="http://connector:8193",
                CLOUDPRINT_CONNECTOR_PUBLIC="http://127.0.0.1:8193",
            )
        )
        self.authenticate("admin", "admin")
        self.company = self.env.company
        self.settings = f"/cloudprint/settings?company={self.company.id}"
        self.flow = "a" * 48

    def start(self):
        page = self.url_open(self.settings)
        self.assertEqual(page.status_code, 200)
        csrf = html.fromstring(page.content).xpath('//input[@name="csrf_token"]/@value')[0]
        with patch("requests.request", return_value=response({"id": self.flow})):
            result = self.url_open(
                "/cloudprint/connect/start",
                data={
                    "csrf_token": csrf,
                    "company": str(self.company.id),
                    "region": "by",
                },
            )
        self.assertIn(self.flow, result.text)

    def complete(self):
        result = self.url_open("/cloudprint/connect/return", allow_redirects=False)
        self.assertEqual(result.status_code, 303)

    def test_failed_claim_is_consumed(self):
        self.start()
        with patch("requests.request", side_effect=requests.Timeout()) as http:
            self.complete()
            self.complete()
        self.assertEqual(http.call_count, 1)
        self.assertFalse(self.company.cp_link_id)

    def test_connect_once(self):
        self.start()
        reply = {"status": "connected", "region": "by", "demo": True, "account": "minsk", "name": "Минск"}
        with patch("requests.request", return_value=response(reply)) as http:
            self.complete()
            self.complete()
        self.assertEqual(http.call_count, 1)
        self.company.invalidate_recordset()
        self.assertEqual(self.company.cp_link_id, self.flow)

    def test_incomplete_claim_does_not_link_an_unnamed_account(self):
        self.start()
        reply = {"status": "connected", "region": "by", "demo": True, "account": "minsk"}
        with patch("requests.request", return_value=response(reply)):
            self.complete()
        self.company.invalidate_recordset()
        self.assertFalse(self.company.cp_link_id)
        self.assertFalse(self.company.cp_pending_flow)

    def test_cancel_does_not_replace_account(self):
        self.start()
        with patch("requests.request", return_value=response({"status": "cancelled"})) as http:
            self.complete()
            self.complete()
        self.assertEqual(http.call_count, 1)
        self.company.invalidate_recordset()
        self.assertFalse(self.company.cp_link_id)
        self.assertFalse(self.company.cp_pending_flow)

    def test_wrong_region_cannot_link_and_is_retired(self):
        self.start()
        with patch(
            "requests.request",
            return_value=response(
                {"status": "connected", "region": "me", "demo": True, "account": "minsk", "name": "Minsk"}
            ),
        ):
            self.complete()
        self.company.invalidate_recordset()
        self.assertFalse(self.company.cp_link_id)
        retired = self.env["cloudprint.stock.retired"]
        self.assertEqual(retired.search_count([("link", "=", self.flow)]), 1)
        with patch("requests.request", side_effect=[requests.Timeout(), response({"ok": True})]):
            retired._revoke()
            self.assertEqual(retired.search_count([("link", "=", self.flow)]), 1)
            retired._revoke()
            self.assertEqual(retired.search_count([("link", "=", self.flow)]), 0)

    def test_no_access_to_another_company(self):
        with patch("requests.request") as http:
            for company in ("bad", "999999"):
                self.assertEqual(self.url_open(f"/cloudprint/settings?company={company}").status_code, 403)
            http.assert_not_called()

    def test_preview_as_worker_and_forbidden_company(self):
        picking = make_picking(self.company)
        foreign = make_picking(self.env["res.company"].create({"name": "Foreign"}))
        new_test_user(self.env, login="stockviewer", password="stockviewer", groups="stock.group_stock_user")
        self.authenticate("stockviewer", "stockviewer")
        self.assertEqual(self.url_open(self.settings).status_code, 403)
        page = self.url_open(picking.action_cp_preview()["url"])
        self.assertEqual(page.status_code, 200)
        self.assertNotIn("/cloudprint/settings", page.text)
        self.assertIn("no-store", page.headers["Cache-Control"])
        pdf = self.url_open(f"/cloudprint/stock/{picking.id}/slip.pdf")
        self.assertEqual(pdf.headers["Content-Type"], "application/pdf")
        self.assertIn("no-store", pdf.headers["Cache-Control"])
        self.assertTrue(pdf.content.startswith(b"%PDF-"))
        for suffix in ("preview", "slip.pdf"):
            hidden = self.url_open(f"/cloudprint/stock/{foreign.id}/{suffix}")
            self.assertEqual(hidden.status_code, 404)

    def test_save_language_printer_test_and_disconnect(self):
        self.start()
        reply = {"status": "connected", "region": "by", "demo": True, "account": "minsk", "name": "Minsk"}
        with patch("requests.request", return_value=response(reply)):
            self.complete()
        devices = response({"printers": [printer()], "next_cursor": None})
        token = response({"token": "test-token"})
        with patch("requests.request", side_effect=[token, devices]):
            page = self.url_open(self.settings)
        form = html.fromstring(page.content)
        data = {
            "csrf_token": form.xpath('//input[@name="csrf_token"]/@value')[0],
            "company": str(self.company.id),
            "link": self.flow,
            "printer": PRINTER,
            "test_key": form.xpath('//input[@name="test_key"]/@value')[0],
        }

        def submit(operation, **fields):
            result = self.url_open(
                "/cloudprint/settings/update",
                data={**data, "operation": operation, **fields},
                allow_redirects=False,
            )
            self.assertEqual(result.status_code, 303)
            self.company.invalidate_recordset()

        submit("print_language", value="ar")
        self.assertEqual(self.company.cp_print_lang, "ar")
        with patch(
            "requests.request",
            side_effect=[
                token,
                devices,
                token,
                devices,
                token,
                devices,
                response({"printer_id": PRINTER, "print_job_id": RECEIPT}, 201),
            ],
        ) as http:
            submit("printer")
            self.assertEqual(self.company.cp_default_printer, PRINTER)
            saved = html.fromstring(self.url_open(self.settings).content)
            data["test_key"] = saved.xpath('//input[@name="test_key"]/@value')[0]
            submit("test")
            self.assertEqual(http.call_args.kwargs["headers"]["Idempotency-Key"], data["test_key"])
        with patch("requests.request", side_effect=[token, devices]):
            self.assertIn(RECEIPT, self.url_open(self.settings).text)
        submit("disconnect")
        self.assertFalse(self.company.cp_link_id)
        self.assertFalse(self.company.cp_default_printer)
        self.assertEqual(self.company.cp_print_lang, "ar")

    def test_expired_flow_is_never_claimed(self):
        self.start()
        with (
            patch("odoo.addons.cloudprint_stock.connection.time") as clock,
            patch("requests.request") as http,
        ):
            clock.time.return_value = float("inf")
            self.complete()
            self.complete()
        http.assert_not_called()
        self.company.invalidate_recordset()
        self.assertFalse(self.company.cp_pending_flow)

    def test_stale_settings_and_ui_language(self):
        page = self.url_open(self.settings)
        csrf = html.fromstring(page.content).xpath('//input[@name="csrf_token"]/@value')[0]
        data = {"csrf_token": csrf, "company": str(self.company.id)}
        translated = self.url_open("/cloudprint/settings/language", data={**data, "value": "pl"})
        self.assertEqual(html.fromstring(translated.content).get("lang"), "pl")
        saved = self.company.cp_print_lang
        self.url_open(
            "/cloudprint/settings/update",
            data={**data, "link": "invalid", "operation": "print_language", "value": "ja"},
        )
        self.company.invalidate_recordset()
        self.assertEqual(self.company.cp_print_lang, saved)

    def test_reconnect_keeps_printer_only_for_same_account(self):
        company = self.company.with_user(self.env.ref("base.user_admin"))
        labels = catalog("en")
        company.sudo().write(
            {
                "cp_link_id": "c" * 48,
                "cp_link_secret": "d" * 64,
                "cp_link_demo": True,
                "cp_region": "by",
                "cp_account_id": "minsk",
                "cp_default_printer": PRINTER,
            }
        )
        for flow, account, expected_printer in (("a" * 48, "minsk", PRINTER), ("b" * 48, "brest", False)):
            claim = {"status": "connected", "region": "by", "demo": True, "account": account, "name": account}
            with patch("requests.request", side_effect=[response({"id": flow}), response(claim)]) as http:
                pending = start_connection(company, company.cp_link_id, "by", "http://127.0.0.1:8191", labels)
                self.assertEqual(complete_connection(company, pending, labels), "connected")
                with self.assertRaises(UserError):
                    complete_connection(company, pending, labels)
                self.assertEqual(http.call_count, 2)
            self.assertEqual(company.cp_default_printer, expected_printer)
            self.assertEqual(company.cp_link_id, flow)

    def test_preview_respects_active_company_selection(self):
        second = self.env["res.company"].create({"name": "Second"})
        picking = make_picking(second)
        admin = self.env.ref("base.user_admin")
        admin.company_ids |= second
        for suffix in ("preview", "slip.pdf"):
            path = f"/cloudprint/stock/{picking.id}/{suffix}"
            visible = self.url_open(path, cookies={"cids": f"{self.company.id}-{second.id}"})
            self.assertEqual(visible.status_code, 200)
            hidden = self.url_open(path, cookies={"cids": str(self.company.id)})
            self.assertEqual(hidden.status_code, 404)

    def test_debug_mode_does_not_expose_connection_secrets(self):
        self.url_open(self.settings + "&debug=1")
        for model, field in (("res.company", "cp_link_secret"), ("cloudprint.stock.retired", "secret")):
            result = self.url_open(
                f"/web/dataset/call_kw/{model}/fields_get",
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "call",
                    "params": {
                        "model": model,
                        "method": "fields_get",
                        "args": [[field]],
                        "kwargs": {},
                    },
                },
            ).json()
            self.assertNotIn(field, result["result"])

    def test_sample_print_keeps_key_until_receipt(self):
        self.company.write(
            {
                "cp_link_id": self.flow,
                "cp_link_secret": "b" * 64,
                "cp_link_demo": True,
                "cp_region": "by",
                "cp_account_id": "minsk",
                "cp_default_printer": PRINTER,
            }
        )
        devices = response({"printers": [printer()], "next_cursor": None})
        token = response({"token": "test-token"})

        def form():
            with patch("requests.request", side_effect=[token, devices]):
                page = html.fromstring(self.url_open(self.settings).content)
            return {
                field.get("name"): field.get("value")
                for field in page.xpath('//form[.//input[@name="test_key"]]//input')
            }

        def submit(data, reply):
            with patch("requests.request", side_effect=[token, devices, reply]) as http:
                result = self.url_open(
                    "/cloudprint/settings/update", data={**data, "operation": "test"}, allow_redirects=False
                )
                self.assertEqual(result.status_code, 303)
                self.assertEqual(http.call_args.kwargs["headers"]["Idempotency-Key"], data["test_key"])
                return http.call_args.kwargs["json"]

        initial = form()
        body = submit(initial, requests.Timeout())
        # A temporary disappearance from the list does not change the saved printer.
        missing = response({"printers": [printer(RECEIPT, "Other")], "next_cursor": None})
        with patch("requests.request", side_effect=[token, missing]):
            self.assertEqual(self.url_open(self.settings).status_code, 200)
        retry = form()
        self.assertEqual(retry["test_key"], initial["test_key"])
        self.assertTrue(
            body == submit(retry, response({"printer_id": PRINTER, "print_job_id": RECEIPT}, 201))
        )
        fresh = form()
        self.assertNotEqual(fresh["test_key"], initial["test_key"])
        renamed = response({"printers": [printer(name="Renamed")], "next_cursor": None})
        with patch("requests.request", side_effect=[token, renamed]) as http:
            self.url_open(
                "/cloudprint/settings/update", data={**fresh, "operation": "test"}, allow_redirects=False
            )
            self.assertEqual(http.call_count, 2)
        # A stale POST after confirmation must never print the sample again.
        with patch("requests.request") as http:
            self.url_open(
                "/cloudprint/settings/update", data={**initial, "operation": "test"}, allow_redirects=False
            )
            http.assert_not_called()

    def test_queued_pdf_not_served_as_web_content(self):
        picking = make_picking(self.company)
        picking.env["cloudprint.stock.job"]._enqueue(picking, RECEIPT, "demo/by/minsk", PRINTER, "Warehouse")
        job = picking.cp_job_id
        self.assertTrue(job.payload)
        self.assertFalse(
            self.env["ir.attachment"].search_count([("res_model", "=", job._name), ("res_id", "=", job.id)])
        )
        result = self.url_open(f"/web/content/{job._name}/{job.id}/payload")
        self.assertEqual(result.status_code, 404)
