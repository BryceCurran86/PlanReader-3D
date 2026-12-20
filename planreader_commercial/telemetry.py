"""Structured JSON logging, stage timing & PII-redacted telemetry (C05)."""
from __future__ import annotations

import json
import re
import time
import uuid
from collections import deque
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?:\+?61|0)[2-478](?:[ -]?\d){8}")
_SECRET_KEYS = {"password", "secret", "token", "api_key", "authorization", "stripe_signature", "cookie"}


def redact_pii(value: Any) -> Any:
    """Recursively redact emails, AU phone numbers, and secret fields from logs."""
    if isinstance(value, str):
        out = _EMAIL_RE.sub("[REDACTED_EMAIL]", value)
        out = _PHONE_RE.sub("[REDACTED_PHONE]", out)
        return out
    if isinstance(value, dict):
        cleaned: dict[str, Any] = {}
        for k, v in value.items():
            if any(sk in str(k).lower() for sk in _SECRET_KEYS):
                cleaned[k] = "[REDACTED_SECRET]"
            else:
                cleaned[k] = redact_pii(v)
        return cleaned
    if isinstance(value, list):
        return [redact_pii(item) for item in value]
    return value


class StructuredTelemetry:
    """Lightweight structured JSON logger with ring buffer and stage timers."""

    def __init__(self, service: str = "planreader", max_events: int = 500) -> None:
        self.service = service
        self._events: deque[dict[str, Any]] = deque(maxlen=max(10, int(max_events)))

    def emit(
        self,
        event: str,
        *,
        level: str = "INFO",
        correlation_id: str | None = None,
        company_id: str | None = None,
        duration_ms: float | None = None,
        **fields: Any,
    ) -> dict[str, Any]:
        record: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "service": self.service,
            "level": level.upper(),
            "event": event,
            "correlation_id": correlation_id or uuid.uuid4().hex[:12],
        }
        if company_id:
            record["company_id"] = company_id
        if duration_ms is not None:
            record["duration_ms"] = round(float(duration_ms), 2)
        if fields:
            record["fields"] = redact_pii(fields)
        self._events.append(record)
        return record

    @contextmanager
    def measure(
        self,
        stage: str,
        *,
        correlation_id: str | None = None,
        company_id: str | None = None,
        **fields: Any,
    ) -> Iterator[str]:
        cid = correlation_id or uuid.uuid4().hex[:12]
        t0 = time.perf_counter()
        try:
            yield cid
            elapsed = (time.perf_counter() - t0) * 1000.0
            self.emit(f"{stage}.ok", correlation_id=cid, company_id=company_id, duration_ms=elapsed, **fields)
        except Exception as exc:
            elapsed = (time.perf_counter() - t0) * 1000.0
            self.emit(
                f"{stage}.error",
                level="ERROR",
                correlation_id=cid,
                company_id=company_id,
                duration_ms=elapsed,
                error_type=type(exc).__name__,
                error=str(exc),
                **fields,
            )
            raise

    def recent_events(self, limit: int = 50, level: str | None = None) -> list[dict[str, Any]]:
        items = list(self._events)
        if level:
            want = level.upper()
            items = [e for e in items if e.get("level") == want]
        return items[-max(1, int(limit)) :]

    def to_ndjson(self, limit: int = 100) -> str:
        return "\n".join(json.dumps(e, sort_keys=True) for e in self.recent_events(limit=limit))
