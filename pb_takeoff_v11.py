"""PlanReader v1.1 behaviour overlay.

Patches the v1.0 app at startup. The overlay itself is plain source in pb_takeoff_v11_base.py.
"""
import pb_takeoff_v11_base as _base
from pb_takeoff_v11_base import *  # noqa: F401,F403

_base_apply = _base.apply


def apply(app) -> None:
    """Idempotently install v1.1 behaviour on the base PlanReader module."""
    if getattr(app, "_pb_takeoff_v11_applied", False):
        return
    app._pb_takeoff_v11_applied = True
    if callable(_base_apply):
        _base_apply(app)
        # The embedded v1.1 importer predates nullable source geometry. Keep
        # its commercial/register behavior, but route model rows through the
        # same producer as the base app, not the old dimensional defaults.
        from pb_model_geometry_db import import_ai_model_geometry
        legacy_import = app.import_ai_result

        def import_with_source_geometry(workspace_id, data):
            commercial = dict(data, model_masses=[], model_openings=[])
            counts = legacy_import(workspace_id, commercial)
            counts.update(import_ai_model_geometry(
                workspace_id, data, app.lexecute, app.now_stamp,
            ))
            return counts

        app.import_ai_result = import_with_source_geometry
