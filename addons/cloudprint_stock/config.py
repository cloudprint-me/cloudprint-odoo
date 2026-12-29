import os
from hashlib import sha256

from odoo.api import Environment
from odoo.exceptions import UserError

from .defaults import CONNECTOR_URL
from .origin import service_origin


def demo_mode() -> bool:
    return os.getenv("CLOUDPRINT_MODE") == "demo"


def _demo_hosts() -> set[str] | None:
    mode = os.getenv("CLOUDPRINT_MODE")
    if mode == "demo":
        return {host.strip().lower() for host in os.getenv("CLOUDPRINT_DEMO_HOSTS", "").split(",")}
    if mode == "live" or (
        mode is None and not any(name.startswith("CLOUDPRINT_DEMO_") for name in os.environ)
    ):
        return None
    raise UserError("Проверьте адреса CloudPrint в настройках сервера.")


def _connector_urls(env: Environment) -> tuple[str, str]:
    public = (
        os.getenv("CLOUDPRINT_CONNECTOR_PUBLIC")
        or env["ir.config_parameter"].sudo().get_param("cloudprint_stock.connector_url", CONNECTOR_URL)
        or ""
    )
    return os.getenv("CLOUDPRINT_CONNECTOR_API") or public, public


def direct_connection(env: Environment) -> bool:
    return not any(_connector_urls(env))


class Endpoints:
    """Resolve trusted destinations once, before sending credentials."""

    def __init__(self, env: Environment):
        demo_hosts = _demo_hosts()
        if demo_hosts is not None:
            api = os.getenv("CLOUDPRINT_DEMO_API_URL", "")
            account = os.getenv("CLOUDPRINT_DEMO_ACCOUNT_URL", "")
        else:
            api = os.getenv("CLOUDPRINT_API_URL", "https://public-api.cloudprint.me")
            account = os.getenv("CLOUDPRINT_ACCOUNT_URL", "https://my.cloudprint.me")
        try:
            self.api = service_origin(api, demo_hosts=demo_hosts)
            account = service_origin(account, demo_hosts=demo_hosts)
        except ValueError:
            raise UserError("Проверьте адреса CloudPrint в настройках сервера.") from None

        connector, public = _connector_urls(env)
        self.direct = not (connector or public)
        if self.direct:
            self.connector = self.api + "/developer-api/v1/stores"
            self.public = account + "/account-api/v1/stores"
        else:
            try:
                self.connector = service_origin(connector, demo_hosts=demo_hosts)
                self.public = service_origin(public, demo_hosts=demo_hosts)
            except ValueError:
                raise UserError("Оператор ещё не настроил адрес сервиса подключения CloudPrint.") from None

        # The connector checks the same pair. A route identifier is never used as a URL.
        self.route = sha256(f"{self.api}\n{account}".encode()).hexdigest()
        self.key = sha256(f"{self.route}\n{self.connector}\n{self.public}".encode()).hexdigest()
