"""Customer-facing structural procurement review, not a source or quote authority."""
import json
from pb_material_stock_cut_review import MemberCut, StockOption
from pb_structural_schedule_material_review import ScheduledMember, review_structural_schedule


def review_payload(payload):
    if type(payload) is not dict or set(payload) != {"members", "required_hosts", "stock_options", "kerf_mm"}:
        raise ValueError("Expected explicit member schedule, host census, stock options and kerf")
    for key in ("members", "required_hosts", "stock_options"):
        if type(payload[key]) is not list:
            raise ValueError("Expected list: " + key)
    if len(payload["members"]) > 2000 or len(payload["stock_options"]) > 100 or len(payload["required_hosts"]) > 2000:
        raise ValueError("Review input exceeds interactive limits")
    members = []
    for item in payload["members"]:
        if type(item) is not dict or set(item) != {"member", "role", "host_id", "schedule_id", "host_evidence_id"}:
            raise ValueError("Invalid scheduled member")
        members.append(ScheduledMember(MemberCut(**item["member"]), item["role"],
                                       item["host_id"], item["schedule_id"], item["host_evidence_id"]))
    hosts = []
    for host in payload["required_hosts"]:
        if type(host) is not list or len(host) != 2:
            raise ValueError("Expected [role, host_id]")
        hosts.append(tuple(host))
    return review_structural_schedule(members, hosts,
                                      [StockOption(**o) for o in payload["stock_options"]],
                                      kerf_mm=payload["kerf_mm"])


def render_structural_procurement_review(app, workspace):
    """Normal workspace panel; explicit input only, never publishes takeoff rows."""
    with app.st.expander("Structural material and stock review", expanded=False):
        app.st.caption("Review only: upload a transcribed structural member schedule, host census and supplier stock options. Source authentication and engineering approval are not performed here.")
        upload = app.st.file_uploader("Structural schedule JSON", type=["json"],
                                      key=f"structural_procurement_{int(workspace['id'])}")
        if upload is None:
            app.st.info("No structural schedule supplied. No structural procurement quantity or cost issued.")
            return
        try:
            if upload.size > 1_000_000:
                raise ValueError("Review file exceeds 1 MB")
            review = review_payload(json.loads(upload.getvalue()))
        except (ValueError, TypeError, KeyError, OverflowError) as exc:
            app.st.error("Invalid structural review input: " + str(exc))
            return
        app.st.warning("Unverified procurement review — not a customer quote or fabrication schedule.")
        app.st.write("Missing hosts: " + (", ".join(review.missing_hosts) or "None in supplied census"))
        app.st.write("Unallocated members: " + (", ".join(c.member_id for c in review.procurement.unresolved) or "None in supplied schedule"))
        app.st.write(f"Allocated stock subtotal: {review.procurement.currency or 'unspecified currency'} {review.procurement.allocated_cost_cents / 100:.2f}")
        rows = [{"Material": a.stock.material_key, "Stock mm": a.stock.length_mm,
                 "Cuts": ", ".join(f"{c.member_id}: {c.length_mm}" for c in a.cuts),
                 "Kerf mm": a.kerf_mm * len(a.cuts), "Offcut mm": a.offcut_mm,
                 "Price cents": a.stock.price_cents} for a in review.procurement.allocations]
        if rows:
            app.st.dataframe(app.pd.DataFrame(rows), use_container_width=True, hide_index=True)
