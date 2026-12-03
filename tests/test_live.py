"""Live smoke test. Runs only when SUPERSLICE_API_KEY and SUPERSLICE_BASE_URL are set."""
import os

import pytest

from superslice import NotFoundError, Superslice

pytestmark = pytest.mark.skipif(
    not (os.environ.get("SUPERSLICE_API_KEY") and os.environ.get("SUPERSLICE_BASE_URL")),
    reason="SUPERSLICE_API_KEY and SUPERSLICE_BASE_URL not set",
)

CUBE = os.path.join(os.path.dirname(__file__), "cube.stl")


def test_smoke():
    with Superslice(base_url=os.environ["SUPERSLICE_BASE_URL"]) as c:
        engines = c.engines.list()["data"]
        active = [e["id"] for e in engines if e["slicer"] == "bambu-studio" and e["status"] == "active"]
        assert active
        # The org may allow only some releases; prefer the one a request without engine_release runs on.
        slicer = next(s for s in c.slicers.list()["data"] if s["slicer"] == "bambu-studio")
        release = slicer["default_engine_release"] or active[0]
        printers = c.engines.printers(release)["data"]
        assert printers
        c.slices.list(limit=1)
        with pytest.raises(NotFoundError):
            c.slices.get("slc_does_not_exist")

        printer = next(p for p in printers if not p["unsupported"])
        params = {
            "slicer": "bambu-studio",
            "engine_release": release,
            "printer": printer["name"],
            "process": printer["default_process"] or c.engines.processes(release, printer["name"])["data"][0]["name"],
            "filament": printer["default_filament"] or c.engines.filaments(release, printer["name"])["data"][0]["name"],
        }
        if printer["plate_types"]:
            params["plate_type"] = printer["plate_types"][0]
        created = c.slices.create(params, file=CUBE)
        assert created["id"]
        got = c.slices.get(created["id"])
        assert got["id"] == created["id"]
        assert got["status"] in ("queued", "processing", "awaiting_model", "succeeded")
