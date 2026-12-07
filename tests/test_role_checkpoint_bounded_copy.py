import hashlib
from pathlib import Path
import pytest
from tools.gpt3_owner_all_source_role_handoff import _copy_verified_checkpoint


def test_copy_matches_exact_digest_without_whole_file_read(tmp_path, monkeypatch):
    source, target = tmp_path / "source", tmp_path / "target"
    payload = b"0123456789" * 300000
    source.write_bytes(payload)
    def forbidden(self):
        raise AssertionError("whole file allocation")
    monkeypatch.setattr(Path, "read_bytes", forbidden)
    _copy_verified_checkpoint(source, target, hashlib.sha256(payload).hexdigest())
    with target.open("rb") as stream:
        assert stream.read() == payload


def test_digest_mismatch_removes_incomplete_copy(tmp_path):
    source, target = tmp_path / "source", tmp_path / "target"
    source.write_bytes(b"changed")
    with pytest.raises(ValueError, match="changed during restore"):
        _copy_verified_checkpoint(source, target, "0" * 64)
    assert not target.exists()


def test_existing_destination_is_not_overwritten_or_removed(tmp_path):
    source, target = tmp_path / "source", tmp_path / "target"
    source.write_bytes(b"new")
    target.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        _copy_verified_checkpoint(source, target, hashlib.sha256(b"new").hexdigest())
    assert target.read_bytes() == b"existing"
