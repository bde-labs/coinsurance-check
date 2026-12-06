import contextlib
import copy
import io
import json
import os
import unittest
from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from typing import Any, Dict, List, Optional, Tuple

from coinsurance_check.checks import evaluate
from coinsurance_check.cli import main
from coinsurance_check.model import Claim, InputError, load_claim
from coinsurance_check.settle import guard_amount, money2, settle

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = Decimal


def path(name: str) -> str:
    return os.path.join(ROOT, "samples", name)


def sample(name: str) -> Dict[str, Any]:
    with open(path(name), "rb") as fh:
        data: Dict[str, Any] = json.loads(fh.read().decode("utf-8"))
    return data


def build(obj: Dict[str, Any]) -> Claim:
    return load_claim(json.dumps(obj).encode("utf-8"))


def item(iid: str, value: str, loss: str, lim: str, **kw: Any) -> Dict[str, Any]:
    d: Dict[str, Any] = {"id": iid, "kind": "building", "value_at_loss": value, "loss": loss, "limit_id": lim, "valuation": "acv", "rc_cost": "0.00", "acv": "0.00",
                         "amount_spent": "0.00", "repaired_date": None, "rc_notice_date": None, "vacant_days": 0}
    d.update(kw)
    return d


def limit(lid: str, amount: str, pct: str, blanket: bool = False, **kw: Any) -> Dict[str, Any]:
    d: Dict[str, Any] = {"id": lid, "amount": amount, "coinsurance_pct": pct, "blanket": blanket}
    d.update(kw)
    return d


def claim(items: List[Dict[str, Any]], limits: List[Dict[str, Any]], ded: str = "0.00", stated: Optional[Dict[str, Any]] = None,
          lender: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return {"form_edition": "CP0010-1012", "occurrence_date": "2026-05-27", "deductible": ded, "policy_expiry": "2026-12-31", "items": items, "limits": limits,
            "lender_profile": lender or {"kind": "none", "insurable_value": "1000000.00", "building_count": 1}, "stated": stated or {}}


def pays(o: Dict[str, Any]) -> List[Decimal]:
    return [money2(x.payable) for x in settle(build(o))]


def lines(o: Dict[str, Any]) -> List[str]:
    return [f.line("x") for f in evaluate(build(o))]


def has(out: List[str], text: str) -> bool:
    return any(text in x for x in out)


def run(args: List[str]) -> Tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(args)
    return code, out.getvalue(), err.getvalue()


def under() -> Dict[str, Any]:
    return claim([item("A", "250000.00", "40000.00", "L1")], [limit("L1", "100000.00", "80")], "250.00")


def two_buildings(loss2: str) -> Dict[str, Any]:
    return claim([item("B1", "100000.00", "60100.00", "L1"), item("B2", "100000.00", loss2, "L2")], [limit("L1", "80000.00", "80"), limit("L2", "80000.00", "80")], "250.00")


def agreed(value: str, expiry: str) -> Dict[str, Any]:
    return claim([item("A", value, "200000.00", "L1")], [limit("L1", "900000.00", "80", agreed_value="1000000.00", agreed_value_expiry=expiry, limit_start_date="2026-01-01")], "5000.00")


def rc(notice: str) -> Dict[str, Any]:
    it = item("A", "120000.00", "120000.00", "L1", valuation="rc", rc_cost="120000.00", acv="90000.00", amount_spent="110000.00", repaired_date="2026-07-01", rc_notice_date=notice)
    return claim([it], [limit("L1", "150000.00", "80")], "5000.00")


class CoinsuranceCheckTests(unittest.TestCase):
    def test_underinsured_250k_80pct_100k_limit(self) -> None:
        self.assertEqual(pays(under()), [D("19750.00")])
        self.assertEqual(settle(build(under()))[0].unit.ratio, Fraction(1, 2))

    def test_deductible_before_ratio_flagged(self) -> None:
        o = under()
        o["stated"] = {"items": {"A": {"payable": "19875.00"}}}
        self.assertTrue(has(lines(o), "A deductible-order error: deductible taken before the ratio: expected 19750.00, stated 19875.00"))

    def test_equal_limit_no_penalty(self) -> None:
        o = claim([item("A", "100000.00", "10000.00", "L1")], [limit("L1", "80000.00", "80")])
        self.assertEqual(settle(build(o))[0].unit.ratio, Fraction(1))
        o["limits"][0]["amount"] = "79999.99"
        self.assertTrue(settle(build(o))[0].unit.ratio < 1)

    def test_blanket_two_locations_90pct(self) -> None:
        o = claim([item("E", "400000.00", "20000.00", "L1"), item("F", "600000.00", "40000.00", "L1")], [limit("L1", "600000.00", "90", True)], "1000.00")
        self.assertEqual(pays(o), [D("13000.00"), D("26000.00")])
        self.assertTrue(has(lines(o), "claim coinsurance info: total payable 39000.00"))

    def test_exact_ratio_vs_rounded_833(self) -> None:
        o = claim([item("A", "600000.00", "72000.00", "L1")], [limit("L1", "500000.00", "100")])
        o["stated"] = {"items": {"A": {"penalty_ratio": "0.833", "payable": "59750.00"}}}
        out = lines(o)
        self.assertEqual(pays(o), [D("60000.00")])
        self.assertTrue(has(out, "A coinsurance warn: penalty_ratio rounded: stated 0.833, exact 5/6"))
        self.assertTrue(has(out, "A coinsurance error: payable: expected 60000.00, stated 59750.00"))

    def test_deductible_once_per_occurrence_two_buildings(self) -> None:
        o = two_buildings("90000.00")
        self.assertEqual(pays(o), [D("59850.00"), D("80000.00")])
        self.assertTrue(has(lines(o), "total payable 139850.00"))
        p = two_buildings("70000.00")
        p["stated"] = {"items": {"B2": {"payable": "69750.00"}}}
        self.assertTrue(has(lines(p), "B2 deductible-order error: deductible applied more than once per occurrence"))

    def test_agreed_value_proportion_and_expiry(self) -> None:
        self.assertEqual(pays(agreed("1500000.00", "2026-12-31")), [D("175000.00")])
        self.assertEqual(pays(agreed("1500000.00", "2027-06-30")), [D("175000.00")])
        self.assertEqual(pays(agreed("1500000.00", "2026-05-01")), [D("145000.00")])
        self.assertTrue(has(lines(agreed("1500000.00", "2026-05-01")), "agreed value not in force, coinsurance applies"))

    def test_inflation_guard_146_days(self) -> None:
        g = claim([item("A", "100000.00", "1000.00", "L1")], [limit("L1", "100000.00", "80", inflation_guard_pct="8", limit_start_date="2026-01-01")])
        self.assertEqual((date(2026, 5, 27) - date(2026, 1, 1)).days, 146)
        self.assertEqual(guard_amount(build(g).limits[0], date(2026, 5, 27)), Fraction(3200))

    def test_rc_least_of_spent(self) -> None:
        o = rc("2026-06-15")
        r = settle(build(o))[0]
        self.assertEqual((money2(r.stage), money2(r.extra), money2(r.payable)), (D("85000.00"), D("20000.00"), D("105000.00")))
        o["stated"] = {"rc_holdback_released": "25000.00"}
        self.assertTrue(has(lines(o), "claim replacement-cost error: rc_holdback_released: at most 20000.00 is payable"))

    def test_rc_notice_181_days_flagged(self) -> None:
        late = (date(2026, 5, 27) + timedelta(days=181)).isoformat()
        o = rc(late)
        o["stated"] = {"rc_holdback_released": "20000.00"}
        out = lines(o)
        self.assertTrue(has(out, "A replacement-cost info: no replacement cost notice within 180 days of the loss"))
        self.assertTrue(has(out, "claim replacement-cost error: rc_holdback_released: at most 0.00 is payable"))
        self.assertEqual(settle(build(rc((date(2026, 5, 27) + timedelta(days=180)).isoformat())))[0].extra, Fraction(20000))

    def test_rc_pre_loss_notice_and_repair_dates_rejected(self) -> None:
        o = rc("2026-05-01")
        o["items"][0]["repaired_date"] = "2026-05-01"
        o["stated"] = {"rc_holdback_released": "20000.00"}
        self.assertEqual(settle(build(o))[0].extra, Fraction(0))
        out = lines(o)
        self.assertTrue(has(out, "A replacement-cost info: replacement cost notice date cannot be before the loss"))
        self.assertTrue(has(out, "claim replacement-cost error: rc_holdback_released: at most 0.00 is payable"))

        p = rc("2026-06-15")
        p["items"][0]["repaired_date"] = "2026-05-01"
        p["stated"] = {"rc_holdback_released": "20000.00"}
        self.assertEqual(settle(build(p))[0].extra, Fraction(0))
        out_p = lines(p)
        self.assertTrue(has(out_p, "A replacement-cost info: repaired date cannot be before the loss"))
        self.assertTrue(has(out_p, "claim replacement-cost error: rc_holdback_released: at most 0.00 is payable"))

        same_day = rc("2026-05-27")
        same_day["items"][0]["repaired_date"] = "2026-05-27"
        self.assertEqual(settle(build(same_day))[0].extra, Fraction(20000))

        # Small repairs (<= 2500) still reject pre-loss notice or repair dates
        small_item = item("A", "100000.00", "2000.00", "L1", valuation="rc", rc_cost="2000.00", acv="1500.00", amount_spent="2000.00")
        small_ok = claim([small_item], [limit("L1", "100000.00", "80")])
        self.assertEqual(settle(build(small_ok))[0].extra, Fraction(500))

        small_bad_notice = copy.deepcopy(small_ok)
        small_bad_notice["items"][0]["rc_notice_date"] = "2026-05-01"
        self.assertEqual(settle(build(small_bad_notice))[0].extra, Fraction(0))
        self.assertTrue(has(lines(small_bad_notice), "A replacement-cost info: replacement cost notice date cannot be before the loss"))

        small_bad_repair = copy.deepcopy(small_ok)
        small_bad_repair["items"][0]["repaired_date"] = "2026-05-01"
        self.assertEqual(settle(build(small_bad_repair))[0].extra, Fraction(0))
        self.assertTrue(has(lines(small_bad_repair), "A replacement-cost info: repaired date cannot be before the loss"))

    def test_rc_consumes_remaining_deductible(self) -> None:
        it = item("A", "10000.00", "10000.00", "L1", valuation="rc", rc_cost="10000.00", acv="1000.00", amount_spent="10000.00", repaired_date="2026-07-01", rc_notice_date="2026-06-15")
        b2 = item("B", "20000.00", "20000.00", "L2")
        o = claim([it, b2], [limit("L1", "100000.00", "80"), limit("L2", "100000.00", "80")], "5000.00")
        outcomes = settle(build(o))
        self.assertEqual((money2(outcomes[0].stage), money2(outcomes[0].extra), money2(outcomes[0].payable)), (D("0.00"), D("5000.00"), D("5000.00")))
        self.assertEqual(money2(outcomes[1].payable), D("20000.00"))
        o["stated"] = {"items": {"A": {"payable": "9000.00"}}, "rc_holdback_released": "9000.00"}
        out = lines(o)
        self.assertTrue(has(out, "A coinsurance error: payable: expected 5000.00, stated 9000.00"))
        self.assertTrue(has(out, "claim replacement-cost error: rc_holdback_released: at most 5000.00 is payable"))

    def test_rc_vacancy_reduces_released_holdback(self) -> None:
        o = rc("2026-06-15")
        o["items"][0]["vacant_days"] = 61
        r = settle(build(o))[0]
        self.assertEqual((money2(r.stage), money2(r.extra), money2(r.payable)), (D("72250.00"), D("17000.00"), D("89250.00")))
        o["stated"] = {"rc_holdback_released": "20000.00"}
        out = lines(o)
        self.assertTrue(has(out, "claim coinsurance info: total payable 89250.00, replacement cost released 17000.00"))
        self.assertTrue(has(out, "claim replacement-cost error: rc_holdback_released: at most 17000.00 is payable"))

    def test_zero_limit_ratio_rendered_as_zero(self) -> None:
        o = claim([item("A", "100000.00", "10000.00", "L1")], [limit("L1", "0.00", "80")])
        o["stated"] = {"items": {"A": {"penalty_ratio": "1"}}}
        out = lines(o)
        self.assertTrue(has(out, "A coinsurance info: ratio 0 (coinsurance), payable 0.00"))
        self.assertTrue(has(out, "A coinsurance error: penalty_ratio: expected 0, stated 1"))
        o["stated"] = {"items": {"A": {"penalty_ratio": "0"}}}
        self.assertFalse(has(lines(o), "penalty_ratio"))

    def test_fannie_mf_coinsurance_without_agreed_amount(self) -> None:
        mf = {"kind": "fannie_mf", "insurable_value": "1000000.00", "building_count": 1}
        o = claim([item("A", "1000000.00", "1000.00", "L1")], [limit("L1", "1000000.00", "80")], lender=mf)
        self.assertTrue(has(lines(o), "L1 replacement-cost error: fannie_mf: a coinsurance clause needs an agreed amount"))
        o["limits"][0]["agreed_value"] = "1000000.00"
        o["limits"][0]["agreed_value_expiry"] = "2026-12-31"
        self.assertFalse(has(lines(o), "fannie_mf"))
        o["limits"][0]["agreed_value_expiry"] = "2026-05-01"
        self.assertTrue(has(lines(o), "L1 replacement-cost error: fannie_mf: a coinsurance clause needs an agreed amount"))
        o["limits"][0]["agreed_value_expiry"] = "2026-12-31"
        o["limits"][0]["limit_start_date"] = "2026-06-01"
        self.assertTrue(has(lines(o), "L1 replacement-cost error: fannie_mf: a coinsurance clause needs an agreed amount"))

    def test_fannie_sf_rule_switch_2026_03_18(self) -> None:
        sf = {"kind": "fannie_sf", "insurable_value": "1000000.00", "building_count": 1, "application_date": "2026-03-17"}
        o = claim([item("A", "1000000.00", "1000.00", "L1")], [limit("L1", "700000.00", "0")], lender=sf)
        self.assertTrue(has(lines(o), "claim replacement-cost error: fannie_sf: application before 2026-03-18"))
        o["lender_profile"]["application_date"] = "2026-03-18"
        out = lines(o)
        self.assertFalse(has(out, "replacement-cost error"))
        self.assertTrue(has(out, "fannie_sf: the 80 percent test was retired on 2026-03-18"))

    def test_float_input_exit_2(self) -> None:
        code, out, err = run([path("float.json")])
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.startswith("error: ") and "float literal" in err)
        self.assertEqual(run(["--bogus"])[0], 2)
        with self.assertRaises(InputError):
            build(dict(sample("claim.json"), form_edition="CP0010-0607"))

    def test_cli_clean_sample_exit_0(self) -> None:
        code, out, err = run([path("claim.json")])
        self.assertEqual((code, err), (0, ""))
        self.assertTrue(out.endswith("files: 1, errors: 0, warnings: 0" + chr(10)))
        self.assertIn("claim coinsurance info: total payable 409850.00, replacement cost released 20000.00", out)

    def test_cli_bad_sample_exit_1(self) -> None:
        code, out, err = run([path("bad_claim.json")])
        self.assertEqual((code, err), (1, ""))
        self.assertTrue(out.endswith("files: 1, errors: 11, warnings: 1" + chr(10)))
        self.assertIn("A deductible-order error: deductible taken before the ratio", out)
        self.assertIn("C agreed-value-inflation error: penalty_ratio: expected 9/10, stated 1", out)
        self.assertTrue(all(32 <= ord(c) < 127 or c == chr(10) for c in out))
        spoiled = copy.deepcopy(sample("claim.json"))
        spoiled["limits"][0]["blanket"] = True
        spoiled["items"][4]["limit_id"] = "L1"
        build(spoiled)
        spoiled["limits"][1]["blanket"] = False
        spoiled["items"][0]["limit_id"] = "L2"
        with self.assertRaises(InputError):
            build(spoiled)


if __name__ == "__main__":
    unittest.main()
