import os
import sys
from hashlib import sha256

import pytest
import fitz

from pb_owner_native_page_checkpoint import native_page_checkpoint_scope, cached_geometry_stage, cached_native_page
from pb_windows_private_checkpoint import _validate_sddl


def test_acl_parser_rejects_public_null_and_wrong_owner():
    owner = "S-1-5-21-1-2-3-1001"
    _validate_sddl(f"O:{owner}D:P(A;OICI;FA;;;OW)(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)", owner)
    for acl in ("", "NO_ACCESS_CONTROL", "(A;;FA;;;WD)", "(A;;FA;;;AU)", "(XA;;FA;;;OW)"):
        with pytest.raises(ValueError):
            _validate_sddl(f"O:{owner}D:{acl}", owner)
    with pytest.raises(ValueError):
        _validate_sddl("O:SYD:(A;;FA;;;SY)", owner)


@pytest.mark.skipif(os.name != "nt" or sys.version_info < (3, 13), reason="Windows private mkdir")
def test_windows_cold_warm_interruption_and_corruption(tmp_path):
    cache = tmp_path / "cache"
    calls = []
    def compute():
        calls.append(1)
        return {"segments": [(1, 2)]}
    with native_page_checkpoint_scope(cache, "1" * 40):
        assert cached_geometry_stage("footprint", [1], compute) == compute()
        calls.clear()
        assert cached_geometry_stage("footprint", [1], compute) == {"segments": [(1, 2)]}
        assert calls == []
        def interrupt():
            raise KeyboardInterrupt
        with pytest.raises(KeyboardInterrupt):
            cached_geometry_stage("footprint", [2], interrupt)
    with native_page_checkpoint_scope(cache, "1" * 40):
        assert cached_geometry_stage("footprint", [1], compute) == {"segments": [(1, 2)]}
        assert calls == []
        assert cached_geometry_stage("footprint", [2], compute) == {"segments": [(1, 2)]}
        assert calls == [1]
        for entry in cache.glob("*.stage"):
            entry.write_bytes(b"corrupt")
        calls.clear()
        cached_geometry_stage("footprint", [1], compute)
        cached_geometry_stage("footprint", [1], compute)
        assert calls == [1]


@pytest.mark.skipif(os.name != "nt" or sys.version_info < (3, 13), reason="Windows private mkdir")
def test_windows_native_page_exact_reuse(tmp_path):
    with fitz.open() as doc:
        page = doc.new_page()
        page.insert_text((20, 30), "Room")
        digest = sha256(doc.tobytes()).hexdigest()
        calls = []
        def extract(page):
            calls.append(page.number)
            return {"words": [("Room", 20, 30)]}
        with native_page_checkpoint_scope(tmp_path / "cache", "1" * 40):
            cold = cached_native_page(page, source_sha256=digest, page_number=1, extract=extract)
            warm = cached_native_page(page, source_sha256=digest, page_number=1, extract=extract)
        assert cold == warm
        assert calls == [0]


@pytest.mark.skipif(os.name != "nt", reason="Windows ACL")
def test_windows_existing_inherited_public_directory_rejected(tmp_path):
    import subprocess
    cache = tmp_path / "cache"
    cache.mkdir()
    subprocess.run(["icacls", str(cache), "/grant", "*S-1-1-0:(OI)(CI)RX"], check=True, capture_output=True)
    with pytest.raises(ValueError, match="untrusted principal"):
        with native_page_checkpoint_scope(cache, "1" * 40):
            pytest.fail("public cache accepted")
    assert not (cache / ".local-key").exists()
