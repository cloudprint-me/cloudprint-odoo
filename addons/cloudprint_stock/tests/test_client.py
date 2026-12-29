import os
from hashlib import sha256
from unittest.mock import patch
from uuid import uuid4

import requests
from odoo.exceptions import UserError
from odoo.tests import TransactionCase

from ..client import PrintClient
from ..config import Endpoints
from .common import DEMO_ENV, PRINTER, printer, response


class TestClient(TransactionCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, DEMO_ENV))
        self.http = self.enterContext(patch("requests.request"))
        self.client = PrintClient(Endpoints(self.env), "short-lived")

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

    def test_builtin_store_service(self):
        with patch.dict(
            os.environ, CLOUDPRINT_MODE="live", CLOUDPRINT_CONNECTOR_PUBLIC="", CLOUDPRINT_CONNECTOR_API=""
        ):
            self.env["ir.config_parameter"].set_param("cloudprint_stock.connector_url", False)
            os.environ.pop("CLOUDPRINT_API_URL", None)
            os.environ.pop("CLOUDPRINT_ACCOUNT_URL", None)
            endpoints = Endpoints(self.env)
            self.assertEqual(endpoints.public, "https://my.cloudprint.me/account-api/v1/stores")
            self.assertEqual(endpoints.connector, "https://public-api.cloudprint.me/developer-api/v1/stores")

    def test_direct_demo_uses_only_configured_origins(self):
        with patch.dict(
            os.environ,
            CLOUDPRINT_CONNECTOR_PUBLIC="",
            CLOUDPRINT_CONNECTOR_API="",
            CLOUDPRINT_DEMO_API_URL="http://API.example.test/",
        ):
            self.env["ir.config_parameter"].set_param("cloudprint_stock.connector_url", False)
            endpoints = Endpoints(self.env)
            self.assertEqual(endpoints.connector, "http://api.example.test/developer-api/v1/stores")
            self.assertEqual(endpoints.public, "http://login.example.test/account-api/v1/stores")
            self.assertEqual(
                endpoints.route,
                sha256(b"http://api.example.test\nhttp://login.example.test").hexdigest(),
            )

    def test_incomplete_demo_configuration_blocks_requests(self):
        self.env["ir.config_parameter"].set_param("cloudprint_stock.connector_url", False)
        for direct in (True, False):
            with patch.dict(
                os.environ,
                CLOUDPRINT_API_URL="https://api.example.test",
                CLOUDPRINT_ACCOUNT_URL="https://login.example.test",
            ):
                if direct:
                    os.environ.update(CLOUDPRINT_CONNECTOR_API="", CLOUDPRINT_CONNECTOR_PUBLIC="")
                for name in (
                    "CLOUDPRINT_MODE",
                    "CLOUDPRINT_DEMO_API_URL",
                    "CLOUDPRINT_DEMO_ACCOUNT_URL",
                    "CLOUDPRINT_DEMO_HOSTS",
                ):
                    with (
                        self.subTest(direct=direct, name=name),
                        patch.dict(os.environ),
                        self.assertRaises(UserError),
                    ):
                        del os.environ[name]
                        PrintClient(Endpoints(self.env), "test-token").printers()
        self.http.assert_not_called()

    def test_demo_requires_exact_trusted_http_hosts(self):
        for name, value in (
            ("CLOUDPRINT_MODE", "invalid"),
            ("CLOUDPRINT_DEMO_HOSTS", ""),
            ("CLOUDPRINT_DEMO_API_URL", "http://api.example.test.invalid"),
            ("CLOUDPRINT_DEMO_ACCOUNT_URL", "https://login.example.test"),
            ("CLOUDPRINT_CONNECTOR_API", "http://other.example.test"),
            ("CLOUDPRINT_CONNECTOR_PUBLIC", "http://connect.example.test/path"),
        ):
            with self.subTest(name=name), patch.dict(os.environ, {name: value}), self.assertRaises(UserError):
                Endpoints(self.env)
        with patch.dict(os.environ, CLOUDPRINT_CONNECTOR_PUBLIC=""):
            self.env["ir.config_parameter"].set_param(
                "cloudprint_stock.connector_url", "http://other.example.test"
            )
            with self.assertRaises(UserError):
                Endpoints(self.env)

    def test_connector_configuration(self):
        with patch.dict(
            os.environ, CLOUDPRINT_MODE="live", CLOUDPRINT_CONNECTOR_PUBLIC="", CLOUDPRINT_CONNECTOR_API=""
        ):
            self.env["ir.config_parameter"].set_param(
                "cloudprint_stock.connector_url", "https://relay.example.test/"
            )
            self.assertEqual(Endpoints(self.env).connector, "https://relay.example.test")
            for invalid in (
                "http://relay.example.test",
                "https://relay.example.test:bad",
                "https://a@b",
                "https://relay.example.test/flows",
            ):
                with patch.dict(os.environ, CLOUDPRINT_CONNECTOR_API=invalid), self.assertRaises(UserError):
                    Endpoints(self.env)
        with (
            patch.dict(os.environ, CLOUDPRINT_CONNECTOR_API="https://other.example.test"),
            self.assertRaises(UserError),
        ):
            Endpoints(self.env)
        for token in ("", "a\nb", None):
            with self.assertRaises(UserError):
                PrintClient(Endpoints(self.env), token)
        self.http.assert_not_called()

    def test_only_server_origins_control_print_requests(self):
        with patch.dict(
            os.environ,
            CLOUDPRINT_MODE="live",
            CLOUDPRINT_CONNECTOR_API="",
            CLOUDPRINT_CONNECTOR_PUBLIC="https://store.example.test",
        ):
            os.environ.pop("CLOUDPRINT_API_URL", None)
            os.environ.pop("CLOUDPRINT_ACCOUNT_URL", None)
            default = Endpoints(self.env)
            self.assertEqual(default.api, "https://public-api.cloudprint.me")
            self.assertEqual(
                default.route,
                sha256(b"https://public-api.cloudprint.me\nhttps://my.cloudprint.me").hexdigest(),
            )
            with patch.dict(
                os.environ,
                CLOUDPRINT_API_URL="https://API.example.test:8443/",
                CLOUDPRINT_ACCOUNT_URL="https://login.example.test:443/",
            ):
                custom = Endpoints(self.env)
                self.assertEqual(
                    custom.route,
                    sha256(b"https://api.example.test:8443\nhttps://login.example.test").hexdigest(),
                )
                self.http.return_value = response(
                    {"printers": [], "next_cursor": None, "api_url": "https://other.example.test"}
                )
                PrintClient(custom, "token").printers()
                self.assertEqual(self.http.call_args.args[1], "https://api.example.test:8443/api/v1/printers")
            for key in ("CLOUDPRINT_API_URL", "CLOUDPRINT_ACCOUNT_URL"):
                for value in (
                    "",
                    "http://api.example.test",
                    "https://name:key@api.example.test",
                    "https://example.test/a",
                    "https://example.test?x",
                    "https://example.test#",
                    "https://example.test:",
                    "https://example..test",
                ):
                    with (
                        self.subTest(key=key, value=value),
                        patch.dict(os.environ, {key: value}),
                        self.assertRaises(UserError),
                    ):
                        Endpoints(self.env)
        with patch.dict(
            os.environ,
            CLOUDPRINT_API_URL="https://api.example.test",
            CLOUDPRINT_ACCOUNT_URL="https://login.example.test",
        ):
            self.assertEqual(Endpoints(self.env).api, "http://api.example.test")
            self.assertEqual(
                Endpoints(self.env).route,
                sha256(b"http://api.example.test\nhttp://login.example.test").hexdigest(),
            )
