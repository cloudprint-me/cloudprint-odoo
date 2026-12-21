from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from ..config import demo_mode
from ..report.picking import packing_slip


class Picking(models.Model):
    _inherit = "stock.picking"

    cp_job_id = fields.Many2one(
        "cloudprint.stock.job", copy=False, readonly=True, groups="stock.group_stock_user"
    )
    cp_state = fields.Selection(related="cp_job_id.state", groups="stock.group_stock_user")
    cp_receipt = fields.Char(related="cp_job_id.receipt", groups="stock.group_stock_user")
    cp_printer = fields.Char(related="cp_job_id.printer_name", groups="stock.group_stock_user")
    cp_rejected = fields.Boolean(related="cp_job_id.rejected", groups="stock.group_stock_user")
    cp_error = fields.Char(related="cp_job_id.error", groups="stock.group_stock_user")
    cp_demo = fields.Boolean(compute="_compute_cp_mode")
    cp_connected = fields.Boolean(compute="_compute_cp_mode")
    cp_enabled = fields.Boolean(compute="_compute_cp_mode")

    @api.depends(
        "company_id.cp_link_id",
        "company_id.cp_link_demo",
        "company_id.cp_endpoint_key",
        "company_id.cp_account_id",
    )
    def _compute_cp_mode(self):
        for record in self:
            record.cp_demo = demo_mode()
            record.cp_enabled = bool(record.company_id)
            record.cp_connected = bool(record.company_id._cp_identity())

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and (
            self.env.context.get("default_cp_job_id") or any(vals.get("cp_job_id") for vals in vals_list)
        ):
            raise AccessError("Задание печати создаётся из отгрузки.")
        return super().create(vals_list)

    def write(self, vals):
        if not self.env.su and "cp_job_id" in vals:
            raise AccessError("Задание печати создаётся из отгрузки.")
        result = super().write(vals)
        if "picking_type_id" in vals or "company_id" in vals:
            # Related status fields must not follow a draft into another company.
            moved = self.sudo().filtered(lambda p: p.cp_job_id and p.cp_job_id.company_id != p.company_id)
            for job in moved.cp_job_id:
                if job.state != "accepted" and not job.rejected and not job.first_submission:
                    raise UserError("Сначала проверьте отправку листа в CloudPrint. Затем смените компанию.")
            if moved:
                moved.write({"cp_job_id": False})
        return result

    def _check_cloudprint(self, permission: str):
        self.ensure_one()
        self.check_access(permission)
        if not self.env.user.has_group("stock.group_stock_user") or self.company_id not in self.env.companies:
            raise AccessError("Для печати нужен доступ к складу.")
        if self.picking_type_code != "outgoing" or self.state == "cancel":
            raise UserError("Печать доступна для исходящей отгрузки подключённой компании.")
        # Do not let client-supplied defaults or product display options affect the PDF or queue.
        return self.with_context({}, allowed_company_ids=[self.company_id.id], lang=self.env.user.lang)

    def _slip(self) -> bytes:
        return packing_slip(self._check_cloudprint("read"))

    def action_cp_settings(self):
        self._check_cloudprint("read")
        if not self.env.user.has_group("base.group_system"):
            raise AccessError("Настройки CloudPrint доступны администратору.")
        return {
            "type": "ir.actions.act_url",
            "url": f"/cloudprint/settings?company={self.company_id.id}",
            "target": "self",
        }

    def action_cp_preview(self):
        self._check_cloudprint("read")
        return {"type": "ir.actions.act_url", "url": f"/cloudprint/stock/{self.id}/preview", "target": "new"}

    def action_cp_print(self):
        picking = self._check_cloudprint("write")
        wizard = picking.env["cloudprint.stock.wizard"]._for_picking(picking)
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Print packing slip"),
            "res_model": wizard._name,
            "view_mode": "form",
            "res_id": wizard.id,
            "target": "new",
        }

    def action_cp_retry(self):
        picking = self._check_cloudprint("write")
        picking.lock_for_update(allow_referencing=True)
        if picking.cp_job_id:
            picking.cp_job_id._retry(picking)
        return {"type": "ir.actions.client", "tag": "reload"}
