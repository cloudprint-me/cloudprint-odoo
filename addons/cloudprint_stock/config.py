import os

from odoo.api import Environment
from odoo.exceptions import UserError

from .defaults import CONNECTOR_URL
from .origin import connector_origin


def demo_mode() -> bool:
    return os.getenv("CLOUDPRINT_MODE") == "demo"


def connector_url(env: Environment, *, public: bool = False) -> str:
    url = None if public else os.getenv("CLOUDPRINT_CONNECTOR_API")
    url = url or os.getenv("CLOUDPRINT_CONNECTOR_PUBLIC")
    if not url:
        url = env["ir.config_parameter"].sudo().get_param("cloudprint_stock.connector_url", CONNECTOR_URL)
    try:
        return connector_origin(url, demo=demo_mode())
    except ValueError:
        raise UserError("Оператор ещё не настроил адрес сервиса подключения CloudPrint.") from None
