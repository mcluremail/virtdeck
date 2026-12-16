"""Custom API ports must reach both proxmoxer and raw HTTP endpoints."""

from unittest.mock import patch

import pytest

from virtdeck.provider._session import ProxmoxSession


@pytest.mark.parametrize("port,expected", [(None, 8006), (8006, 8006), (8443, 8443)])
def test_pve_port_is_used_by_all_session_addresses(port, expected):
    cfg = {"host": "pve.example", "user": "u", "token_name": "t", "token_value": "s"}
    if port is not None:
        cfg["port"] = port
    with patch("virtdeck.provider._session.ProxmoxAPI") as api:
        session = ProxmoxSession(cfg)
        assert session.proxmox is api.return_value
        assert api.call_args.kwargs["port"] == expected
        assert session.base_url == f"https://pve.example:{expected}/api2/json"
