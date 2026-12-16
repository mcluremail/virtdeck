"""Use the real requests/urllib3 transport to catch truncated multipart uploads."""

from email.parser import BytesParser
from email.policy import default
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread

from virtdeck.provider import ProxmoxSession, StorageAPI


def test_upload_reaches_http_server_intact(tmp_path, monkeypatch):
    content = bytes(range(256)) * 4096
    path = tmp_path / "test.iso"
    path.write_bytes(content)
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.connection.settimeout(5)
            body = self.rfile.read(int(self.headers["Content-Length"]))
            message = BytesParser(policy=default).parsebytes(
                ("Content-Type: " + self.headers["Content-Type"] + "\r\n\r\n").encode()
                + body)
            received.append((self.path, self.headers.get("Transfer-Encoding"),
                             [part.get_payload(decode=True) for part in message.iter_parts()]))
            response = b'{"data":"UPID:local"}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

        def log_message(self, *args):
            pass

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        server.timeout = 5
        thread = Thread(target=server.handle_request, daemon=True)
        thread.start()
        monkeypatch.setenv("NO_PROXY", "127.0.0.1")
        monkeypatch.setattr(ProxmoxSession, "base_url", property(
            lambda self: f"http://127.0.0.1:{server.server_port}/api2/json"))
        session = ProxmoxSession({"host": "fake", "user": "u", "token_name": "t",
                                  "token_value": "fake"})
        progress = []
        try:
            result = StorageAPI(session).upload_file(
                "n1", "local", "iso", str(path), timeout=5,
                progress_callback=progress.append)
        finally:
            thread.join(timeout=6)
        assert not thread.is_alive()
    assert result == "UPID:local"
    assert received == [("/api2/json/nodes/n1/storage/local/upload", None, [b"iso", content])]
    assert progress == sorted(set(progress))
    assert progress[-1] == 100
