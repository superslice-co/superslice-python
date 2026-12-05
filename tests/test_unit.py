import hashlib
import hmac
import json
import os

import httpx
import pytest

import superslice
from superslice import (
    APIConnectionError,
    APITimeoutError,
    AsyncSuperslice,
    AuthenticationError,
    ConflictError,
    InvalidRequestError,
    NotFoundError,
    PermissionError,
    PlanLimitError,
    RateLimitError,
    RetiredError,
    ServerError,
    SignatureVerificationError,
    Superslice,
    SupersliceError,
    Webhooks,
)

HERE = os.path.dirname(__file__)
CUBE = os.path.join(HERE, "cube.stl")
PARAMS = {"slicer": "bambu-studio", "printer": "P", "process": "Q", "filament": "F"}


def problem(status, code="x", **extra):
    body = {"type": "https://docs.superslice.co/errors/" + code, "title": "t " + code, "status": status, "code": code, **extra}
    return httpx.Response(status, json=body, headers={"content-type": "application/problem+json"})


@pytest.fixture
def sleeps(monkeypatch):
    calls = []
    monkeypatch.setattr("superslice._sync.time.sleep", calls.append)

    async def fake(d):
        calls.append(d)

    monkeypatch.setattr("superslice._async.asyncio.sleep", fake)
    return calls


def make(handler, **kw):
    return Superslice("sk_test", http_client=httpx.Client(transport=httpx.MockTransport(handler)), **kw)


def amake(handler, **kw):
    return AsyncSuperslice("sk_test", http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)), **kw)


def test_missing_key(monkeypatch):
    monkeypatch.delenv("SUPERSLICE_API_KEY", raising=False)
    with pytest.raises(SupersliceError, match="SUPERSLICE_API_KEY"):
        Superslice()


def test_key_from_env_and_headers(monkeypatch):
    monkeypatch.setenv("SUPERSLICE_API_KEY", "sk_env")
    seen = {}

    def h(req):
        seen.update(req.headers)
        return httpx.Response(200, json={"data": []})

    c = Superslice(http_client=httpx.Client(transport=httpx.MockTransport(h)))
    c.engines.list()
    assert seen["authorization"] == "Bearer sk_env"
    assert seen["user-agent"] == f"superslice-python/{superslice.__version__}"


def test_engines_list_status_all():
    seen = []

    def h(req):
        seen.append(str(req.url))
        return httpx.Response(200, json={"data": []})

    c = Superslice(api_key="sk_x", http_client=httpx.Client(transport=httpx.MockTransport(h)))
    c.engines.list(status="all")
    c.engines.list()
    assert seen[0].endswith("/v1/engines?status=all")
    assert seen[1].endswith("/v1/engines")


def test_release_is_url_encoded():
    seen = []

    def h(req):
        seen.append(req.url.raw_path.decode())
        return httpx.Response(200, json={"data": []})

    c = make(h)
    c.engines.printers("bambu-studio@2.4.0+1")
    c.engines.processes("bambu-studio@2.4.0+1", "Bambu Lab A1 0.4 nozzle")
    assert seen[0] == "/v1/engines/bambu-studio%402.4.0%2B1/printers"
    assert seen[1].startswith("/v1/engines/bambu-studio%402.4.0%2B1/processes?printer=Bambu")
    assert "%20" in seen[1] or "+" in seen[1]


def test_multipart_slice_shape():
    seen = {}

    def h(req):
        seen["ct"] = req.headers["content-type"]
        seen["body"] = req.read()
        seen["idem"] = req.headers.get("idempotency-key")
        return httpx.Response(202, json={"id": "slc_1"})

    make(h).slices.create(PARAMS, file=CUBE, idempotency_key="k1")
    assert seen["ct"].startswith("multipart/form-data; boundary=")
    body = seen["body"]
    assert b'name="file"; filename="cube.stl"' in body
    assert b'name="request"' in body
    assert json.dumps(PARAMS).encode() in body
    assert open(CUBE, "rb").read() in body
    assert seen["idem"] == "k1"


def test_multipart_with_bytes_and_file_object():
    names = []

    def h(req):
        names.append(req.read())
        return httpx.Response(202, json={})

    c = make(h)
    c.slices.create(PARAMS, file=b"solid", filename="a.stl")
    with open(CUBE, "rb") as f:
        c.slices.create(PARAMS, file=f)
    assert b'filename="a.stl"' in names[0]
    assert b'filename="cube.stl"' in names[1]


def test_json_slice_and_file_plus_model_rejected():
    seen = {}

    def h(req):
        seen["json"] = json.loads(req.read())
        return httpx.Response(202, json={})

    c = make(h)
    c.slices.create({**PARAMS, "model": {"source_url": "https://x/y.stl"}})
    assert seen["json"]["model"] == {"source_url": "https://x/y.stl"}
    with pytest.raises(ValueError):
        c.slices.create({**PARAMS, "model": {"id": "m"}}, file=CUBE)


def test_preset_upload_shape():
    seen = {}

    def h(req):
        seen["body"] = req.read()
        return httpx.Response(201, json={"data": []})

    make(h).presets.create(b"{}", "bambu-studio", filename="p.json")
    assert b'name="slicer"' in seen["body"] and b"bambu-studio" in seen["body"]
    assert b'filename="p.json"' in seen["body"]


@pytest.mark.parametrize(
    "status,cls",
    [
        (400, InvalidRequestError),
        (401, AuthenticationError),
        (402, PlanLimitError),
        (403, PermissionError),
        (404, NotFoundError),
        (409, ConflictError),
        (410, RetiredError),
        (413, InvalidRequestError),
        (429, RateLimitError),
        (500, ServerError),
        (503, ServerError),
    ],
)
def test_error_mapping(status, cls, sleeps):
    c = make(lambda req: problem(status, "some_code", errors=[{"path": "a", "message": "b"}]), max_retries=0)
    with pytest.raises(cls) as ei:
        c.slices.get("x")
    e = ei.value
    assert isinstance(e, SupersliceError)
    assert (e.status, e.code, e.title) == (status, "some_code", "t some_code")
    assert e.errors == [{"path": "a", "message": "b"}]
    assert e.body["code"] == "some_code"


def test_non_json_error_body():
    c = make(lambda req: httpx.Response(502, text="bad gateway"), max_retries=0)
    with pytest.raises(ServerError) as ei:
        c.slices.get("x")
    assert ei.value.body == "bad gateway"


def test_429_honours_retry_after(sleeps):
    n = {"n": 0}

    def h(req):
        n["n"] += 1
        if n["n"] == 1:
            r = problem(429, "rate_limited")
            r.headers["retry-after"] = "7"
            return r
        if n["n"] == 2:
            return problem(429, "rate_limited")
        return httpx.Response(200, json={"id": "slc_1"})

    assert make(h).slices.get("slc_1")["id"] == "slc_1"
    assert sleeps == [7.0, 1.0]


def test_5xx_backoff_then_give_up(sleeps):
    n = {"n": 0}

    def h(req):
        n["n"] += 1
        return problem(503)

    with pytest.raises(ServerError) as ei:
        make(h, max_retries=3).slices.get("x")
    assert n["n"] == 4
    assert sleeps == [0.5, 1.0, 2.0]
    assert ei.value.status == 503


def test_network_error_retried_then_raised(sleeps):
    n = {"n": 0}

    def h(req):
        n["n"] += 1
        raise httpx.ConnectError("boom")

    with pytest.raises(APIConnectionError):
        make(h).slices.get("x")
    assert n["n"] == 3 and sleeps == [0.5, 1.0]


def test_timeout_error(sleeps):
    def h(req):
        raise httpx.ReadTimeout("slow")

    with pytest.raises(APITimeoutError):
        make(h, max_retries=0).slices.get("x")


def test_no_retry_of_slice_post_without_key(sleeps):
    n = {"n": 0}

    def h(req):
        n["n"] += 1
        return problem(500)

    c = make(h)
    with pytest.raises(ServerError):
        c.slices.create(PARAMS, file=CUBE)
    assert n["n"] == 1 and sleeps == []
    n["n"] = 0
    with pytest.raises(ServerError):
        c.slices.create(PARAMS, file=CUBE, idempotency_key="k")
    assert n["n"] == 3


def test_get_and_delete_retry_freely(sleeps):
    n = {"n": 0}

    def h(req):
        n["n"] += 1
        return problem(500) if n["n"] == 1 else httpx.Response(204)

    assert make(h).presets.delete("pst_1") is None
    assert n["n"] == 2


def page(ids, nxt):
    return {"data": [{"id": i, "status": "queued"} for i in ids], "next_cursor": nxt}


def test_pagination_iterator():
    queries = []

    def h(req):
        queries.append(dict(req.url.params))
        cur = req.url.params.get("cursor")
        return httpx.Response(200, json={None: page(["a", "b"], "c1"), "c1": page(["c"], "c2"), "c2": page(["d"], None)}[cur])

    got = [s["id"] for s in make(h).slices.list_all(limit=2)]
    assert got == ["a", "b", "c", "d"]
    assert queries == [{"limit": "2"}, {"limit": "2", "cursor": "c1"}, {"limit": "2", "cursor": "c2"}]


def test_list_returns_page():
    p = make(lambda r: httpx.Response(200, json=page(["a"], "z"))).slices.list(limit=1, cursor=None)
    assert p["next_cursor"] == "z"


def test_wait_polls_until_done(sleeps):
    states = iter(["queued", "processing", "failed"])

    def h(req):
        return httpx.Response(200, json={"id": "s", "status": next(states), "error": {"code": "model_unreadable", "message": "m"}})

    s = make(h).slices.wait("s", interval=2)
    assert s["status"] == "failed" and s["error"]["code"] == "model_unreadable"
    assert sleeps == [2, 2]


def test_wait_timeout(sleeps):
    c = make(lambda r: httpx.Response(200, json={"id": "s", "status": "queued"}))
    with pytest.raises(APITimeoutError):
        c.slices.wait("s", interval=0, timeout=-1)


def test_other_resources_routes():
    seen = []

    def h(req):
        seen.append((req.method, req.url.path, req.read()))
        return httpx.Response(204 if req.method == "DELETE" and "pricing" in req.url.path else 200, json={})

    c = make(h)
    c.models.get("mdl_1")
    c.models.delete("mdl_1")
    c.presets.update("pst_1", name="New")
    c.pricing.get()
    c.pricing.set({"enabled": True, "currency": "USD", "minimum": "1", "lines": []})
    c.pricing.delete()
    c.slicers.list()
    c.slicers.update("bambu-studio", mode="pick", versions=[{"app_version": "02.09.01.70", "presets": "latest"}])
    assert [(m, p) for m, p, _ in seen] == [
        ("GET", "/v1/models/mdl_1"),
        ("DELETE", "/v1/models/mdl_1"),
        ("PATCH", "/v1/presets/pst_1"),
        ("GET", "/v1/pricing"),
        ("PUT", "/v1/pricing"),
        ("DELETE", "/v1/pricing"),
        ("GET", "/v1/slicers"),
        ("PUT", "/v1/slicers/bambu-studio"),
    ]
    assert json.loads(seen[2][2]) == {"name": "New"}
    assert json.loads(seen[7][2]) == {"mode": "pick", "versions": [{"app_version": "02.09.01.70", "presets": "latest"}]}


def test_unknown_response_fields_kept():
    c = make(lambda r: httpx.Response(200, json={"id": "s", "status": "queued", "brand_new": 1}))
    assert c.slices.get("s")["brand_new"] == 1  # type: ignore[typeddict-item]


# webhooks

SECRET = "whsec_test"
BODY = b'{"event_id":"e1","event":"slice.completed","data":{"id":"s","result":{"print_time_s":5}}}'


def sign(body=BODY, t=1_000_000, secret=SECRET):
    mac = hmac.new(secret.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={t},v1={mac}", t


def test_webhook_valid():
    hdr, t = sign()
    ev = Webhooks.verify(SECRET, hdr, BODY, now=t + 10)
    assert ev["event"] == "slice.completed"
    assert Webhooks.verify(SECRET, hdr, BODY.decode(), now=t)["event_id"] == "e1"
    assert make(lambda r: httpx.Response(200)).webhooks.verify(SECRET, hdr, BODY, now=t)["event_id"] == "e1"


def test_webhook_rejections():
    hdr, t = sign()
    with pytest.raises(SignatureVerificationError):
        Webhooks.verify(SECRET, hdr, BODY + b" ", now=t)
    with pytest.raises(SignatureVerificationError):
        Webhooks.verify("whsec_other", hdr, BODY, now=t)
    with pytest.raises(SignatureVerificationError):
        Webhooks.verify(SECRET, hdr, BODY, now=t + 301)
    with pytest.raises(SignatureVerificationError):
        Webhooks.verify(SECRET, hdr, BODY, now=t - 301)
    for bad in (None, "", "garbage", f"t={t}", "v1=abc", "t=abc,v1=abc"):
        with pytest.raises(SignatureVerificationError):
            Webhooks.verify(SECRET, bad, BODY, now=t)
    Webhooks.verify(SECRET, hdr, BODY, now=t + 300)  # edge of tolerance
    with pytest.raises(SignatureVerificationError):
        Webhooks.verify(SECRET, hdr, BODY, tolerance_seconds=5, now=t + 6)


def test_webhook_two_v1_values():
    hdr, t = sign()
    good = hdr.split("v1=")[1]
    for h in (f"t={t},v1=deadbeef,v1={good}", f"t={t},v1={good},v1=deadbeef"):
        assert Webhooks.verify(SECRET, h, BODY, now=t)["event_id"] == "e1"
    with pytest.raises(SignatureVerificationError):
        Webhooks.verify(SECRET, f"t={t},v1=deadbeef,v1=cafe", BODY, now=t)


# async

async def test_async_flow(sleeps):
    states = iter(["queued", "succeeded"])
    seen = {}

    def h(req):
        if req.method == "POST":
            seen["body"] = req.read()
            return httpx.Response(202, json={"id": "s", "status": "queued"})
        if req.url.path == "/v1/slices":
            cur = req.url.params.get("cursor")
            return httpx.Response(200, json=page(["a"], "n") if cur is None else page(["b"], None))
        return httpx.Response(200, json={"id": "s", "status": next(states)})

    async with amake(h) as c:
        s = await c.slices.create(PARAMS, file=CUBE)
        assert b'name="request"' in seen["body"]
        assert (await c.slices.wait(s["id"]))["status"] == "succeeded"
        assert [x["id"] async for x in c.slices.list_all()] == ["a", "b"]
        assert sleeps == [2.0]


async def test_async_errors_and_retry(sleeps):
    n = {"n": 0}

    def h(req):
        n["n"] += 1
        if req.url.path.endswith("missing"):
            return problem(404, "not_found")
        return problem(500) if n["n"] == 1 else httpx.Response(200, json={"data": []})

    c = amake(h)
    with pytest.raises(NotFoundError):
        await c.slices.get("missing")
    n["n"] = 0
    assert await c.engines.list() == {"data": []}
    assert sleeps == [0.5]
    await c.aclose()
