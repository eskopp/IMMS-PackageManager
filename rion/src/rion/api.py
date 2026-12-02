import hashlib
import json
from pathlib import Path
from typing import Any, BinaryIO
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener
from http.client import HTTPException

from .config import check_transport
from .errors import ApiError


CHUNK = 1024 * 1024


class _NoRedirect(HTTPRedirectHandler):
    """Never follow redirects, so the bearer token cannot leak to another host."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


class _MultipartFile:
    """File-like multipart/form-data body that streams from disk."""

    def __init__(self, field: str, path: Path, boundary: str) -> None:
        filename = quote(path.name, safe="._-")
        head = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field}\"; "
                f"filename=\"{filename}\"\r\nContent-Type: application/gzip\r\n\r\n").encode()
        self._parts: list[bytes | BinaryIO] = [head, path.open("rb"),
                                              f"\r\n--{boundary}--\r\n".encode()]
        self.length = len(head) + path.stat().st_size + len(f"\r\n--{boundary}--\r\n".encode())
        self._index = 0

    def read(self, size: int = -1) -> bytes:
        while self._index < len(self._parts):
            part = self._parts[self._index]
            if isinstance(part, bytes):
                self._index += 1
                if part:
                    return part
                continue
            data = part.read(size if size and size > 0 else CHUNK)
            if data:
                return data
            self._index += 1
        return b""

    def close(self) -> None:
        for part in self._parts:
            if not isinstance(part, bytes):
                part.close()


class ApiClient:
    def __init__(self, server: str, token: str | None = None, allow_insecure: bool = False,
                 timeout: float = 30) -> None:
        check_transport(server, allow_insecure)
        self.server = server.rstrip("/")
        self.token = token
        self.timeout = timeout
        self._opener = build_opener(_NoRedirect)

    def _request(self, method: str, path: str, data: Any = None,
                 headers: dict[str, str] | None = None) -> Any:
        merged = {"Accept": "application/json"}
        if self.token:
            merged["Authorization"] = f"Bearer {self.token}"
        merged.update(headers or {})
        request = Request(self.server + "/api/v1" + path, data=data, headers=merged, method=method)
        try:
            return self._opener.open(request, timeout=self.timeout)
        except HTTPError as exc:
            raise self._http_error(exc) from exc
        except (URLError, HTTPException, TimeoutError, OSError) as exc:
            raise ApiError(0, "network_error", f"Cannot reach server: {exc}") from exc

    @staticmethod
    def _http_error(exc: HTTPError) -> ApiError:
        try:
            detail = json.loads(exc.read().decode("utf-8")).get("detail", {})
            if isinstance(detail, dict):
                return ApiError(exc.code, str(detail.get("code", "http_error")),
                                str(detail.get("message", exc.reason)))
        except (json.JSONDecodeError, UnicodeDecodeError, AttributeError, OSError):
            pass
        return ApiError(exc.code, "http_error", f"HTTP {exc.code}: {exc.reason}")

    def request(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        data = None
        headers: dict[str, str] = {}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        with self._request(method, path, data, headers) as response:
            try:
                payload = response.read()
            except (OSError, HTTPException) as exc:
                raise ApiError(0, "network_error", f"Connection interrupted: {exc}") from exc
        try:
            return json.loads(payload) if payload else None
        except json.JSONDecodeError as exc:
            raise ApiError(0, "invalid_response", "Server returned invalid JSON") from exc

    def download(self, path: str, destination: Path, max_bytes: int,
                 expected_size: int | None = None) -> str:
        """Stream a file to disk and return its SHA-256 digest."""
        destination.parent.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256()
        received = 0
        with self._request("GET", path, headers={"Accept": "application/gzip"}) as response:
            announced = response.headers.get("Content-Length")
            limit = min(max_bytes, expected_size if expected_size is not None else max_bytes)
            too_large = (ApiError(0, "download_too_large",
                                  "Download is larger than the size the server announced for this package")
                         if expected_size is not None and expected_size <= max_bytes else
                         ApiError(0, "download_too_large",
                                  "Download is larger than the allowed archive size (setting limits.max_archive_mb)"))
            if announced and announced.isdigit() and int(announced) > limit:
                raise too_large
            try:
                with destination.open("wb") as handle:
                    while chunk := response.read(CHUNK):
                        received += len(chunk)
                        if received > limit:
                            raise too_large
                        digest.update(chunk)
                        handle.write(chunk)
            except (OSError, HTTPException) as exc:
                raise ApiError(0, "network_error", f"Download interrupted: {exc}") from exc
        if expected_size is not None and received != expected_size:
            raise ApiError(0, "download_incomplete",
                           f"Expected {expected_size} bytes but received {received}")
        return digest.hexdigest()

    def upload(self, path: str, archive: Path) -> Any:
        boundary = "rion-" + hashlib.sha256(archive.name.encode()).hexdigest()[:24]
        body = _MultipartFile("file", archive, boundary)
        try:
            with self._request("POST", path, body, {
                    "Content-Type": f"multipart/form-data; boundary={boundary}",
                    "Content-Length": str(body.length)}) as response:
                return json.loads(response.read())
        finally:
            body.close()

    @staticmethod
    def quote(value: str) -> str:
        return quote(value, safe="")

    @staticmethod
    def query(**params: str) -> str:
        return "?" + urlencode(params) if params else ""
