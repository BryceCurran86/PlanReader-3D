from importlib import import_module

import pytest


@pytest.mark.parametrize("module_name", [
    "tools.prepare_gpt3_pending_identity_activation",
    "tools.prepare_gpt3_pending_floor_surface_identity_activation",
])
@pytest.mark.parametrize("reader,payload", [
    ("_object", '{"identity":"original","identity":"replacement"}'),
    ("_object", '{"nested":{"sha":"original","sha":"replacement"}}'),
    ("_rows", '[{"identity":"original","identity":"replacement"}]'),
    ("_rows", '[{"nested":{"sha":"original","sha":"replacement"}}]'),
    ("_object", '{"area":NaN}'),
    ("_rows", '[{"area":1e999}]'),
])
def test_invalid_activation_evidence_fails_closed(tmp_path, module_name, reader, payload):
    module = import_module(module_name)
    source = tmp_path / "evidence.json"
    source.write_text(payload, encoding="utf-8")
    with pytest.raises(ValueError):
        getattr(module, reader)(source)


@pytest.mark.parametrize("module_name", [
    "tools.prepare_gpt3_pending_identity_activation",
    "tools.prepare_gpt3_pending_floor_surface_identity_activation",
])
def test_valid_activation_evidence_retained(tmp_path, module_name):
    module = import_module(module_name)
    source = tmp_path / "evidence.json"
    source.write_text('{"identity":"original","area":1.5}', encoding="utf-8")
    assert module._object(source) == {"identity": "original", "area": 1.5}
    source.write_text('[{"identity":"original","area":1.5}]', encoding="utf-8")
    assert module._rows(source) == [{"identity": "original", "area": 1.5}]
