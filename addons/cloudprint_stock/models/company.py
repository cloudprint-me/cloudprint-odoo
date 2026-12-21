import re

from odoo import api, fields, models
from odoo.exceptions import UserError

from ..client import PrintClient, connector
from ..config import demo_mode


class Company(models.Model):
    _inherit = "res.company"

    cp_link_id = fields.Char(copy=False, groups="base.group_system")
    cp_link_secret = fields.Char(copy=False, groups=fields.NO_ACCESS)
    cp_pending_flow = fields.Char(copy=False, groups=fields.NO_ACCESS)
    cp_region = fields.Char(copy=False, groups="base.group_system")
    cp_link_demo = fields.Boolean(copy=False, groups="base.group_system")
    cp_account_id = fields.Char(copy=False, groups="base.group_system")
    cp_account_name = fields.Char(copy=False, groups="base.group_system")
    cp_default_printer = fields.Char(copy=False, groups="base.group_system")
    cp_print_lang = fields.Char(default="auto", groups="base.group_system")

    @api.model
    def _has_field_access(self, field, operation):
        # Only the connector callback and disconnect can change the account behind a link.
        if (
            operation == "write"
            and not self.env.su
            and field.name in {"cp_link_id", "cp_link_demo", "cp_region", "cp_account_id", "cp_account_name"}
        ):
            return False
        return super()._has_field_access(field, operation)

    def _cp_identity(self) -> str:
        company = self.sudo()
        if (
            not company
            or company.cp_link_demo != demo_mode()
            or company.cp_region not in {"by", "me"}
            or not company.cp_account_id
            or not re.fullmatch("[a-f0-9]{48}", company.cp_link_id or "")
            or not re.fullmatch("[a-f0-9]{64}", company.cp_link_secret or "")
        ):
            return ""
        mode = "demo" if company.cp_link_demo else "live"
        return f"{mode}/{company.cp_region}/{company.cp_account_id}"

    def _cp_client(self) -> PrintClient:
        self.ensure_one()
        if not self._cp_identity():
            raise UserError("Подключите аккаунт CloudPrint в настройках склада.")
        company = self.sudo()
        credentials = connector(self.env, f"/flows/{company.cp_link_id}/token", company.cp_link_secret)
        return PrintClient(company.cp_region, credentials.get("token"))

    def _cp_lock(self) -> None:
        self.ensure_one()
        self.lock_for_update(allow_referencing=True)
        self.invalidate_recordset()

    def _cp_replace(self, values: dict) -> None:
        self.ensure_one()
        company = self.sudo()
        if company.cp_link_id and company.cp_link_id != values.get("cp_link_id"):
            self.env["cloudprint.stock.retired"]._schedule(
                company.cp_link_id, company.cp_link_secret, company.cp_link_demo
            )
        company.write({**values, "cp_pending_flow": False})


class RetiredConnection(models.Model):
    _name = "cloudprint.stock.retired"
    _description = "Отзыв прежнего подключения CloudPrint"

    link = fields.Char(required=True)
    secret = fields.Char(required=True, groups=fields.NO_ACCESS)
    demo = fields.Boolean()

    def _schedule(self, link: str, secret: str, demo: bool) -> None:
        self.sudo().create({"link": link, "secret": secret, "demo": demo})
        self.env.ref("cloudprint_stock.cron_dispatch").sudo()._trigger()

    def _revoke(self) -> None:
        for old in self.search([("demo", "=", demo_mode())], order="write_date, id", limit=20):
            if not old.try_lock_for_update():
                continue
            try:
                reply = connector(self.env, f"/flows/{old.link}/disconnect", old.secret)
            except UserError:
                reply = {}
            if reply.get("ok") is True:
                old.unlink()
            else:
                # Move failures behind the next batch without losing their credentials.
                old.write({"write_date": fields.Datetime.now()})
