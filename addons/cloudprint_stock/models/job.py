import base64

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from ..client import CloudPrintHTTPError


class PrintJob(models.Model):
    _name = "cloudprint.stock.job"
    _description = "Задание печати CloudPrint"
    _order = "id desc"

    picking_id = fields.Many2one("stock.picking", required=True, ondelete="cascade", index=True)
    company_id = fields.Many2one("res.company", required=True, readonly=True, index=True)
    request_key = fields.Char(required=True, readonly=True)
    _unique_request_key = models.Constraint("UNIQUE(request_key)", "Задание уже создано.")
    account_key = fields.Char(required=True, groups="base.group_system")
    printer_id = fields.Char(required=True)
    printer_name = fields.Char(required=True)
    payload = fields.Binary(attachment=False, groups=fields.NO_ACCESS)
    state = fields.Selection(
        [("queued", "Queued"), ("accepted", "Accepted by CloudPrint"), ("error", "Sending failed")],
        default="queued",
        required=True,
        index=True,
    )
    first_submission = fields.Boolean(default=True)
    rejected = fields.Boolean()
    receipt = fields.Char()
    error = fields.Char()

    @api.model
    def _enqueue(self, picking, request_key: str, account_key: str, printer_id: str, name: str) -> None:
        payload = base64.b64encode(picking._slip())
        job = self.sudo().create(
            {
                "picking_id": picking.id,
                "company_id": picking.company_id.id,
                "request_key": request_key,
                "printer_id": printer_id,
                "printer_name": name,
                "payload": payload,
                "account_key": account_key,
            }
        )
        picking.sudo().cp_job_id = job
        self.env.ref("cloudprint_stock.cron_dispatch").sudo()._trigger()

    def _retry(self, picking) -> None:
        self.ensure_one()
        self.check_access("read")
        self.lock_for_update()
        if (
            self.picking_id != picking
            or self.company_id != picking.company_id
            or self.create_uid != self.env.user
        ):
            raise AccessError("Повторить отправку может сотрудник, создавший задание.")
        if self.state == "error" and not self.rejected:
            self._check_account()
            self.sudo().write({"state": "queued", "error": False})
            self.env.ref("cloudprint_stock.cron_dispatch").sudo()._trigger()

    def _check_account(self) -> None:
        if self.sudo().account_key != self.company_id._cp_identity():
            raise UserError("Настройки аккаунта изменились. Восстановите подключение для этого задания.")

    def _check_ready(self) -> None:
        self.ensure_one()
        company = self.company_id
        picking = self.picking_id
        user = self.create_uid
        if (
            not user.active
            or company not in user.company_ids
            or company != picking.company_id
            or picking.cp_job_id != self
        ):
            raise UserError("Проверьте отгрузку и доступ сотрудника к складу.")
        picking.with_user(user).with_context(allowed_company_ids=[company.id])._check_cloudprint("write")
        self._check_account()
        if not self.payload:
            raise UserError("У задания нет документа для печати.")

    def _reject(self, status: int) -> None:
        previous = self.search(
            [
                ("picking_id", "=", self.picking_id.id),
                ("company_id", "=", self.company_id.id),
                ("state", "=", "accepted"),
            ],
            limit=1,
        )
        message = f"CloudPrint отклонил документ (HTTP {status}). Проверьте лист и выберите принтер заново."
        if previous.receipt:
            message += f" Предыдущее принятое задание № {previous.receipt}."
        self.write({"state": "error", "rejected": True, "error": message, "payload": False})

    def _dispatch(self, first: bool) -> None:
        try:
            self._check_ready()
            client = self.company_id._cp_client()
        except UserError:
            # No print request was made, even if the connector itself returned 422.
            self.first_submission = first
            raise
        try:
            receipt = client.send(
                self.printer_id,
                self.request_key,
                f"packing-slip-{self.picking_id.id}.pdf",
                self.payload.decode("ascii"),
            )
        except CloudPrintHTTPError as error:
            if error.status not in {400, 413, 415, 422}:
                raise
            if not first:
                raise UserError(
                    "Не удалось подтвердить предыдущую отправку. Проверьте очередь в CloudPrint."
                ) from None
            self._reject(error.status)
        else:
            self.write({"state": "accepted", "receipt": receipt, "payload": False})

    def _lock_queued(self) -> bool:
        return bool(self.try_lock_for_update() and self.state == "queued")

    @api.model
    def _cron_dispatch(self):
        queue = self.sudo().with_context(bin_size=False)
        cron = self.env["ir.cron"]
        scheduled = self.env.context.get("cron_id")
        pending = [("state", "=", "queued")]
        for job in queue.search(pending, order="id", limit=10):
            if not job._lock_queued():
                continue
            first = job.first_submission
            if first:
                # Persist the attempt before sending. A worker can die after the POST.
                job.first_submission = False
                if scheduled:
                    time_left = cron._commit_progress(remaining=queue.search_count(pending))
                    if not time_left:
                        # No POST occurred. Undo the reservation only if we still own the queued job.
                        if job._lock_queued():
                            job.first_submission = True
                        return
                    if not job._lock_queued():
                        continue
            if not job.picking_id.try_lock_for_update(
                allow_referencing=True
            ) or not job.company_id.try_lock_for_update(allow_referencing=True):
                job.first_submission = first
                continue
            try:
                job.with_company(job.company_id)._dispatch(first)
            except AccessError:
                job.write({"state": "error", "error": "Проверьте доступ сотрудника к складу."})
            except UserError as error:
                job.write({"state": "error", "error": str(error)})
            if scheduled and not cron._commit_progress(1, remaining=queue.search_count(pending)):
                return
        self.env["cloudprint.stock.retired"].sudo()._revoke()
