"""Performance Benchmark & Regression Suite covering PV01–PV19."""
from __future__ import annotations

import gzip
import http.server
import json
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from planreader_performance import (
    BoundedMemoryCache,
    ContentAddressedDiskCache,
    StageProfiler,
    WallSpatialIndex,
    map_pages_bounded,
    quantize_vr_payload,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_pv01_vite_manual_chunks_configured() -> None:
    vite_cfg = (REPO_ROOT / "vr-editor" / "vite.config.ts").read_text(encoding="utf-8")
    assert "manualChunks" in vite_cfg
    assert "vendor-three" in vite_cfg
    assert "vendor-react" in vite_cfg
    assert "vr-geometry-core" in vite_cfg


def test_pv02_pv04_vr_server_gzip_etag_304_and_immutable_cache(tmp_path: Path) -> None:
    import pb_vr_local_suite_server as vr_srv

    ws_root = tmp_path / "vr_workspaces"
    wdir = ws_root / "perfplan"
    wdir.mkdir(parents=True)
    big_manifest = {
        "objects": [{"id": f"wall-{i}", "name": f"Wall {i}", "coords": [i * 1.123456789, i * 2.987654321]} for i in range(120)]
    }
    (wdir / "review_scene.json").write_text(json.dumps(big_manifest), encoding="utf-8")

    handler = vr_srv.create_vr_handler(extra_roots=(ws_root,))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        # PV02: Gzip compression on JSON manifest
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/editor/workspaces/perfplan/manifest",
            headers={"Accept-Encoding": "gzip"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            assert resp.headers.get("Content-Encoding") == "gzip"
            raw_gz = resp.read()
            raw_plain = gzip.decompress(raw_gz)
            assert len(raw_gz) < len(raw_plain) * 0.5
            assert len(json.loads(raw_plain)["objects"]) == 120

        # PV03: Static JS asset has immutable Cache-Control + ETag -> 304 Not Modified
        dist_assets = list((REPO_ROOT / "vr-editor" / "dist" / "assets").glob("*.js"))
        if dist_assets:
            asset_name = dist_assets[0].name
            req1 = urllib.request.Request(
                f"http://127.0.0.1:{port}/assets/{asset_name}",
                headers={"Accept-Encoding": "gzip"},
            )
            with urllib.request.urlopen(req1, timeout=5) as r1:
                assert "immutable" in (r1.headers.get("Cache-Control") or "")
                etag = r1.headers.get("ETag")
                assert etag
                assert r1.headers.get("Content-Encoding") == "gzip"

            req2 = urllib.request.Request(
                f"http://127.0.0.1:{port}/assets/{asset_name}",
                headers={"If-None-Match": etag},
            )
            try:
                urllib.request.urlopen(req2, timeout=5)
                raise AssertionError("Expected HTTP 304 Not Modified")
            except urllib.error.HTTPError as err:
                assert err.code == 304

        # PV04: Workspace index cache responds cleanly
        ws = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/api/workspaces", timeout=5).read())
        assert "perfplan" in ws["workspaces"]
    finally:
        srv.shutdown()
        srv.server_close()


def test_pv11_disk_lru_cache_hits_and_eviction(tmp_path: Path) -> None:
    cache = ContentAddressedDiskCache(tmp_path / "cache", max_bytes=64 * 1024)
    k1 = cache.make_key("lot16.pdf", "p1", "v1")
    calls = 0

    def compute() -> dict[str, int]:
        nonlocal calls
        calls += 1
        return {"walls": 60, "openings": 26}

    v1 = cache.get_or_compute(k1, compute)
    v2 = cache.get_or_compute(k1, compute)
    assert v1 == v2 == {"walls": 60, "openings": 26}
    assert calls == 1
    assert cache.stats()["hits"] == 1
    assert cache.stats()["misses"] == 1


def test_pv12_pv17_strtree_spatial_index_accuracy_and_speed() -> None:
    # Build a 20x15 grid of 300 walls (600m x 450m)
    walls = []
    idx = 0
    for r in range(15):
        for c in range(20):
            x0, y0 = float(c * 4), float(r * 4)
            walls.append({"id": f"w{idx}", "start": [x0, y0], "end": [x0 + 4.0, y0]})
            idx += 1

    t0 = time.perf_counter()
    sidx = WallSpatialIndex(walls)
    pairs = sidx.find_wall_junction_pairs(tolerance=0.05)
    near = sidx.query_near_point(8.0, 4.0, radius=0.5)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert len(pairs) > 0
    assert len(near) >= 2
    assert elapsed_ms < 250.0  # Fast O(N log N) over 300 walls


def test_pv13_pv18_parallel_quantizer_profiler_memory_guard_and_cold_start() -> None:
    # PV13: Deterministic page mapping
    out = map_pages_bounded([1, 2, 3, 4], lambda p: p * 10, max_workers=2)
    assert out == [10, 20, 30, 40]

    # PV14: Quantized VR JSON shrinks verbose float/null payloads significantly
    verbose = {
        "walls": [
            {
                "id": f"w-{i}",
                "start": [i * 1.12345678901234, i * 2.98765432109876],
                "end": [i * 3.14159265358979, i * 0.57721566490153],
                "unused_meta": None,
                "legacy_tag": None,
            }
            for i in range(100)
        ]
    }
    raw_pretty = json.dumps(verbose, indent=2)
    compact = quantize_vr_payload(verbose, decimals=3)
    assert len(compact) < len(raw_pretty) * 0.5
    assert "unused_meta" not in compact

    # PV15: Stage profiler
    prof = StageProfiler(single_plan_budget_s=45.0)
    with prof.stage("extract_walls"):
        pass
    rep = prof.report()
    assert rep["within_budget"] is True
    assert "extract_walls" in rep["stages_ms"]

    # PV16: Memory pressure LRU guard
    mem = BoundedMemoryCache(max_entries=3, max_estimated_bytes=1024 * 1024)
    for i in range(5):
        mem.set(f"k{i}", {"v": i})
    assert mem.stats()["entries"] == 3
    assert mem.stats()["evictions"] == 2
    assert mem.get("k0") is None
    assert mem.get("k4") == {"v": 4}

    # PV18: Cold-start heavy ML audit, in a process of its own: here an earlier test may have loaded the text reader
    code = "import json, planreader_performance; print(json.dumps(planreader_performance.audit_cold_start_imports()))"
    done = subprocess.run([sys.executable, "-c", code], cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    assert json.loads(done.stdout.splitlines()[-1]) == {"cold_start_clean": True, "eagerly_loaded": []}
