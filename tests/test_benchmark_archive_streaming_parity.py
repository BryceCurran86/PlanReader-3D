from pathlib import Path
import zipfile

import pytest

from tools.run_frozen120_owner_benchmark import _archive_entry_matches


@pytest.mark.parametrize("difference", ["none", "first", "last", "shorter", "longer", "empty"])
def test_archive_comparison_preserves_exact_bytes(tmp_path, monkeypatch, difference):
    payload = b"0123456789" * 250000
    local = tmp_path / "local"
    modified = {
        "none": payload,
        "first": b"x" + payload[1:],
        "last": payload[:-1] + b"x",
        "shorter": payload[:-1],
        "longer": payload + b"x",
        "empty": b"",
    }[difference]
    local.write_bytes(modified)
    archive = tmp_path / "source.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr("source/data", payload)
    def forbidden(*args, **kwargs):
        raise AssertionError("whole file read")
    monkeypatch.setattr(Path, "read_bytes", forbidden)
    monkeypatch.setattr(zipfile.ZipFile, "read", forbidden)
    with zipfile.ZipFile(archive) as bundle:
        assert _archive_entry_matches(local, bundle, bundle.getinfo("source/data")) == (modified == payload)


def test_empty_archive_entry_matches_empty_file(tmp_path):
    local = tmp_path / "empty"
    local.write_bytes(b"")
    archive = tmp_path / "source.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("source/empty", b"")
    with zipfile.ZipFile(archive) as bundle:
        assert _archive_entry_matches(local, bundle, bundle.getinfo("source/empty"))
