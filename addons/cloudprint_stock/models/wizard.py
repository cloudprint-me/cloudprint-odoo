from uuid import uuid4

from odoo import Command, api, fields, models
from odoo.exceptions import AccessError, UserError


class PrintWizard(models.TransientModel):
    _name = "cloudprint.stock.wizard"
    _description = "Печать листа сборки"

    picking_id = fields.Many2one("stock.picking", required=True, readonly=True)
    company_id = fields.Many2one("res.company", required=True, readonly=True)
    request_key = fields.Char(default=lambda self: str(uuid4()), required=True, readonly=True)
    previous_job_id = fields.Many2one("cloudprint.stock.job", readonly=True)
    account_key = fields.Char(required=True, readonly=True)
    option_ids = fields.One2many("cloudprint.stock.option", "wizard_id", readonly=True)
    printer_id = fields.Many2one("cloudprint.stock.option", string="Принтер", ondelete="set null")

    @api.model
    def _for_picking(self, picking):
        previous = self._previous_job(picking)
        company = picking.company_id
        devices = company._cp_client().printers()
        if not devices:
            raise UserError("В аккаунте CloudPrint нет принтеров.")
        preferred = company.sudo().cp_default_printer
        if preferred not in devices:
            preferred = next(
                (key for key, device in devices.items() if device["status"] == "online"), next(iter(devices))
            )
        # Only the server creates the snapshot. sudo retains the initiating user's create_uid.
        wizard = self.sudo().create(
            {
                "picking_id": picking.id,
                "company_id": company.id,
                "previous_job_id": previous.id,
                "account_key": company._cp_identity(),
                "option_ids": [
                    Command.create({"external_id": key, "name": device["name"]})
                    for key, device in devices.items()
                ],
            }
        )
        wizard.printer_id = wizard.option_ids.filtered(lambda option: option.external_id == preferred)
        return wizard

    @api.model
    def _previous_job(self, picking):
        last = picking.cp_job_id
        if last.state == "queued" or (last.state == "error" and not last.rejected):
            raise UserError("У отгрузки уже есть задание. Проверьте его состояние в карточке.")
        return last

    def write(self, vals):
        if not self.env.su and vals.keys() - {"printer_id"}:
            raise AccessError("В этом окне можно изменить только принтер.")
        return super().write(vals)

    def action_send(self):
        self.ensure_one()
        self.check_access("write")
        if self.create_uid != self.env.user:
            raise AccessError("Откройте список принтеров заново.")
        picking = self.picking_id._check_cloudprint("write")
        jobs = picking.env["cloudprint.stock.job"]
        # A committed confirmation needs no lock, even while cron is dispatching it.
        if not jobs.search_count([("request_key", "=", self.request_key)], limit=1):
            picking.lock_for_update(allow_referencing=True)
            self._confirm(picking, jobs)
        return {"type": "ir.actions.client", "tag": "reload"}

    def _confirm(self, picking, jobs) -> None:
        company = picking.company_id
        company._cp_lock()
        identity = company._cp_identity()
        if not identity or self.company_id != company or self.account_key != identity:
            raise UserError("Аккаунт изменился. Откройте список принтеров заново.")
        if self._previous_job(picking) != self.previous_job_id:
            raise UserError("Лист уже отправлен. Для повторной печати откройте список принтеров заново.")
        selected = self.printer_id
        if not selected or selected.wizard_id != self:
            raise UserError("Выберите принтер из списка.")
        device = company._cp_client().printers().get(selected.external_id)
        if not device:
            raise UserError("Принтер больше недоступен. Откройте список заново.")
        jobs._enqueue(picking, self.request_key, identity, selected.external_id, device["name"])


class PrinterOption(models.TransientModel):
    _name = "cloudprint.stock.option"
    _description = "Принтер CloudPrint"

    wizard_id = fields.Many2one("cloudprint.stock.wizard", required=True, ondelete="cascade")
    name = fields.Char(required=True)
    external_id = fields.Char(required=True)
