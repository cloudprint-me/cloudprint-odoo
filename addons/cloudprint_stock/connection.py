"""Company settings and one-use connector flows. HTTP session storage belongs to the controller."""

import base64
import re
import secrets
import time

from odoo.exceptions import UserError

from .client import connector
from .config import Endpoints, demo_mode, direct_connection
from .locales import LANGUAGES, print_language
from .report.slip import build_slip


def check_link(company, link: str, labels: dict[str, str]) -> None:
    company._cp_lock()
    if (company.cp_link_id or "") != link:
        raise UserError(labels["stale"])


def start_connection(company, link: str, endpoints: Endpoints, origin: str, labels: dict[str, str]) -> dict:
    check_link(company, link, labels)
    secret = secrets.token_hex(32)
    reply = connector(
        endpoints,
        "/flows",
        secret,
        {
            "platform": "odoo",
            "store": str(company.id),
            **(
                {"origin": origin}
                if direct_connection(company.env)
                else {"return": origin + "/cloudprint/connect/return"}
            ),
            "route": endpoints.route,
        },
    )
    flow = reply.get("id")
    if not isinstance(flow, str) or not re.fullmatch(r"[a-f0-9]{48}", flow):
        raise UserError(labels["reconnect"])
    # The session alone cannot serialize concurrent callbacks from the same browser.
    company.sudo().cp_pending_flow = flow
    return {
        "uid": company.env.uid,
        "company": company.id,
        "endpoint_key": endpoints.key,
        "previous": link,
        "flow": flow,
        "secret": secret,
        "expires": time.time() + 600,
        "demo": demo_mode(),
    }


def complete_connection(company, pending: dict, labels: dict[str, str]) -> str:
    company._cp_lock()
    flow = pending["flow"]
    if company.sudo().cp_pending_flow != flow:
        raise UserError(labels["stale"])
    company.sudo().cp_pending_flow = False
    if pending.get("demo") is not demo_mode() or time.time() >= pending["expires"]:
        raise UserError(labels["reconnect"])
    if (company.cp_link_id or "") != pending["previous"]:
        raise UserError(labels["stale"])
    endpoints = Endpoints(company.env)
    if pending.get("endpoint_key") != endpoints.key:
        raise UserError(labels["reconnect"])
    try:
        reply = connector(endpoints, f"/flows/{flow}/claim", pending["secret"])
        if reply.get("status") == "cancelled":
            return "cancelled"
        account = reply.get("account")
        name = reply.get("name")
        if (
            reply.get("status") != "connected"
            or not isinstance(account, str)
            or not account.strip()
            or not isinstance(name, str)
            or reply.get("route") != endpoints.route
            or reply.get("demo") is not pending["demo"]
        ):
            raise UserError(labels["reconnect"])
    except UserError:
        # The connector may already have accepted the claim before a timeout.
        company.env["cloudprint.stock.retired"]._schedule(flow, pending["secret"], endpoints.key)
        raise

    same = (
        company.cp_endpoint_key == endpoints.key
        and company.cp_account_id == account
        and company.cp_link_demo == pending["demo"]
    )
    company._cp_replace(
        {
            "cp_link_id": flow,
            "cp_link_secret": pending["secret"],
            "cp_link_demo": pending["demo"],
            "cp_endpoint_key": endpoints.key,
            "cp_account_id": account,
            "cp_account_name": name,
            "cp_default_printer": company.cp_default_printer if same else False,
        }
    )
    return "connected"


def disconnect(company) -> None:
    company._cp_replace(
        dict.fromkeys(
            (
                "cp_link_id",
                "cp_link_secret",
                "cp_link_demo",
                "cp_endpoint_key",
                "cp_account_id",
                "cp_account_name",
                "cp_default_printer",
            ),
            False,
        )
    )


def sample_scope(company, name: str) -> dict:
    return {
        "uid": company.env.uid,
        "link": company.cp_link_id,
        "printer": company.cp_default_printer,
        "language": print_language(company),
        "name": name,
    }


def update_printer(company, printer: str, sample: dict | None, labels: dict[str, str]) -> str | None:
    client = company._cp_client()
    device = client.printers().get(printer)
    if not device:
        raise UserError(labels["accountPrinter"])
    if sample is None:
        company.cp_default_printer = printer
        return None
    scope = sample_scope(company, device["name"])
    if printer != scope["printer"] or sample["scope"] != scope:
        raise UserError(labels["stale"])
    pdf = build_slip(scope["name"], [], scope["language"], test=True)
    return client.send(
        printer, sample["key"], "cloudprint-test-a4.pdf", base64.b64encode(pdf).decode("ascii")
    )


def update_language(company, value: str, labels: dict[str, str]) -> None:
    if value not in {*LANGUAGES, "auto"}:
        raise UserError(labels["printLanguage"])
    company.cp_print_lang = value
