from __future__ import annotations

import asyncio
import time
from typing import Any, AsyncIterator, Dict, List, Literal, Mapping, Optional

import httpx

from . import types as t
from ._core import (
    DEFAULT_BASE_URL,
    USER_AGENT,
    FileInput,
    Request,
    parse_response,
    preset_create_request,
    resolve_key,
    retry_delay,
    seg,
    slice_create_request,
)
from .errors import APIConnectionError, APITimeoutError, SupersliceError
from .webhooks import Webhooks


class _Resource:
    def __init__(self, client: "AsyncSuperslice") -> None:
        self._c = client


class Slices(_Resource):
    async def create(
        self,
        params: Mapping[str, Any],
        file: Optional[FileInput] = None,
        *,
        filename: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> t.Slice:
        """Create a slice. With `file` (path, bytes or binary file object) it is sent as multipart;
        without one, `params["model"]` names an uploaded model or a source URL."""
        return await self._c._send(slice_create_request(params, file, filename, idempotency_key))  # type: ignore[no-any-return]

    async def get(self, id: str) -> t.Slice:
        return await self._c._send(Request("GET", f"/v1/slices/{seg(id)}"))  # type: ignore[no-any-return]

    async def list(self, *, limit: Optional[int] = None, cursor: Optional[str] = None) -> t.SliceList:
        return await self._c._send(Request("GET", "/v1/slices", query={"limit": limit, "cursor": cursor}))  # type: ignore[no-any-return]

    async def list_all(self, *, limit: Optional[int] = None) -> AsyncIterator[t.Slice]:
        """Iterate every slice, following `next_cursor` page by page."""
        cursor: Optional[str] = None
        while True:
            page = await self.list(limit=limit, cursor=cursor)
            for item in page["data"]:
                yield item
            cursor = page["next_cursor"]
            if not cursor:
                return

    async def wait(self, id: str, *, interval: float = 2.0, timeout: float = 600.0) -> t.Slice:
        """Poll until the slice succeeded or failed. A failed slice is returned, not raised."""
        deadline = time.monotonic() + timeout
        while True:
            s = await self.get(id)
            if s["status"] in ("succeeded", "failed"):
                return s
            if time.monotonic() + interval > deadline:
                raise APITimeoutError(f"slice {id} not finished after {timeout:g}s (status {s['status']})")
            await asyncio.sleep(interval)


class Models(_Resource):
    async def get(self, id: str) -> t.Model:
        return await self._c._send(Request("GET", f"/v1/models/{seg(id)}"))  # type: ignore[no-any-return]

    async def delete(self, id: str) -> t.Model:
        return await self._c._send(Request("DELETE", f"/v1/models/{seg(id)}"))  # type: ignore[no-any-return]


class Engines(_Resource):
    async def list(self, *, status: Optional[Literal["all"]] = None) -> t.EngineList:
        """status="all" also returns retired releases."""
        return await self._c._send(Request("GET", "/v1/engines", query={"status": status}))  # type: ignore[no-any-return]

    async def printers(self, release: str) -> t.PrinterList:
        return await self._c._send(Request("GET", f"/v1/engines/{seg(release)}/printers"))  # type: ignore[no-any-return]

    async def processes(self, release: str, printer: str) -> t.ProcessList:
        return await self._c._send(Request("GET", f"/v1/engines/{seg(release)}/processes", query={"printer": printer}))  # type: ignore[no-any-return]

    async def filaments(self, release: str, printer: str) -> t.FilamentList:
        return await self._c._send(Request("GET", f"/v1/engines/{seg(release)}/filaments", query={"printer": printer}))  # type: ignore[no-any-return]

    async def plate_types(self, release: str, printer: str) -> t.PlateTypeList:
        return await self._c._send(Request("GET", f"/v1/engines/{seg(release)}/plate-types", query={"printer": printer}))  # type: ignore[no-any-return]


class Presets(_Resource):
    async def create(
        self, file: FileInput, slicer: Optional[str] = None, *, filename: Optional[str] = None
    ) -> t.PresetList:
        """Upload preset files. `slicer` is needed except for PrusaSlicer .ini files."""
        return await self._c._send(preset_create_request(file, slicer, filename))  # type: ignore[no-any-return]

    async def list(self) -> t.PresetList:
        return await self._c._send(Request("GET", "/v1/presets"))  # type: ignore[no-any-return]

    async def get(self, id: str) -> t.Preset:
        return await self._c._send(Request("GET", f"/v1/presets/{seg(id)}"))  # type: ignore[no-any-return]

    async def update(self, id: str, *, name: str) -> t.Preset:
        return await self._c._send(Request("PATCH", f"/v1/presets/{seg(id)}", json_body={"name": name}))  # type: ignore[no-any-return]

    async def delete(self, id: str) -> None:
        await self._c._send(Request("DELETE", f"/v1/presets/{seg(id)}"))


class Pricing(_Resource):
    async def get(self) -> t.PricingResponse:
        return await self._c._send(Request("GET", "/v1/pricing"))  # type: ignore[no-any-return]

    async def set(self, rules: Mapping[str, Any]) -> t.PricingResponse:
        return await self._c._send(Request("PUT", "/v1/pricing", json_body=dict(rules)))  # type: ignore[no-any-return]

    async def delete(self) -> None:
        await self._c._send(Request("DELETE", "/v1/pricing"))


class Slicers(_Resource):
    async def list(self) -> t.SlicerList:
        return await self._c._send(Request("GET", "/v1/slicers"))  # type: ignore[no-any-return]

    async def update(
        self, slicer: str, *, mode: str, versions: Optional[List[t.SlicerVersionInput]] = None
    ) -> t.SlicerSetting:
        """mode="pick" takes versions, e.g. [{"app_version": "02.09.01.70", "presets": "latest"}]."""
        body: Dict[str, Any] = {"mode": mode}
        if versions is not None:
            body["versions"] = versions
        return await self._c._send(Request("PUT", f"/v1/slicers/{seg(slicer)}", json_body=body))  # type: ignore[no-any-return]


class AsyncSuperslice:
    """Asynchronous client. Use as an async context manager or await aclose()."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        *,
        base_url: str = DEFAULT_BASE_URL,
        timeout: float = 60.0,
        max_retries: int = 2,
        http_client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        self.max_retries = max_retries
        self._http = http_client or httpx.AsyncClient(timeout=timeout)
        self._base = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {resolve_key(api_key)}", "User-Agent": USER_AGENT}
        self.slices = Slices(self)
        self.models = Models(self)
        self.engines = Engines(self)
        self.presets = Presets(self)
        self.pricing = Pricing(self)
        self.slicers = Slicers(self)
        self.webhooks = Webhooks()

    async def __aenter__(self) -> "AsyncSuperslice":
        return self

    async def __aexit__(self, *exc: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._http.aclose()

    async def _send(self, req: Request) -> Any:
        kw = req.kwargs()
        kw["headers"] = {**self._headers, **req.headers}
        for attempt in range(self.max_retries + 1):
            err: SupersliceError
            try:
                resp = await self._http.request(req.method, self._base + req.path, **kw)
            except httpx.TimeoutException as e:
                err = APITimeoutError(f"request timed out: {e}")
            except httpx.HTTPError as e:
                err = APIConnectionError(f"connection failed: {e}")
            else:
                out = parse_response(resp)
                if not isinstance(out, SupersliceError):
                    return out
                err = out
            delay = retry_delay(attempt, err) if req.retry else None
            if delay is None or attempt >= self.max_retries:
                raise err
            await asyncio.sleep(delay)
        raise AssertionError("unreachable")
