from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from typing import Dict, List, NamedTuple, Tuple

from .model import Claim, Item, Limit

ZERO = Fraction(0)
SMALL_REPAIR = Fraction(2500)
NOTICE_DAYS = 180
VACANCY_DAYS = 60
VACANCY_FACTOR = Fraction(85, 100)


class Unit(NamedTuple):
    limit: Limit
    items: List[Item]
    effective: Fraction
    guard: Fraction
    mode: str
    ratio: Fraction
    adjusted: Fraction
    deductible_taken: Fraction
    before_ratio: Fraction
    payable: Fraction


class Outcome(NamedTuple):
    item: Item
    unit: Unit
    stage: Fraction
    extra: Fraction
    extra_note: str
    payable: Fraction


def fr(d: Decimal) -> Fraction:
    return Fraction(d)


def money2(f: Fraction) -> Decimal:
    return (Decimal(f.numerator) / Decimal(f.denominator)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def guard_amount(limit: Limit, occurrence: date) -> Fraction:
    if limit.guard_pct is None or limit.start is None:
        return ZERO
    days = max(0, (occurrence - limit.start).days)
    return fr(limit.amount) * fr(limit.guard_pct) / 100 * days / 365


def agreed_in_force(limit: Limit, occurrence: date, expiry: date) -> bool:
    if limit.agreed is None or (limit.start is not None and occurrence < limit.start):
        return False
    return occurrence <= min(limit.agreed_expiry or expiry, expiry)


def unit_ratio(limit: Limit, effective: Fraction, value: Fraction, occurrence: date, expiry: date) -> Tuple[str, Fraction]:
    if agreed_in_force(limit, occurrence, expiry) and limit.agreed is not None and limit.agreed > 0:
        return "agreed", min(Fraction(1), effective / fr(limit.agreed))
    if limit.pct == 0:
        return "none", Fraction(1)
    required = value * fr(limit.pct) / 100
    return "coinsurance", Fraction(1) if required <= effective else effective / required


def rc_extra(item: Item, unit: Unit, occurrence: date) -> Tuple[Fraction, str]:
    if item.valuation != "rc":
        return ZERO, ""
    if unit.ratio != 1:
        return ZERO, "coinsurance not met, no replacement cost payment"
    if item.notice is not None and item.notice < occurrence:
        return ZERO, "replacement cost notice date cannot be before the loss"
    if item.repaired is not None and item.repaired < occurrence:
        return ZERO, "repaired date cannot be before the loss"
    small = fr(item.rc_cost) <= SMALL_REPAIR
    if not small and (item.notice is None or item.notice > occurrence + timedelta(days=NOTICE_DAYS)):
        return ZERO, "no replacement cost notice within 180 days of the loss"
    if item.repaired is not None:
        total = min(unit.effective, fr(item.rc_cost), fr(item.spent))
    elif small:
        total = min(unit.effective, fr(item.rc_cost))
    else:
        return ZERO, "holdback kept until the property is repaired or replaced"
    return max(ZERO, total - fr(item.acv)), ""


def settle(claim: Claim) -> List[Outcome]:
    by = {g.id: g for g in claim.limits}
    seen: Dict[str, bool] = {}
    out: List[Outcome] = []
    left = fr(claim.deductible)
    for first in claim.items:
        lim = by[first.limit_id]
        if seen.get(lim.id):
            continue
        seen[lim.id] = True
        members = [i for i in claim.items if i.limit_id == lim.id]
        guard = guard_amount(lim, claim.occurrence)
        eff = fr(lim.amount) + guard
        mode, ratio = unit_ratio(lim, eff, sum((fr(i.value) for i in members), ZERO), claim.occurrence, claim.expiry)
        basis_of = {i.id: fr(i.acv) if i.valuation == "rc" else fr(i.loss) for i in members}
        basis = sum(basis_of.values(), ZERO)
        adjusted = ratio * basis
        take = min(left, adjusted)
        before = min(ratio * max(ZERO, basis - fr(claim.deductible)), eff)
        unit = Unit(lim, members, eff, guard, mode, ratio, adjusted, take, before, min(adjusted - take, eff))
        left -= take
        for i in members:
            stage = unit.payable * basis_of[i.id] / basis if basis else ZERO
            extra, note = rc_extra(i, unit, claim.occurrence)
            extra_take = min(left, extra)
            extra -= extra_take
            left -= extra_take
            item_unit = unit._replace(deductible_taken=unit.deductible_taken + extra_take) if extra_take else unit
            cut = VACANCY_FACTOR if i.kind == "building" and i.vacant_days > VACANCY_DAYS else Fraction(1)
            stage_paid = stage * cut
            extra_paid = extra * cut
            out.append(Outcome(i, item_unit, stage_paid, extra_paid, note, stage_paid + extra_paid))
    order = {i.id: n for n, i in enumerate(claim.items)}
    out.sort(key=lambda o: order[o.item.id])
    return out
