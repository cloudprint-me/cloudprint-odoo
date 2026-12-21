"""Shared by Odoo and the standalone package builder (no Odoo imports)."""

import re
from urllib.parse import urlsplit


def connector_origin(value: str, *, demo: bool = False) -> str:
    if not value or re.search(r"[\s\x00-\x1f\x7f\\@?#%]", value):
        raise ValueError("Invalid connector origin")
    url = urlsplit(value)
    local = demo and url.scheme == "http" and url.hostname in {"127.0.0.1", "localhost", "connector"}
    if (
        not url.hostname
        or url.netloc.endswith(":")
        or url.port == 0
        or url.path not in ("", "/")
        or not (local or url.scheme == "https")
    ):
        raise ValueError("Invalid connector origin")
    return value.removesuffix("/")
