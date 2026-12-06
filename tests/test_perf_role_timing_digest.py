from hashlib import sha256

from tools import run_frozen120_owner_benchmark as runner


def test_role_timings_exclude_invalid_values_and_distinguish_resume():
    rows = [{"elapsed_seconds": 1.25}, {"elapsed_seconds": 0.01, "resumed": True},
            {"elapsed_seconds": True}, {"elapsed_seconds": float("nan")},
            {"elapsed_seconds": -1}, {"elapsed_seconds": float("inf")}]
    assert runner._project_role_diagnostics({"roles": rows})["role_timings"] == [
        {"role_index": 1, "elapsed_seconds": 1.25, "resumed": False},
        {"role_index": 2, "elapsed_seconds": 0.01, "resumed": True},
    ]


def test_checkpoint_digest_streams_without_read_bytes(tmp_path, monkeypatch):
    path = tmp_path / "receipt"
    payload = b"abc" * 1000000
    path.write_bytes(payload)
    def fail(*args):
        raise AssertionError("whole-file allocation")
    monkeypatch.setattr(type(path), "read_bytes", fail)
    assert runner._receipt_digest(path) == sha256(payload).hexdigest()
