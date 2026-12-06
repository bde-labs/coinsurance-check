from decimal import Decimal
from fractions import Fraction
from typing import List, NamedTuple

from .lender import lender_findings
from .model import Claim
from .settle import Outcome, fr, money2, settle

TOL = Fraction(5, 1000)
ROUNDED = Fraction(1, 1000)


class Finding(NamedTuple):
    scope: str
    check: str
    severity: str
    message: str

    def line(self, name: str) -> str:
        return "%s %s %s %s: %s" % (name, self.scope, self.check, self.severity, self.message)


def ratio_text(r: Fraction) -> str:
    return "%d/%d" % (r.numerator, r.denominator) if r.denominator != 1 else str(r.numerator)


def near(a: Fraction, b: Fraction) -> bool:
    return abs(a - b) <= TOL


def item_findings(claim: Claim, o: Outcome) -> List[Finding]:
    i, u = o.item, o.unit
    out = [Finding(i.id, "coinsurance", "info", "ratio %s (%s), payable %s" % (ratio_text(u.ratio), u.mode, money2(o.payable)))]
    if u.guard > 0:
        out.append(Finding(u.limit.id, "agreed-value-inflation", "info", "inflation guard adds %s to limit %s" % (money2(u.guard), u.limit.amount)))
    if u.limit.agreed is not None:
        state = "in force, proportion %s" % ratio_text(u.ratio) if u.mode == "agreed" else "not in force, coinsurance applies"
        out.append(Finding(u.limit.id, "agreed-value-inflation", "info", "agreed value %s" % state))
    if o.extra_note:
        out.append(Finding(i.id, "replacement-cost", "info", o.extra_note))
    st = claim.stated["items"].get(i.id, {})
    check = "agreed-value-inflation" if u.mode == "agreed" else "coinsurance"
    ratio = st.get("penalty_ratio")
    if ratio is not None and fr(ratio) != u.ratio:
        if abs(fr(ratio) - u.ratio) < ROUNDED:
            out.append(Finding(i.id, check, "warn", "penalty_ratio rounded: stated %s, exact %s" % (ratio, ratio_text(u.ratio))))
        else:
            out.append(Finding(i.id, check, "error", "penalty_ratio: expected %s, stated %s" % (ratio_text(u.ratio), ratio)))
    pay = st.get("payable")
    if pay is not None and not near(fr(pay), o.payable):
        p = fr(pay)
        full = fr(claim.deductible)
        first = u.deductible_taken > 0 and o.item is u.items[0]
        if first and u.deductible_taken == full and u.before_ratio != u.payable and near(p, u.before_ratio):
            out.append(Finding(i.id, "deductible-order", "error", "deductible taken before the ratio: expected %s, stated %s" % (money2(o.payable), pay)))
        elif u.deductible_taken < full and near(p, min(u.adjusted - full, u.effective) if u.adjusted > full else Fraction(0)):
            out.append(Finding(i.id, "deductible-order", "error", "deductible applied more than once per occurrence: expected %s, stated %s" % (money2(o.payable), pay)))
        else:
            out.append(Finding(i.id, check if u.mode == "agreed" else "coinsurance", "error", "payable: expected %s, stated %s" % (money2(o.payable), pay)))
    return out


def evaluate(claim: Claim) -> List[Finding]:
    outcomes = settle(claim)
    out: List[Finding] = []
    for o in outcomes:
        out.extend(item_findings(claim, o))
    total = sum((o.payable for o in outcomes), Fraction(0))
    held = sum((o.extra for o in outcomes), Fraction(0))
    out.append(Finding("claim", "coinsurance", "info", "total payable %s, replacement cost released %s" % (money2(total), money2(held))))
    stated = claim.stated.get("total_payable")
    if stated is not None and not near(fr(stated), total):
        out.append(Finding("claim", "coinsurance", "error", "total_payable: expected %s, stated %s" % (money2(total), stated)))
    rel = claim.stated.get("rc_holdback_released")
    if rel is not None and fr(rel) > held + TOL:
        out.append(Finding("claim", "replacement-cost", "error", "rc_holdback_released: at most %s is payable (repairs, notice, amount spent), stated %s" % (money2(held), rel)))
    elif rel is not None and fr(rel) < held - TOL:
        out.append(Finding("claim", "replacement-cost", "warn", "rc_holdback_released: %s is payable, stated %s" % (money2(held), rel)))
    for scope, sev, msg in lender_findings(claim):
        out.append(Finding(scope, "replacement-cost", sev, msg))
    return out
