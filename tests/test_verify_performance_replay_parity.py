"""Independent performance parity with actual archived signed receipt controls."""
import json
from pathlib import Path
import shutil

import pytest

from tools import verify_performance_replay_parity as parity


ARCHIVE = (Path(__file__).resolve().parents[1] / "docs" / "engineering"
           / "lot16_original_signed_eight_row_20261015" / "production")


@pytest.fixture
def receipts(tmp_path):
    paths = tuple(tmp_path / name for name in ("before-seal", "after-seal", "before-rows", "after-rows"))
    for path, name in zip(paths, ("source_sealed_run.json",) * 2 + ("verified_customer_rows.json",) * 2, strict=True):
        shutil.copyfile(ARCHIVE / name, path)
    return paths


def test_exact_independent_signed_customer_control(receipts):
    result = parity.compare_performance_replay(*receipts)
    assert result["strict_parity"] is True
    assert result["signed_customer_retention"]["baseline_customer_quantity_count"] == 8
    assert result["official_score"] is None
    assert result["original_source_reexecuted"] is False


@pytest.mark.parametrize("index", [1, 3])
def test_serialization_drift_is_not_exact_artifact_parity(receipts, index):
    path = receipts[index]
    path.write_bytes(path.read_bytes() + b"\n")
    result = parity.compare_performance_replay(*receipts)
    assert result["strict_parity"] is False
    assert result["same_quantity_and_customer_counts"] is True
    assert result["sealed_file_bytes_equal"] is (index != 1)
    assert result["customer_file_bytes_equal"] is (index != 3)


def test_modified_customer_body_fails_even_with_same_count(receipts):
    rows = json.loads(receipts[3].read_text())
    rows[0]["element"] = "changed"
    receipts[3].write_text(json.dumps(rows))
    with pytest.raises((ValueError, RuntimeError)):
        parity.compare_performance_replay(*receipts)


def test_same_file_is_not_independent_evidence(receipts):
    with pytest.raises(ValueError, match="independent evidence"):
        parity.compare_performance_replay(receipts[0], receipts[0], *receipts[2:])


def test_hardlinked_file_is_not_independent_evidence(receipts):
    receipts[1].unlink()
    try:
        receipts[1].hardlink_to(receipts[0])
    except OSError:
        pytest.skip("filesystem does not support hard links")
    with pytest.raises(ValueError, match="independent evidence"):
        parity.compare_performance_replay(*receipts)


def test_inputs_must_remain_unchanged_during_comparison(receipts, monkeypatch):
    original = parity.compare_signed_customer_retention

    def changed(*paths):
        result = original(*paths)
        paths[3].write_bytes(paths[3].read_bytes() + b"\n")
        return result

    monkeypatch.setattr(parity, "compare_signed_customer_retention", changed)
    with pytest.raises(ValueError, match="changed during"):
        parity.compare_performance_replay(*receipts)


def test_cli_create_only_and_returns_nonzero_on_byte_drift(receipts, tmp_path):
    receipts[3].write_bytes(receipts[3].read_bytes() + b"\n")
    output = tmp_path / "report.json"
    args = [arg for flag, path in zip(
        ("baseline-seal", "candidate-seal", "baseline-customer", "candidate-customer", "output"),
        (*receipts, output), strict=True,
    ) for arg in ("--" + flag, str(path))]
    assert parity.main(args) == 2
    assert json.loads(output.read_text())["strict_parity"] is False
    with pytest.raises(FileExistsError):
        parity.main(args)
