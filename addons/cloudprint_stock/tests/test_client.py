import os
from unittest.mock import patch
from uuid import uuid4

import requests
from odoo.exceptions import UserError
from odoo.tests import TransactionCase

from ..client import PrintClient
from ..config import connector_url
from .common import PRINTER, printer, response


class TestClient(TransactionCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, CLOUDPRINT_MODE="demo"))
        self.http = self.enterContext(patch("requests.request"))
        self.client = PrintClient("by", "short-lived")

    def test_pagination(self):
        second = str(uuid4())
        self.http.side_effect = [
            response(
                {
                    "printers": [printer(PRINTER.upper(), "A")],
                    "next_cursor": "page2",
                }
            ),
            response({"printers": [printer(second, "B")], "next_cursor": None}),
        ]
        devices = self.client.printers()
        self.assertEqual(list(devices), [PRINTER, second])
        self.assertEqual(devices[PRINTER]["agent_name"], "")
        self.assertEqual(self.http.call_args_list[0].kwargs["params"], {"limit": 100})
        self.assertEqual(self.http.call_args.kwargs["params"], {"limit": 100, "cursor": "page2"})

    def test_never_use_a_partial_list(self):
        first = response({"printers": [printer(name="A")], "next_cursor": "cursor"})
        for bad in (
            {"printers": [], "next_cursor": "cursor"},
            {"printers": {}},
            {"printers": []},
            {"printers": [printer(False, "B")], "next_cursor": None},
            {"printers": [printer(name=[])], "next_cursor": None},
        ):
            self.http.side_effect = [first, response(bad)]
            with self.subTest(page=bad), self.assertRaises(UserError):
                self.client.printers()

    def test_invalid_printer_metadata(self):
        for invalid in (
            {"printer_id": PRINTER, "name": "Warehouse", "agent_name": None},
            {"printer_id": PRINTER, "name": "Warehouse", "status": "online"},
            {**printer(), "agent_name": []},
            {**printer(), "status": "unexpected"},
        ):
            self.http.return_value = response({"printers": [invalid], "next_cursor": None})
            with self.subTest(printer=invalid), self.assertRaises(UserError):
                self.client.printers()

    def test_no_redirects_no_sensitive_errors(self):
        for result in (
            response({"error": "secret"}, 307),
            response(["secret"]),
            requests.ConnectionError("secret"),
        ):
            self.http.side_effect = [result]
            with self.assertRaises(UserError) as error:
                self.client.printers()
            self.assertNotIn("secret", str(error.exception))
            self.assertFalse(self.http.call_args.kwargs["allow_redirects"])

    def test_connector_configuration(self):
        with patch.dict(
            os.environ, CLOUDPRINT_MODE="live", CLOUDPRINT_CONNECTOR_PUBLIC="", CLOUDPRINT_CONNECTOR_API=""
        ):
            self.env["ir.config_parameter"].set_param(
                "cloudprint_stock.connector_url", "https://example.org/"
            )
            self.assertEqual(connector_url(self.env), "https://example.org")
            for invalid in (
                "http://connector:8193",
                "https://example.org:bad",
                "https://a@b",
                "https://example.org/flows",
            ):
                with patch.dict(os.environ, CLOUDPRINT_CONNECTOR_API=invalid), self.assertRaises(UserError):
                    connector_url(self.env)
        for token in ("", "a\nb", None):
            with self.assertRaises(UserError):
                PrintClient("by", token)
        self.http.assert_not_called()
