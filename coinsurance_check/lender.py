from datetime import date
from decimal import Decimal
from fractions import Fraction
from typing import List, Tuple

from .model import Claim
from .settle import agreed_in_force

SF_CUTOFF = date(2026, 3, 18)


def lender_findings(claim: Claim) -> List[Tuple[str, str, str]]:
    """(scope, severity, message) for the lender profile; rules are paraphrased, no form text."""
    lp = claim.lender
    if lp.kind == "none":
        return []
    by = {g.id: g for g in claim.limits}
    buildings = [i for i in claim.items if i.kind == "building"]
    limit_ids = sorted(set(i.limit_id for i in buildings))
    total = sum((by[x].amount for x in limit_ids), Decimal(0))
    out: List[Tuple[str, str, str]] = []
    if lp.kind == "fannie_mf":
        for x in limit_ids:
            g = by[x]
            if g.pct > 0 and (not agreed_in_force(g, claim.occurrence, claim.expiry) or g.agreed is None or g.agreed <= 0 or g.agreed < lp.insurable):
                out.append((x, "error", "fannie_mf: a coinsurance clause needs an agreed amount of at least 100 percent of insurable value %s" % lp.insurable))
        need = Fraction(1) if lp.buildings == 1 else Fraction(9, 10)
        if Fraction(total) < need * Fraction(lp.insurable):
            out.append(("claim", "error", "fannie_mf: building limits %s are below %s percent of insurable value %s" % (total, 100 * need.numerator // need.denominator, lp.insurable)))
        return out
    assert lp.application is not None
    if lp.application < SF_CUTOFF:
        if Fraction(total) < Fraction(8, 10) * Fraction(lp.insurable):
            out.append(("claim", "error", "fannie_sf: application before 2026-03-18, building limits %s are below 80 percent of insurable value %s" % (total, lp.insurable)))
    else:
        rc = all(i.valuation == "rc" for i in buildings)
        out.append(("claim", "info", "fannie_sf: the 80 percent test was retired on 2026-03-18; only the replacement cost basis is noted (%s)" % ("yes" if rc else "no")))
    return out
