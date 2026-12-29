"""Shared by Odoo and the standalone package builder (no Odoo imports)."""

import re
from ipaddress import IPv6Address
from urllib.parse import urlsplit


def service_origin(value: str, *, demo_hosts: set[str] | None = None) -> str:
    if not value or not value.isascii() or re.search(r"[\s\x00-\x1f\x7f\\@?#%]", value):
        raise ValueError("Invalid service origin")
    url = urlsplit(value)
    host = url.hostname
    if not host or url.path not in ("", "/") or url.port == 0:
        raise ValueError("Invalid service origin")
    if demo_hosts is not None:
        if url.scheme != "http" or host not in demo_hosts:
            raise ValueError("Invalid demo origin")
    elif url.scheme != "https":
        raise ValueError("HTTPS required")
    if ":" in host:
        IPv6Address(host)
        host = f"[{host}]"
    elif len(host) > 253 or not all(
        re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in host.split(".")
    ):
        raise ValueError("Invalid service host")
    port = f":{url.port}" if url.port else ""
    if url.netloc.lower() != host + port:
        raise ValueError("Invalid service authority")
    return f"{url.scheme}://{host}" + ("" if port == ":443" and demo_hosts is None else port)
