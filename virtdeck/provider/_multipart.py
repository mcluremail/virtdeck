"""Known-length streaming multipart body for requests and urllib3.

requests' files= eagerly reads files. An iterable with __len__ instead lets
urllib3 send each chunk directly, with Content-Length rather than chunked
transfer encoding (which PVE's upload endpoint does not accept).
"""

from __future__ import annotations

import os
import uuid

from urllib3.fields import RequestField


class MultipartUpload:
    def __init__(self, fp, filename: str, content: str, progress=None):
        boundary = uuid.uuid4().hex
        field = RequestField("content", content)
        field.make_multipart()
        file_field = RequestField("filename", fp, filename=filename)
        file_field.make_multipart(content_type="application/octet-stream")
        self.content_type = f"multipart/form-data; boundary={boundary}"
        self._prefix = (
            f"--{boundary}\r\n{field.render_headers()}{content}\r\n"
            f"--{boundary}\r\n{file_field.render_headers()}"
        ).encode()
        self._suffix = f"\r\n--{boundary}--\r\n".encode("ascii")
        self._fp = fp
        self._length = len(self._prefix) + os.fstat(fp.fileno()).st_size + len(self._suffix)
        self._progress = progress

    def __len__(self):
        return self._length

    def __iter__(self):
        sent = 0
        last_pct = -1

        def chunks():
            yield self._prefix
            while chunk := self._fp.read(65536):
                yield chunk
            yield self._suffix

        for chunk in chunks():
            yield chunk
            sent += len(chunk)
            pct = min(100, sent * 100 // self._length)
            if self._progress and pct != last_pct:
                self._progress(pct)
            last_pct = pct
