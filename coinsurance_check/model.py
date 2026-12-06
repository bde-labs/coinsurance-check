import json
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, NamedTuple, Optional

MAX_BYTES = 1000000
FORM = "CP0010-1012"
KINDS = ("building", "bpp")
VALUATIONS = ("acv", "rc")
PROFILES = ("none", "fannie_mf", "fannie_sf")
DIGITS = "0123456789"


class InputError(Exception):
    pass


class Item(NamedTuple):
    id: str
    kind: str
    value: Decimal
    loss: Decimal
    limit_id: str
    valuation: str
    rc_cost: Decimal
    acv: Decimal
    spent: Decimal
    repaired: Optional[date]
    notice: Optional[date]
    vacant_days: int


class Limit(NamedTuple):
    id: str
    amount: Decimal
    pct: Decimal
    blanket: bool
    agreed: Optional[Decimal]
    agreed_expiry: Optional[date]
    guard_pct: Optional[Decimal]
    start: Optional[date]


class Lender(NamedTuple):
    kind: str
    application: Optional[date]
    insurable: Decimal
    buildings: int


class Claim(NamedTuple):
    occurrence: date
    deductible: Decimal
    expiry: date
    items: List[Item]
    limits: List[Limit]
    lender: Lender
    stated: Dict[str, Any]


def _no_float(text: str) -> Any:
    raise InputError("a float literal is not allowed; use a decimal string")


def _no_const(text: str) -> Any:
    raise InputError("invalid JSON constant " + text)


def parse_bytes(data: bytes) -> Any:
    if len(data) > MAX_BYTES:
        raise InputError("file is larger than 1000000 bytes")
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise InputError("not valid UTF-8")
    try:
        return json.loads(text, parse_float=_no_float, parse_constant=_no_const)
    except ValueError:
        raise InputError("invalid JSON")
    except RecursionError:
        raise InputError("invalid JSON")


def keys(obj: Any, names: List[str], where: str, optional: Optional[List[str]] = None) -> Dict[str, Any]:
    if not isinstance(obj, dict):
        raise InputError(where + " must be an object")
    allowed = set(names) | set(optional or [])
    for k in obj:
        if k not in allowed:
            raise InputError(where + ": unknown key " + str(k))
    for k in names:
        if k not in obj:
            raise InputError(where + ": missing key " + k)
    return obj


def text_of(v: Any, where: str) -> str:
    if not isinstance(v, str) or not v or len(v) > 40 or any(ord(c) < 33 or ord(c) > 126 for c in v):
        raise InputError(where + " must be a short printable ASCII string")
    return v


def count(v: Any, where: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or v < 0 or v > 100000:
        raise InputError(where + " must be a whole number from 0 to 100000")
    return v


def money(v: Any, where: str, negative: bool = False) -> Decimal:
    if not isinstance(v, str) or not v or len(v) > 20:
        raise InputError(where + " must be a decimal string")
    body = v[1:] if negative and v[0] == "-" else v
    parts = body.split(".")
    if len(parts) > 2 or not all(p and all(c in DIGITS for c in p) for p in parts):
        raise InputError(where + " must be a decimal string")
    try:
        return Decimal(v)
    except InvalidOperation:
        raise InputError(where + " must be a decimal string")


def day(v: Any, where: str) -> date:
    if not isinstance(v, str) or len(v) != 10 or v[4] != "-" or v[7] != "-":
        raise InputError(where + " must be a date YYYY-MM-DD")
    try:
        d = date(int(v[0:4]), int(v[5:7]), int(v[8:10]))
    except ValueError:
        raise InputError(where + " must be a real date YYYY-MM-DD")
    if d.year < 1990 or d.year > 2040:
        raise InputError(where + " must be between 1990 and 2040")
    return d


def maybe(v: Any, fn: Any, where: str) -> Any:
    return None if v is None else fn(v, where)


def listing(v: Any, where: str) -> List[Any]:
    if not isinstance(v, list) or not v or len(v) > 200:
        raise InputError(where + " must be a list of 1 to 200 items")
    return v


def load_item(raw: Any, n: int) -> Item:
    w = "items[%d]" % n
    i = keys(raw, ["id", "kind", "value_at_loss", "loss", "limit_id", "valuation", "rc_cost", "acv", "amount_spent", "repaired_date", "rc_notice_date", "vacant_days"], w)
    if i["kind"] not in KINDS or i["valuation"] not in VALUATIONS:
        raise InputError(w + ": kind must be building or bpp and valuation acv or rc")
    value = money(i["value_at_loss"], w + ".value_at_loss")
    if value <= 0:
        raise InputError(w + ".value_at_loss must be above zero")
    return Item(text_of(i["id"], w + ".id"), i["kind"], value, money(i["loss"], w + ".loss"), text_of(i["limit_id"], w + ".limit_id"), i["valuation"],
                money(i["rc_cost"], w + ".rc_cost"), money(i["acv"], w + ".acv"), money(i["amount_spent"], w + ".amount_spent"),
                maybe(i["repaired_date"], day, w + ".repaired_date"), maybe(i["rc_notice_date"], day, w + ".rc_notice_date"), count(i["vacant_days"], w + ".vacant_days"))


def load_limit(raw: Any, n: int) -> Limit:
    w = "limits[%d]" % n
    g = keys(raw, ["id", "amount", "coinsurance_pct", "blanket"], w, ["agreed_value", "agreed_value_expiry", "inflation_guard_pct", "limit_start_date"])
    if not isinstance(g["blanket"], bool):
        raise InputError(w + ".blanket must be true or false")
    pct = money(g["coinsurance_pct"], w + ".coinsurance_pct")
    if pct > 100:
        raise InputError(w + ".coinsurance_pct must be at most 100")
    return Limit(text_of(g["id"], w + ".id"), money(g["amount"], w + ".amount"), pct, g["blanket"], maybe(g.get("agreed_value"), money, w + ".agreed_value"),
                 maybe(g.get("agreed_value_expiry"), day, w + ".agreed_value_expiry"), maybe(g.get("inflation_guard_pct"), money, w + ".inflation_guard_pct"),
                 maybe(g.get("limit_start_date"), day, w + ".limit_start_date"))


def load_stated(raw: Any) -> Dict[str, Any]:
    s = keys(raw, [], "stated", ["items", "total_payable", "rc_holdback_released"])
    out: Dict[str, Any] = {"items": {}}
    items = s.get("items", {})
    if not isinstance(items, dict):
        raise InputError("stated.items must be an object")
    for iid, r in items.items():
        t = keys(r, [], "stated.items." + iid, ["penalty_ratio", "payable"])
        out["items"][text_of(iid, "stated item id")] = {"penalty_ratio": money(t["penalty_ratio"], "stated penalty_ratio") if "penalty_ratio" in t else None,
                                                         "payable": money(t["payable"], "stated payable") if "payable" in t else None}
    for k in ("total_payable", "rc_holdback_released"):
        if k in s:
            out[k] = money(s[k], "stated " + k)
    return out


def load_claim(data: bytes) -> Claim:
    r = keys(parse_bytes(data), ["form_edition", "occurrence_date", "deductible", "items", "limits", "policy_expiry", "lender_profile", "stated"], "claim")
    if r["form_edition"] != FORM:
        raise InputError("form_edition must be " + FORM)
    items = [load_item(x, i) for i, x in enumerate(listing(r["items"], "items"))]
    limits = [load_limit(x, i) for i, x in enumerate(listing(r["limits"], "limits"))]
    lp = keys(r["lender_profile"], ["kind", "insurable_value", "building_count"], "lender_profile", ["application_date"])
    if lp["kind"] not in PROFILES:
        raise InputError("lender_profile.kind must be one of " + ", ".join(PROFILES))
    app = maybe(lp.get("application_date"), day, "lender_profile.application_date")
    if lp["kind"] == "fannie_sf" and app is None:
        raise InputError("lender_profile.application_date is required for fannie_sf")
    lender = Lender(lp["kind"], app, money(lp["insurable_value"], "lender_profile.insurable_value"), count(lp["building_count"], "lender_profile.building_count"))
    occurrence, expiry = day(r["occurrence_date"], "occurrence_date"), day(r["policy_expiry"], "policy_expiry")
    if occurrence > expiry:
        raise InputError("occurrence_date is after policy_expiry")
    ids = [i.id for i in items]
    lids = [g.id for g in limits]
    if len(set(ids)) != len(ids) or len(set(lids)) != len(lids):
        raise InputError("item ids and limit ids must be unique")
    by = {g.id: g for g in limits}
    uses: Dict[str, int] = {}
    for i in items:
        if i.limit_id not in by:
            raise InputError("items: unknown limit_id " + i.limit_id)
        uses[i.limit_id] = uses.get(i.limit_id, 0) + 1
        if by[i.limit_id].blanket and i.valuation == "rc":
            raise InputError("items: a blanket limit cannot cover an rc item")
    for g in limits:
        if uses.get(g.id, 0) > 1 and not g.blanket:
            raise InputError("limits: " + g.id + " covers several items but is not blanket")
    stated = load_stated(r["stated"])
    for iid in stated["items"]:
        if iid not in ids:
            raise InputError("stated.items: unknown item " + iid)
    return Claim(occurrence, money(r["deductible"], "deductible"), expiry, items, limits, lender, stated)
