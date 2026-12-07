"""Pinned model verification is independent of project and OCR pixel identity."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import pb_ocr_model_fingerprint as fingerprint


def _sha(payload):
    return hashlib.sha256(payload).hexdigest()


def _fixture(tmp_path, monkeypatch):
    package = tmp_path / "rapidocr"
    package.mkdir()
    init = package / "__init__.py"
    init.write_text("")
    roles = {}
    for role, name in (("config", "config.yaml"), ("registry", "default_models.yaml"),
                       ("det", "det.onnx"), ("cls", "cls.onnx"), ("rec", "rec.onnx")):
        path = package / name
        path.write_bytes(role.encode())
        roles[role] = {"path": str(path), "sha256": _sha(role.encode())}
    chars = ["A", "B"]
    manifest = tmp_path / "model.json"
    payload = json.dumps({"rapidocr_version": "test", "assets": roles,
                          "characters_sha256": fingerprint.characters_digest(chars)}).encode()
    manifest.write_bytes(payload)
    pin = _sha(payload)
    monkeypatch.setattr(fingerprint.importlib.metadata, "version", lambda name: "test")
    monkeypatch.setattr(fingerprint, "_check_embedded_onnx", lambda path: None)
    monkeypatch.setenv(fingerprint.MANIFEST_ENV, str(manifest))
    monkeypatch.setenv(fingerprint.MANIFEST_SHA_ENV, pin)
    return SimpleNamespace(__file__=str(init)), manifest, pin, roles, chars


def test_model_preflight_rejects_changed_bytes_and_manifest(tmp_path, monkeypatch):
    package, manifest, pin, roles, _ = _fixture(tmp_path, monkeypatch)
    prepared = fingerprint.prepare_model(package, manifest, pin)
    assert set(prepared.by_role()) == {"config", "registry", "det", "cls", "rec"}
    with pytest.raises(ValueError):
        fingerprint.prepare_model(package, manifest, "0" * 64)
    Path(roles["det"]["path"]).write_bytes(b"changed")
    assert fingerprint.prepare_from_environment(package) is None
    with pytest.raises(ValueError):
        prepared.verify_unchanged()


def test_actual_session_model_and_configuration_bound(tmp_path, monkeypatch):
    package, manifest, pin, roles, chars = _fixture(tmp_path, monkeypatch)
    prepared = fingerprint.prepare_model(package, manifest, pin)

    def component(role):
        return SimpleNamespace(session=SimpleNamespace(
            _model_path=roles[role]["path"],
            get_providers=lambda: ["CPUExecutionProvider"],
            get_provider_options=lambda: {"CPUExecutionProvider": {}},
        ), postprocess_op=SimpleNamespace(character=chars))

    engine = SimpleNamespace(use_det=True, use_cls=True, use_rec=True,
                             text_det=component("det"), text_cls=component("cls"),
                             text_rec=component("rec"), cfg={"Rec": {}, "Global": {"text_score": 0.5}})
    monkeypatch.setattr(fingerprint, "_session", lambda comp: comp.session)
    monkeypatch.setattr(fingerprint, "_runtime_configuration", lambda eng: eng.cfg)
    binding = fingerprint.bind_loaded_engine(engine, prepared)
    assert binding is not None
    original = binding.fingerprint(engine)
    assert original is not None
    original_manifest = manifest.read_bytes()
    manifest.write_bytes(b"changed manifest")
    assert binding.fingerprint(engine) is None
    manifest.write_bytes(original_manifest)
    assert binding.fingerprint(engine) == original
    engine.use_det = False
    assert binding.fingerprint(engine) is None
    engine.use_det = True
    assert binding.fingerprint(engine) == original
    engine.cfg["Global"]["text_score"] = 0.6
    assert binding.fingerprint(engine) != original
    chars.reverse()
    assert binding.fingerprint(engine) is None
    chars.reverse()
    assert binding.fingerprint(engine) is not None
    engine.text_det.session._model_path = roles["rec"]["path"]
    assert binding.fingerprint(engine) is None
    assert fingerprint.bind_loaded_engine(engine, prepared) is None
    assert binding.fingerprint(object()) is None
    Path(roles["rec"]["path"]).write_bytes(b"changed")
    assert binding.fingerprint(engine) is None


def test_actual_character_order_is_part_of_verified_identity(tmp_path, monkeypatch):
    package, manifest, pin, roles, chars = _fixture(tmp_path, monkeypatch)
    assert fingerprint.characters_digest(chars) != fingerprint.characters_digest(list(reversed(chars)))
    assert fingerprint.prepare_model(package, manifest, pin).characters_sha256 == fingerprint.characters_digest(chars)
