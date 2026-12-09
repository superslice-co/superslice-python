<p align="center">
  <a href="https://superslice.co"><img src=".github/banner.png" alt="Superslice for Python" width="100%"></a>
</p>

<p align="center">
  <a href="https://github.com/superslice-co/superslice-python/actions/workflows/ci.yml"><img src="https://github.com/superslice-co/superslice-python/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-121314" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/licence-MIT-97d9c2" alt="MIT licence">
</p>

<p align="center">
  <a href="https://docs.superslice.co">Docs</a> ·
  <a href="https://docs.superslice.co/api/post-slices">API reference</a> ·
  <a href="https://app.superslice.co/keys">Get an API key</a> ·
  <a href="https://status.superslice.co">Status</a>
</p>

# Superslice for Python

Superslice is a slicing API for 3D print quotes: send a model and get print time, filament use and a price from the real Bambu Studio, PrusaSlicer, Creality Print, ElegooSlicer or OrcaSlicer engine.

Python 3.10 or newer. The only dependency is `httpx`.

## Install

```sh
pip install superslice
```

## Quickstart

```python
from superslice import Superslice

client = Superslice()  # reads SUPERSLICE_API_KEY, or pass api_key="sk_..."

slice = client.slices.create(
    {
        "slicer": "bambu-studio",
        "printer": "Bambu Lab A1 0.4 nozzle",
        "process": "0.20mm Standard @BBL A1",
        "filament": "Bambu PLA Basic @BBL A1",
    },
    file="cube.stl",  # a path, bytes, or a binary file object
)

slice = client.slices.wait(slice["id"])  # polls until succeeded or failed

if slice["status"] == "succeeded":
    result = slice["result"]
    print(result["print_time_s"], "s")
    print(result["filament_g"], "g")
    if slice["price"]:
        print(slice["price"]["total_minor"], slice["price"]["currency"])  # integer minor units
else:
    print("failed:", slice["error"]["code"])
```

To slice a model you already uploaded or a public URL, leave out `file` and pass `"model": {"id": "mdl_..."}` or `"model": {"source_url": "https://..."}` in the params.

`AsyncSuperslice` has the same methods as coroutines:

```python
import asyncio
from superslice import AsyncSuperslice

async def main():
    async with AsyncSuperslice() as client:
        s = await client.slices.create(params, file="cube.stl")
        s = await client.slices.wait(s["id"])
        async for item in client.slices.list_all():
            print(item["id"])

asyncio.run(main())
```

Responses are plain dicts. `superslice.types` has a `TypedDict` for every shape, so type checkers know the fields. Fields the API adds later stay in the dict.

## Catalogue lookup

```python
engines = client.engines.list()["data"]
release = next(e["id"] for e in engines if e["slicer"] == "bambu-studio" and e["status"] == "active")

printers = client.engines.printers(release)["data"]
name = printers[0]["name"]
client.engines.processes(release, name)
client.engines.filaments(release, name)
client.engines.plate_types(release, name)
```

`client.engines.list(status="all")` also returns retired releases, with their dates and the vendor's change notes. A slice's `engine_release` also accepts a bare slicer version such as `"02.09.02.62"`.

To choose slicer versions, list them and give each a preset version, or `latest` to follow new ones:

```python
client.slicers.update("bambu-studio", mode="pick", versions=[
    {"app_version": "02.09.01.70", "presets": "latest"},
    {"app_version": "02.08.00.67", "presets": "02.08.00.60"},
])
```

Releases contain `@` and `+`. The library percent-encodes them for you.

## Idempotency

Pass an idempotency key and a repeated call returns the same slice instead of slicing again:

```python
client.slices.create(params, file="cube.stl", idempotency_key="order-1042-line-1")
```

Use one key per quote request, such as the order id plus the line item id, or a UUID you save with the line. A second file in the same order, or a shopper who changes the file or settings, needs a new key. The same key with a different file or settings raises `ConflictError` with code `idempotency_conflict`.

## Errors

Every error extends `SupersliceError` and carries `status`, `code`, `title`, `errors`, `retry_after` and the raw `body`.

| Class | When |
|---|---|
| `AuthenticationError` | 401 |
| `PermissionError` | 403 |
| `NotFoundError` | 404 |
| `ConflictError` | 409 |
| `RateLimitError` | 429 |
| `InvalidRequestError` | 400, 413 |
| `PlanLimitError` | 402 |
| `RetiredError` | 410: the slicer version is retired |
| `ServerError` | 5xx |
| `APIConnectionError` | no response |
| `APITimeoutError` | request timeout, or `slices.wait` ran out of time |

```python
from superslice import InvalidRequestError, NotFoundError

try:
    client.slices.get("job_missing")
except NotFoundError as e:
    print(e.status, e.code)
except InvalidRequestError as e:
    print(e.errors)  # [{"path": ..., "message": ...}]
```

`PermissionError` shadows the builtin of the same name inside any module that imports it from `superslice`. Use `superslice.PermissionError` if that matters.

A slice that fails is not an exception. `slices.wait` returns it with `status == "failed"` and `error` set.

## Retries

On 429 the library waits `Retry-After` seconds (1 s if the header is missing). On 5xx and network errors it backs off 0.5 s, 1 s, 2 s. The default is 2 retries.

`POST /v1/slices` is retried only when you pass an `idempotency_key`, because a blind retry could slice twice. `POST /v1/presets` is never retried. GET, PUT, PATCH and DELETE retry freely.

## Callbacks

The library calls them webhooks, so the code is in `Webhooks`.

Verify the `Superslice-Signature` header against the raw request body, before parsing JSON:

```python
from superslice import Webhooks, SignatureVerificationError

try:
    event = Webhooks.verify(secret, request.headers["Superslice-Signature"], raw_body)
except SignatureVerificationError:
    return 400
if event["event"] == "slice.completed":
    print(event["data"]["result"]["print_time_s"])
```

`client.webhooks.verify(...)` is the same function. It accepts a signature if any `v1` value matches and rejects timestamps more than 300 seconds old (`tolerance_seconds=` changes that). Events can arrive more than once; store `event_id`.

## Configuration

```python
Superslice(
    api_key="sk_...",                     # default: SUPERSLICE_API_KEY
    base_url="https://api.superslice.co",  # default
    timeout=60.0,                          # seconds
    max_retries=2,
)
```

Pass `http_client=httpx.Client(...)` to bring your own transport or proxy settings. Use the client as a context manager (`with` / `async with`) or call `close()` / `await aclose()`.

Other resources: `client.models`, `client.presets`, `client.pricing`, `client.slicers`.

## Links

- Docs: https://docs.superslice.co
- API reference: https://docs.superslice.co/api/post-slices
- Status: https://status.superslice.co
- Support: hello@superslice.co

MIT licence.
