"""Shared PVE API addresses for provider, authentication and raw workers."""

from urllib.parse import quote

PVE_PORT = 8006


def pve_port(cfg: dict) -> int:
    return int(cfg.get("port") or PVE_PORT)


def api_base_url(host: str, port: int = PVE_PORT) -> str:
    return f"https://{quote(host, safe='[]:')}:{int(port)}/api2/json"


def pve_base_url(cfg: dict) -> str:
    return api_base_url(cfg["host"], pve_port(cfg))
