"""PlanReader Commercial Platform Package (C01–C30).

Provides multi-tenant auth & RBAC, tamper-evident audit logging, subscription
entitlements & Stripe webhook handling, branded client quotation & e-sign
portal, VR-to-quote variation orders, subcontractor RFQ management, AU
accounting exports, encrypted backup/restore, privacy export/purge, preflight
checks, and structured telemetry.
"""

from .preflight import run_preflight_checks
from .telemetry import StructuredTelemetry, redact_pii

__all__ = [
    "run_preflight_checks",
    "StructuredTelemetry",
    "redact_pii",
]
