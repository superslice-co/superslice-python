from __future__ import annotations

import json
import os
from typing import Any, BinaryIO, Dict, Mapping, Optional, Tuple, Union
from urllib.parse import quote

import httpx

from .errors import SupersliceError, error_for

__version__ = "1.1.0"
DEFAULT_BASE_URL = "https://api.superslice.co"
USER_AGENT = f"superslice-python/{__version__}"

FileInput = Union[str, "os.PathLike[str]", bytes, BinaryIO]


def seg(value: str) -> str:
    """Percent-encode one path segment or query value; releases contain '@' and '+'."""
    return quote(value, safe="")


def resolve_key(api_key: Optional[str]) -> str:
    key = api_key or os.environ.get("SUPERSLICE_API_KEY")
    if not key:
        raise SupersliceError("No API key. Pass api_key=... or set SUPERSLICE_API_KEY.")
    return key


def read_file(file: FileInput, filename: Optional[str]) -> Tuple[str, bytes]:
    # The whole file is read into memory (the API caps uploads at 95 MB) so a retry can resend it.
    if isinstance(file, (str, os.PathLike)):
        path = os.fspath(file)
        with open(path, "rb") as f:
            return filename or os.path.basename(path), f.read()
    if isinstance(file, bytes):
        return filename or "model.stl", file
    name = os.path.basename(str(getattr(file, "name", ""))) or "model.stl"
    return filename or name, file.read()


class Request:
    """A prepared request. Both clients run it through their own transport loop."""

    def __init__(
        self,
        method: str,
        path: str,
        *,
        query: Optional[Mapping[str, Any]] = None,
        json_body: Any = None,
        files: Optional[Dict[str, Tuple[str, bytes, str]]] = None,
        data: Optional[Dict[str, str]] = None,
        headers: Optional[Dict[str, str]] = None,
        retry: bool = True,
    ) -> None:
        self.method = method
        self.path = path
        self.query = {k: v for k, v in (query or {}).items() if v is not None}
        self.json_body = json_body
        self.files = files
        self.data = data
        self.headers = headers or {}
        self.retry = retry

    def kwargs(self) -> Dict[str, Any]:
        kw: Dict[str, Any] = {"params": self.query or None, "headers": self.headers}
        if self.files is not None:
            kw["files"], kw["data"] = self.files, self.data
        elif self.json_body is not None:
            kw["json"] = self.json_body
        return kw


def slice_create_request(
    params: Mapping[str, Any],
    file: Optional[FileInput],
    filename: Optional[str],
    idempotency_key: Optional[str],
) -> Request:
    headers = {"Idempotency-Key": idempotency_key} if idempotency_key else {}
    # Retrying a POST that creates a slice could slice twice, so only with a key.
    retry = idempotency_key is not None
    if file is None:
        return Request("POST", "/v1/slices", json_body=dict(params), headers=headers, retry=retry)
    if "model" in params:
        raise ValueError("pass either a file or params['model'], not both")
    name, content = read_file(file, filename)
    return Request(
        "POST",
        "/v1/slices",
        files={"file": (name, content, "application/octet-stream")},
        data={"request": json.dumps(params)},
        headers=headers,
        retry=retry,
    )


def preset_create_request(file: FileInput, slicer: Optional[str], filename: Optional[str]) -> Request:
    name, content = read_file(file, filename)
    return Request(
        "POST",
        "/v1/presets",
        files={"file": (name, content, "application/octet-stream")},
        data={"slicer": slicer} if slicer else None,
        retry=False,
    )


def retry_after_of(resp: httpx.Response) -> Optional[float]:
    raw: Optional[str] = resp.headers.get("retry-after")
    try:
        return float(raw) if raw is not None else None
    except ValueError:
        return None


def parse_response(resp: httpx.Response) -> Any:
    """Return the JSON body, None for 204, or the mapped error to raise."""
    if resp.status_code < 400:
        return None if resp.status_code == 204 or not resp.content else resp.json()
    try:
        body: Any = resp.json()
    except ValueError:
        body = resp.text
    return error_for(resp.status_code, body, retry_after_of(resp))


def retry_delay(attempt: int, err: SupersliceError) -> Optional[float]:
    """Seconds to wait before the next try, or None when this error is final."""
    if err.status == 429:
        return err.retry_after if err.retry_after is not None else 1.0
    if err.status is None or err.status >= 500:
        return 0.5 * float(2**attempt)
    return None
