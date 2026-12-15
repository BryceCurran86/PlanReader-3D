"""Review-only procurement from explicitly specified individual member cuts.

No structural design, source authentication or commercial publication is performed.
All lengths are integer millimetres, prices integer cents. One kerf per cut
(conservative even for a full-length piece); no joining or grade substitution.
"""
from dataclasses import dataclass


def _integer(value, name, minimum=1):
    if type(value) is not int or value < minimum:
        raise ValueError(name)
    return value


def _identity(value):
    if type(value) is not str or not value or value.strip() != value:
        raise ValueError("invalid identity")
    return value


@dataclass(frozen=True)
class MemberCut:
    member_id: str
    material_key: str
    length_mm: int
    evidence_id: str

    def __post_init__(self):
        for value in (self.member_id, self.material_key, self.evidence_id):
            _identity(value)
        _integer(self.length_mm, "length_mm")


@dataclass(frozen=True)
class StockOption:
    material_key: str
    length_mm: int
    price_cents: int
    rate_evidence_id: str
    currency: str

    def __post_init__(self):
        _identity(self.material_key)
        _identity(self.rate_evidence_id)
        _integer(self.length_mm, "length_mm")
        _integer(self.price_cents, "price_cents")
        if type(self.currency) is not str or len(self.currency) != 3 or not self.currency.isascii() or not self.currency.isalpha() or not self.currency.isupper():
            raise ValueError("explicit currency required")


@dataclass(frozen=True)
class StockAllocation:
    stock: StockOption
    cuts: tuple[MemberCut, ...]
    kerf_mm: int

    @property
    def offcut_mm(self):
        return self.stock.length_mm - sum(c.length_mm + self.kerf_mm for c in self.cuts)


@dataclass(frozen=True)
class ProcurementReview:
    allocations: tuple[StockAllocation, ...]
    unresolved: tuple[MemberCut, ...]
    currency: str | None
    commercial_projection_allowed: bool = False

    @property
    def allocated_cost_cents(self):
        return sum(a.stock.price_cents for a in self.allocations)

    @property
    def complete(self):
        return not self.unresolved


def plan_stock_cuts(members, options, *, kerf_mm):
    """Deterministic cost-aware best-fit decreasing heuristic, not exact optimum.

    Options represent unlimited availability at a quoted unit price. Unresolved
    cuts remain visible; allocated subtotal is never represented as a full quote.
    Material keys must encode grade, section, treatment and other compatibility.
    """
    _integer(kerf_mm, "kerf_mm", 0)
    members, options = tuple(members), tuple(options)
    if any(type(c) is not MemberCut for c in members) or any(type(o) is not StockOption for o in options):
        raise TypeError("typed inputs required")
    if len({c.member_id for c in members}) != len(members):
        raise ValueError("duplicate member identity")
    currencies = {o.currency for o in options}
    if len(currencies) > 1:
        raise ValueError("mixed currencies")
    bins = []
    unresolved = []
    pending = sorted(members, key=lambda c: (c.material_key, -c.length_mm, c.member_id))
    while pending:
        cut = pending.pop(0)
        needed = cut.length_mm + kerf_mm
        fits = [(a[2] - needed, i) for i, a in enumerate(bins)
                if a[0].material_key == cut.material_key and a[2] >= needed]
        if fits:
            _, i = min(fits)
            bins[i][1].append(cut)
            bins[i][2] -= needed
            continue
        choices = [o for o in options if o.material_key == cut.material_key and o.length_mm >= needed]
        if not choices:
            unresolved.append(cut)
            continue
        # Estimate packing of remaining compatible cuts into each candidate.
        def score(option):
            remaining = option.length_mm - needed
            used = needed
            for other in pending:
                n = other.length_mm + kerf_mm
                if other.material_key == cut.material_key and n <= remaining:
                    used += n
                    remaining -= n
            from fractions import Fraction
            return (Fraction(option.price_cents, used), option.price_cents,
                    remaining, option.length_mm, option.rate_evidence_id)
        chosen = min(choices, key=score)
        bins.append([chosen, [cut], chosen.length_mm - needed])
    return ProcurementReview(tuple(StockAllocation(o, tuple(c), kerf_mm) for o, c, _ in bins),
                             tuple(unresolved), next(iter(currencies), None))
