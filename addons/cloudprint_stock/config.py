import os
from hashlib import sha256

from odoo.api import Environment
from odoo.exceptions import UserError

from .defaults import CONNECTOR_URL
from .origin import service_origin


def demo_mode() -> bool:
    return os.getenv("CLOUDPRINT_MODE") == "demo"


def connector_url(env: Environment, *, public: bool = False) -> str:
    url = None if public else os.getenv("CLOUDPRINT_CONNECTOR_API")
    url = url or os.getenv("CLOUDPRINT_CONNECTOR_PUBLIC")
    if not url:
        url = env["ir.config_parameter"].sudo().get_param("cloudprint_stock.connector_url", CONNECTOR_URL)
    try:
        return service_origin(url, demo=demo_mode())
    except ValueError:
        raise UserError("Оператор ещё не настроил адрес сервиса подключения CloudPrint.") from None


class Endpoints:
    """Resolve trusted destinations once, before sending credentials."""

    def __init__(self, env: Environment):
        self.connector = connector_url(env)
        self.public = connector_url(env, public=True)
        if demo_mode():
            self.api = "http://demo-cloudprint:8192"
            account = "http://127.0.0.1:8192"
        else:
            try:
                self.api = service_origin(os.getenv("CLOUDPRINT_API_URL", "https://public-api.cloudprint.me"))
                account = service_origin(os.getenv("CLOUDPRINT_ACCOUNT_URL", "https://my.cloudprint.me"))
            except ValueError:
                raise UserError("Проверьте адреса CloudPrint в настройках сервера.") from None
        # The connector checks the same pair. A route identifier is never used as a URL.
        self.route = sha256(f"{self.api}\n{account}".encode()).hexdigest()
        self.key = sha256(f"{self.route}\n{self.connector}\n{self.public}".encode()).hexdigest()
