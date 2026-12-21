from odoo import http
from odoo.exceptions import UserError
from odoo.http import request

from .locales import LANGUAGES, catalog, language, print_language
from .report.picking import packing_slip


def _preview_picking(picking_id: int):
    # HTTP routes do not receive the web client's allowed_company_ids RPC context.
    cids = request.httprequest.cookies.get("cids")
    try:
        active = [int(cid) for cid in cids.split("-")] if cids else [request.env.company.id]
    except ValueError:
        return None
    pickings = request.env["stock.picking"].with_context(allowed_company_ids=active)
    try:
        picking = pickings.browse(picking_id).exists()
        return picking._check_cloudprint("read") if picking else None
    except UserError:
        return None


class CloudPrintPreview(http.Controller):
    @http.route("/cloudprint/stock/<int:picking_id>/preview", type="http", auth="user", methods=["GET"])
    def preview_page(self, picking_id):
        picking = _preview_picking(picking_id)
        if not picking:
            raise request.not_found()
        lang = (
            language(request.httprequest.cookies.get("cloudprint_ui_language"))
            or language(request.env.user.lang)
            or "en"
        )
        response = request.render(
            "cloudprint_stock.preview_page",
            {
                "picking": picking,
                "t": catalog(lang).__getitem__,
                "ui_code": lang,
                "print_lang": LANGUAGES[print_language(picking.company_id)],
                "admin": request.env.user.has_group("base.group_system"),
            },
        )
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @http.route("/cloudprint/stock/<int:picking_id>/slip.pdf", type="http", auth="user", methods=["GET"])
    def preview(self, picking_id):
        picking = _preview_picking(picking_id)
        if not picking:
            raise request.not_found()
        return request.make_response(
            packing_slip(picking),
            headers=[
                ("Content-Type", "application/pdf"),
                ("Cache-Control", "private, no-store"),
                ("Content-Disposition", f'inline; filename="packing-slip-{picking.id}.pdf"'),
            ],
        )
