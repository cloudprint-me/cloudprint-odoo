"""CloudPrint connector and public API. Never include request or response bodies in errors."""

import re
from typing import Any, TypedDict
from uuid import UUID

import requests
from odoo.exceptions import UserError

from .config import connector_url, demo_mode


class CloudPrintHTTPError(UserError):
    def __init__(self, status: int):
        self.status = status
        super().__init__(f"CloudPrint · HTTP {status}. Проверьте подключение в настройках.")


class Printer(TypedDict):
    name: str
    status: str
    agent_name: str


def _request(method: str, url: str, *, expected: int = 200, **kwargs: Any) -> dict:
    try:
        response = requests.request(method, url, timeout=(5, 25), allow_redirects=False, **kwargs)
        if response.status_code != expected:
            raise CloudPrintHTTPError(response.status_code)
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError
        return data
    except (requests.RequestException, ValueError):
        raise UserError("Не удалось получить ответ от CloudPrint. Повторите попытку.") from None


def connector(env, path: str, secret: str, body: dict | None = None) -> dict:
    return _request(
        "POST", connector_url(env) + path, headers={"Authorization": "Bearer " + secret}, json=body or {}
    )


def _uuid(value: object) -> str:
    if not isinstance(value, str) or str(UUID(value)) != value.lower():
        raise ValueError
    return value.lower()


def _printer(data: dict) -> Printer:
    name = data["name"]
    status = data["status"]
    agent = data["agent_name"]
    if (
        not isinstance(name, str)
        or not name.strip()
        or status not in {"online", "offline", "unknown"}
        or (agent is not None and not isinstance(agent, str))
    ):
        raise ValueError
    return Printer(name=name, status=status, agent_name=agent or "")


class PrintClient:
    def __init__(self, region: str, token: str):
        if region not in {"by", "me"} or not isinstance(token, str) or not re.fullmatch(r"[!-~]+", token):
            raise UserError("CloudPrint не вернул токен доступа.")
        origin = "http://demo-cloudprint:8192" if demo_mode() else "https://public-api.cloudprint." + region
        self._api = origin + "/api/v1"
        self._headers = {"Authorization": f"Bearer {token}"}

    def printers(self) -> dict[str, Printer]:
        devices = {}
        seen = set()
        params = {"limit": 100}
        while True:
            page = _request("GET", self._api + "/printers", headers=self._headers, params=params)
            try:
                if not isinstance(page["printers"], list):
                    raise ValueError
                for device in page["printers"]:
                    devices[_uuid(device["printer_id"])] = _printer(device)
                cursor = page["next_cursor"]
                if cursor is None:
                    return devices
                if not isinstance(cursor, str) or not cursor.strip() or cursor in seen:
                    raise ValueError
                seen.add(cursor)
                params = {"limit": 100, "cursor": cursor}
            except (KeyError, ValueError, TypeError):
                raise UserError("CloudPrint вернул некорректный список принтеров.") from None

    def send(self, printer_id: str, key: str, filename: str, encoded: str) -> str:
        data = _request(
            "POST",
            self._api + "/print-jobs/from-base64",
            expected=201,
            headers={**self._headers, "Idempotency-Key": key},
            json={
                "printer_id": printer_id,
                "document_format": "pdf",
                "document_filename": filename,
                "document_base64": encoded,
                "intent": "packing_slip",
                "copies": 1,
                "orientation": "portrait",
                "media_width_mm": 210,
                "media_height_mm": 297,
            },
        )
        try:
            if _uuid(data.get("printer_id")) != _uuid(printer_id):
                raise ValueError
            return _uuid(data.get("print_job_id"))
        except ValueError:
            raise UserError("Не удалось подтвердить приём задания. Проверьте очередь в CloudPrint.") from None
