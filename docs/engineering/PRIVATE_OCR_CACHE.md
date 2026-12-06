# Optional authenticated local OCR cache (Windows and POSIX)

Normal OCR is unchanged unless the owner explicitly supplies all three flags:
--ocr-cache, --ocr-model-manifest, and --ocr-model-manifest-sha256.
Use the existing pinned-app/offline benchmark command with those extra flags.
Use a new dedicated cache directory outside the app, original-source, identity
map, output, and native-page-cache trees. On Windows the directory is created
with a protected current-user-only ACL; existing non-private directories are
rejected. Windows cache entries and the local HMAC key are DPAPI-encrypted for
the current user. Do not copy the cache between user profiles.

The local model manifest is JSON with exactly these keys:
- rapidocr_version: installed distribution version
- assets: config, registry, det, cls, rec, and optional dictionary; each entry
  is an object with path (absolute or relative to manifest) and sha256.
  Config and registry must be the loaded package's config.yaml and
  default_models.yaml; the three model files must match actual loaded ONNX
  sessions. No model downloads or model selection changes are authorized.
- characters_sha256: SHA-256 of the actual ordered recognition vocabulary,
  encoded as UTF-8 JSON with compact separators and ASCII escaping
  (pb_ocr_model_fingerprint.characters_digest).

Obtain expected asset hashes and vocabulary identity from independently
verified approved model artifacts, not from untrusted cached data. Pin the
whole manifest SHA-256 separately. The launcher verifies the pin; each worker
verifies model bytes, rejects external ONNX tensor data, and binds the actual
loaded sessions/configuration. The optional onnx package is needed for this
self-contained-model check (install into the approved local OCR environment,
not the memory-constrained production server). Missing package, unsupported
model/session layout, changed assets, or mismatched fingerprints disable
persistent reuse and normal recognition continues.

Cache entries are raw OCR readings only, not source authority or signed
quantities. They are limited to 1 MiB plaintext per entry, 128 MiB total stored
payload, 4096 entries and 30-day write age. Cooperative writer locking and
atomic publication protect quota and entry integrity. POSIX uses the existing
private-mode rules; native-page/geometry caches remain POSIX-only. Windows
support here is OCR-only. No automatic original-source benchmark credit.
