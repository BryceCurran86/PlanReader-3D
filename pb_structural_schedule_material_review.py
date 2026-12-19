"""Review adapter for explicit structural member schedules.

Accepts already transcribed, individually identified schedule members. Does not
authenticate PDF evidence, infer engineering details or issue commercial rows.
"""
from dataclasses import dataclass
from pb_material_stock_cut_review import MemberCut, plan_stock_cuts

_ROLES = {"lintel", "reinforcement", "truss_member", "stud", "plate", "nogging"}


@dataclass(frozen=True)
class ScheduledMember:
    member: MemberCut
    role: str
    host_id: str
    schedule_id: str
    host_evidence_id: str

    def __post_init__(self):
        if type(self.member) is not MemberCut or self.role not in _ROLES:
            raise ValueError("unsupported scheduled member")
        for value in (self.host_id, self.schedule_id, self.host_evidence_id):
            if type(value) is not str or not value or value.strip() != value:
                raise ValueError("missing schedule or host identity")


@dataclass(frozen=True)
class ScheduleReview:
    members: tuple[ScheduledMember, ...]
    missing_hosts: tuple[str, ...]
    procurement: object
    commercial_projection_allowed: bool = False

    @property
    def complete(self):
        return not self.missing_hosts and self.procurement.complete


def review_structural_schedule(members, required_hosts, stock_options, *, kerf_mm):
    """Reconcile explicit host census against transcribed schedule and stock.
    
    required_hosts contains (role, host_id) pairs from the upstream census.
    A matched host is not proof that its member schedule is complete.
    """
    members = tuple(members)
    required_hosts = tuple(required_hosts)
    required = set()
    for pair in required_hosts:
        if (type(pair) is not tuple or len(pair) != 2 or pair[0] not in _ROLES
                or type(pair[1]) is not str or not pair[1] or pair[1].strip() != pair[1]):
            raise ValueError("invalid required host")
        if pair in required:
            raise ValueError("duplicate required host")
        required.add(pair)
    if any(type(m) is not ScheduledMember for m in members):
        raise TypeError("typed schedule required")
    actual = {(m.role, m.host_id) for m in members}
    if actual - required:
        raise ValueError("schedule contains out-of-scope hosts")
    procurement = plan_stock_cuts((m.member for m in members), stock_options, kerf_mm=kerf_mm)
    return ScheduleReview(tuple(sorted(members, key=lambda m: m.member.member_id)),
                          tuple(role + ":" + host for role, host in sorted(required - actual)),
                          procurement)
