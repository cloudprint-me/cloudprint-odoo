from urllib.parse import urlencode
from uuid import uuid4

from odoo import http
from odoo.exceptions import UserError
from odoo.http import request
from werkzeug.exceptions import Forbidden

from . import connection
from .config import Endpoints, demo_mode, direct_connection
from .locales import LANGUAGES, catalog, language


def _company(company=None):
    if not request.env.user.has_group("base.group_system"):
        raise Forbidden()
    if company is None:
        company = request.httprequest.cookies.get("cids", "").split("-")[0] or request.env.company.id
    try:
        record = request.env["res.company"].browse(int(company))
    except (ValueError, TypeError):
        raise Forbidden() from None
    if record not in request.env.user.company_ids:
        raise Forbidden()
    return record.with_context(allowed_company_ids=[record.id])


def _language():
    preferred = request.httprequest.cookies.get("cloudprint_ui_language")
    return (
        language(preferred)
        or language(request.env.user.lang)
        or request.httprequest.accept_languages.best_match(LANGUAGES)
        or "en"
    )


def _test_key(company, devices: dict) -> str:
    # Keep one key across reloads and failed responses for the same test page.
    slot = f"cp_test_{company.id}"
    device = devices.get(company.cp_default_printer)
    if not device:
        return ""
    scope = connection.sample_scope(company, device["name"])
    pending = request.session.get(slot, {})
    if pending.get("scope") != scope:
        pending = {"scope": scope, "key": str(uuid4())}
        request.session[slot] = pending
    return pending["key"]


def _settings_url(company):
    return "/cloudprint/settings?" + urlencode({"company": company.id})


def _back(company, message="", error="", receipt=None):
    request.session[f"cp_flash_{company.id}"] = {"message": message, "error": error, "receipt": receipt}
    return request.redirect(_settings_url(company), code=303)


class CloudPrintSettings(http.Controller):
    @http.route("/cloudprint/settings", type="http", auth="user", methods=["GET"], sitemap=False)
    def settings(self, company=None, **kw):
        company = _company(company)
        lang = _language()
        messages = catalog(lang)
        flash = request.session.pop(f"cp_flash_{company.id}", {})
        devices = {}
        error = flash.get("error")
        connected = bool(company._cp_identity())
        if company.cp_link_id and not connected:
            error = error or messages["reconnect"]
        if connected:
            try:
                devices = company._cp_client().printers()
            except UserError as exc:
                error = error or str(exc)
        response = request.render(
            "cloudprint_stock.settings_page",
            {
                "company": company,
                "ui_code": lang,
                "langs": LANGUAGES,
                "t": messages.__getitem__,
                "ui_pref": request.httprequest.cookies.get("cloudprint_ui_language") or "auto",
                "devices": devices,
                "connected": connected,
                "direct": direct_connection(company.env),
                "demo": demo_mode(),
                "flash": messages.get(flash.get("message"), ""),
                "error": error,
                "receipt": flash.get("receipt"),
                "auto_print": language(company.partner_id.lang) or "en",
                "test_key": _test_key(company, devices) if devices else "",
                "csrf": request.csrf_token(),
            },
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    @http.route("/cloudprint/settings/language", type="http", auth="user", methods=["POST"])
    def ui_language(self, company, value="auto", **kw):
        company = _company(company)
        response = request.redirect(_settings_url(company), code=303)
        if value in LANGUAGES:
            response.set_cookie("cloudprint_ui_language", value, max_age=31536000, samesite="Lax")
        else:
            response.delete_cookie("cloudprint_ui_language")
        return response

    @http.route("/cloudprint/connect/start", type="http", auth="user", methods=["POST"])
    def start(self, company, link="", **kw):
        company = _company(company)
        try:
            locale = _language()
            labels = catalog(locale)
            endpoints = Endpoints(company.env)
            pending = connection.start_connection(
                company, link, endpoints, request.httprequest.host_url.rstrip("/"), labels
            )
            slot = f"cp_pending_{company.id}" if direct_connection(company.env) else "cp_pending"
            request.session[slot] = pending
            response = request.render(
                "cloudprint_stock.start_page",
                {
                    "url": endpoints.public + "/authorize",
                    "flow": pending["flow"],
                    "locale": locale,
                    "label": labels["continue"],
                },
            )
            response.headers["Cache-Control"] = "no-store"
            return response
        except UserError as exc:
            return _back(company, error=str(exc))

    @http.route("/cloudprint/connect/return", type="http", auth="user", methods=["GET"], sitemap=False)
    def complete(self, company=None, **kw):
        slot = f"cp_pending_{_company(company).id}" if company is not None else "cp_pending"
        pending = request.session.pop(slot, None)
        labels = catalog(_language())
        if not pending or pending.get("uid") != request.env.uid:
            return _back(_company(), error=labels["reconnect"])
        company = _company(pending["company"])
        try:
            return _back(company, connection.complete_connection(company, pending, labels))
        except UserError as exc:
            return _back(company, error=str(exc))

    @http.route("/cloudprint/settings/update", type="http", auth="user", methods=["POST"])
    def update(self, company, operation, link="", printer="", value="", test_key="", **kw):
        company = _company(company)
        labels = catalog(_language())
        try:
            connection.check_link(company, link, labels)
            if operation == "disconnect":
                connection.disconnect(company)
                request.session.pop(f"cp_pending_{company.id}", None)
                if request.session.get("cp_pending", {}).get("company") == company.id:
                    request.session.pop("cp_pending")
                return _back(company, "disconnected")
            if operation == "print_language":
                connection.update_language(company, value, labels)
                return _back(company, "languageSaved")
            if operation not in {"printer", "test"}:
                raise UserError(labels["stale"])
            slot = f"cp_test_{company.id}"
            sample = None
            if operation == "test":
                if not printer or printer != company.cp_default_printer:
                    raise UserError(labels["firstSave"])
                sample = request.session.get(slot)
                if not sample or test_key != sample["key"]:
                    raise UserError(labels["stale"])
            receipt = connection.update_printer(company, printer, sample, labels)
            if receipt:
                request.session.pop(slot, None)
            return _back(company, "testAccepted" if receipt else "saved", receipt=receipt)
        except UserError as exc:
            return _back(company, error=str(exc))
