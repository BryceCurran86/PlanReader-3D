"""Production workspace structural review hook.

Uses the current selected drawing text, not a cached previous revision.
Unresolved callouts remain candidates, never fabricated quantities.
"""
from pb_structural_callout_discovery import workspace_structural_callouts
from pb_structural_procurement_panel import render_structural_procurement_review


def render_workspace_structural_review(app, workspace):
    with app.st.expander("Detected structural schedule callouts", expanded=False):
        try:
            rows = workspace_structural_callouts(app, int(workspace["id"]))
        except Exception:
            app.st.warning("Structural schedule discovery unavailable; no quantities issued.")
        else:
            app.st.caption("Selected source sheets only. Candidate text does not establish physical counts or fabrication lengths.")
            if rows:
                app.st.dataframe(app.pd.DataFrame(rows), use_container_width=True, hide_index=True)
            else:
                app.st.info("No structural schedule callouts detected in selected sheets.")
    render_structural_procurement_review(app, workspace)


def apply(app):
    if getattr(app, "_structural_workspace_review_installed", False):
        return
    original = app.hero

    def hero(workspace=None, *args, **kwargs):
        result = original(workspace, *args, **kwargs)
        if isinstance(workspace, dict) and workspace.get("id") is not None:
            try:
                render_workspace_structural_review(app, workspace)
            except Exception:
                app.st.warning("Structural procurement review unavailable; no commercial quantity issued.")
        return result

    app.hero = hero
    app._structural_workspace_review_installed = True
