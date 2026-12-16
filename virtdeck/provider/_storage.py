"""StorageAPI — storage content PVE endpoints.

Covers: /nodes/{node}/storage, /nodes/{node}/storage/{storage}/content,
upload (multipart), download-url, and content move/delete.
"""

from __future__ import annotations

import os

from ._errors import (
    ANYEVENT_HINTS,
    ProxmoxApiError,
    describe_anyevent,
    from_exception,
)
from ._multipart import MultipartUpload
from ._session import ProxmoxSession, _q


class StorageAPI:
    """Storage content PVE API methods."""

    def __init__(self, session: ProxmoxSession) -> None:
        self._s = session

    def list_node_storage(self, node: str) -> list[dict]:
        """GET /nodes/{node}/storage — usage per node storage (Fleet Health)."""
        return self._s.call(self._s.proxmox.nodes(_q(node)).storage.get)

    def list_content(self, node: str, storage: str, content: str | None = None) -> list[dict]:
        """GET /nodes/{node}/storage/{storage}/content."""
        params: dict = {}
        if content:
            params["content"] = content
        return self._s.call(
            self._s.proxmox.nodes(_q(node)).storage(_q(storage)).content.get, **params
        )

    def delete_content(self, node: str, storage: str, volid: str) -> object:
        """DELETE /nodes/{node}/storage/{storage}/content/{volid}."""
        return self._s.call(
            self._s.proxmox.nodes(_q(node)).storage(_q(storage))
            .content(_q(volid)).delete
        )

    def move_content(self, node: str, storage: str, volid: str,
                     target_storage: str, target_vmid: int = 0,
                     delete_source: bool = False) -> object:
        """POST /nodes/{node}/storage/{storage}/content/{volid} — move."""
        params: dict = {"target_storage": target_storage}
        if target_vmid:
            params["target_vmid"] = target_vmid
        if delete_source:
            params["delete"] = 1
        return self._s.call(
            self._s.proxmox.nodes(_q(node)).storage(_q(storage))
            .content(_q(volid)).post,
            **params,
        )

    def download_url(self, node: str, storage: str, **params) -> object:
        """POST /nodes/{node}/storage/{storage}/download-url."""
        return self._s.call(
            self._s.proxmox.nodes(_q(node)).storage(_q(storage)).post,
            "download-url", **params,
        )

    def upload_file(self, node: str, storage: str, content_type: str,
                    file_path: str, timeout: int = 300,
                    progress_callback=None) -> str:
        """POST /nodes/{node}/storage/{storage}/upload (multipart).

        Streams multipart data because requests' files= buffers the whole file.
        Returns UPID string on success.
        """
        file_name = os.path.basename(file_path)
        url = (
            f"{self._s.base_url}/nodes/{_q(node)}/storage/{_q(storage)}/upload"
        )
        headers = {"Authorization": self._s.auth_header}

        import requests

        with open(file_path, "rb") as fp:
            data = MultipartUpload(fp, file_name, content_type, progress_callback)
            headers["Content-Type"] = data.content_type
            try:
                resp = requests.post(
                    url, headers=headers, data=data,
                    verify=self._s.verify, timeout=timeout,
                    allow_redirects=False, proxies=self._s.request_proxies,
                )
            except requests.exceptions.RequestException as exc:
                # network-level failures classified like every other call
                # (timeout → ProxmoxTimeoutError, DNS/TLS/conn → network)
                raise from_exception(exc) from exc
            if not resp.ok:
                raise self._upload_error(resp)
            try:
                body = resp.json()
            except ValueError:
                # 200 with a non-JSON body — broken server answer, no crash
                raise ProxmoxApiError(
                    f"upload response is not valid JSON: {resp.text[:200]!r}",
                    status_code=resp.status_code,
                ) from None
            if not isinstance(body, dict):
                raise ProxmoxApiError(
                    f"unexpected upload response: {str(body)[:200]!r}",
                    status_code=resp.status_code,
                )
            upid = body.get("data", "")
            return upid if isinstance(upid, str) else str(upid)

    @staticmethod
    def _upload_error(resp) -> ProxmoxApiError:
        """Build a classified error from a failed upload response.

        Keeps the available diagnostic text (PVE JSON message, reason,
        raw body snippet) without ever raising during parsing.
        """
        status = resp.status_code
        msg = ""
        try:
            body = resp.json()
            d = body.get("data", body)
            msg = d.get("message", "") if isinstance(d, dict) else str(d)
            if not msg and isinstance(body, dict):
                msg = body.get("message", "")
        except ValueError:
            msg = ""
        if not msg:
            msg = resp.reason or resp.text[:200]
        if status in ANYEVENT_HINTS:
            msg = f"HTTP {status} — {describe_anyevent(status)} | {msg}"
        return ProxmoxApiError(f"HTTP {status}: {msg}"[:500], status_code=status)
