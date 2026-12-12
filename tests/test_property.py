"""lookup_property() and check_rental(situation=...) with mocked city data, Claude and Tavily (no network)."""
import datetime as dt
import re
from types import SimpleNamespace

import pytest
import requests

import rental_check as rc

TODAY = dt.date.today()
RECENT = (TODAY - dt.timedelta(days=200)).isoformat()
OLD = (TODAY - dt.timedelta(days=12 * 365)).isoformat()
FUTURE = (TODAY + dt.timedelta(days=500)).isoformat()

PARCELS = {
    "111.": {"parcel_id": "111.", "street_name": "WISCONSIN", "taxpayer_1": "ACME RENTALS LLC",
             "taxpayer_city": "MCHENRY", "taxpayer_state": "IL", "sale_date": "2025-05-29",
             "amt_sale_price": 94900, "year_built": 1929},
    "222.": {"parcel_id": "222.", "street_name": "OTHER", "taxpayer_1": "ACME RENTALS LLC"},
    "333.": {"parcel_id": "333.", "street_name": "THIRD", "taxpayer_1": "ACME RENTALS LLC"},
    "444.": {"parcel_id": "444.", "street_prefix": "E", "street_name": "GRAND", "taxpayer_1": "EAST SIDE OWNER LLC"},
}
VIEW = {
    "111.": {"parcel_id": "111.", "current_reg_record": "REG1", "current_cofc_expired_date": FUTURE},
    "222.": {"parcel_id": "222.", "current_reg_record": "REG2", "current_cofc_expired_date": None},
}
BLIGHT = [
    {"ticket_number": "T-NEW", "ticket_issued_date": RECENT, "ordinance_description": "No certificate",
     "amt_fine": 250, "amt_balance_due": 0, "payment_status": "PAID IN FULL"},
    {"ticket_number": "T-OLD-PAID", "ticket_issued_date": OLD, "ordinance_description": "Old paid",
     "amt_fine": 50, "amt_balance_due": 0, "payment_status": "PAID IN FULL"},
    {"ticket_number": "T-OLD-DUE", "ticket_issued_date": OLD, "ordinance_description": "Old unpaid",
     "amt_fine": 100, "amt_balance_due": 140, "payment_status": "NO PAYMENT APPLIED"},
]
CALLS: list = []


class Resp:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


def fake_get(url, params=None, timeout=None, blight_fails=False):
    CALLS.append((url, dict(params or {})))
    where, fields = params["where"], params.get("outFields", "")
    feats = lambda rows: Resp({"features": [{"attributes": r} for r in rows]})
    if "parcel_file_current" in url:
        if m := re.search(r"taxpayer_1 = '(.+)'", where):
            return feats([{"parcel_id": p["parcel_id"]} for p in PARCELS.values() if p["taxpayer_1"] == m.group(1)])
        if m := re.search(r"parcel_id = '(.+)'", where):
            return feats([PARCELS[m.group(1)]] if m.group(1) in PARCELS else [])
        if "street_number = '320'" in where:  # only 320 E Grand has a parcel
            return feats([{"parcel_id": "444.", "street_prefix": "E", "street_name": "GRAND"}])
        return feats([PARCELS["111."]] if "street_number = '17189'" in where else [])
    if "compliance_public_view" in url:
        ids = re.findall(r"'([^']+)'", where)
        return feats([VIEW[i] for i in ids if i in VIEW])
    if "blight_tickets" in url:
        if blight_fails:
            raise requests.exceptions.ReadTimeout("slow")
        return feats([dict(b) for b in BLIGHT])
    raise AssertionError(url)


@pytest.fixture(autouse=True)
def mock_arcgis(monkeypatch):
    CALLS.clear()
    monkeypatch.setattr(rc.requests, "get", fake_get)


LOOKUP = {"input": "17189 Wisconsin St", "status": "certified",
          "certificates": [{"address": "17189 Wisconsin St", "parcel_id": "111."}], "registrations": []}


def test_owner_portfolio_and_out_of_state():
    p = rc.lookup_property(LOOKUP)
    assert p["status"] == "ok" and p["parcel_id"] == "111."
    assert p["owner"] == "ACME RENTALS LLC" and p["owner_out_of_state"] is True
    assert (p["owner_property_count"], p["owner_registered_count"], p["owner_certified_count"]) == (3, 2, 1)


def test_blight_shows_recent_or_unpaid_only():
    p = rc.lookup_property(LOOKUP)
    assert p["blight_total"] == 3 and p["blight_open"] == 1
    assert [t["ticket"] for t in p["blight_tickets"]] == ["T-NEW", "T-OLD-DUE"]


def test_blight_never_requests_owner_names():
    rc.lookup_property(LOOKUP)
    blight_fields = [c[1]["outFields"] for c in CALLS if "blight_tickets" in c[0]]
    assert blight_fields and all("owner" not in f and f != "*" for f in blight_fields)


def test_blight_timeout_is_partial_not_fatal(monkeypatch):
    monkeypatch.setattr(rc.requests, "get", lambda *a, **k: fake_get(*a, blight_fails=True, **k))
    p = rc.lookup_property(LOOKUP)
    assert p["status"] == "ok" and p["owner"] == "ACME RENTALS LLC"
    assert p["blight_open"] is None
    assert any("blight" in n for n in p["notes"])


def test_parcel_fallback_by_address_when_not_on_rental_lists():
    p = rc.lookup_property({"input": "17189 Wisconsin St", "status": "not_found", "certificates": [], "registrations": []})
    assert p["status"] == "ok" and p["parcel_id"] == "111."


def test_no_parcel_is_not_found_not_error():
    p = rc.lookup_property({"input": "99999 Fake St", "status": "not_found", "certificates": [], "registrations": []})
    assert p["status"] == "not_found" and p["owner"] is None


# ---- check_rental passes property facts + situation to Claude and returns the new keys
class FakeMessages:
    def __init__(self):
        self.seen = []

    def create(self, **kw):
        self.seen.append(kw)
        text = "## What this means for you\nx\n## Your next 3 steps\n1. x\n## Watch out\n- x\n## Draft message\nHi\n## Sources\n- x"
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason="end_turn")


def test_check_rental_situation_and_property(monkeypatch):
    fake = FakeMessages()
    monkeypatch.setattr(rc, "Anthropic", lambda **kw: SimpleNamespace(messages=fake))
    monkeypatch.setattr(rc, "TavilyClient", lambda: None)
    monkeypatch.setattr(rc, "lookup_rental", lambda a: dict(LOOKUP))
    events = []
    res = rc.check_rental("17189 Wisconsin St", situation="Eviction notice", on_event=lambda k, d: events.append(k))
    first = fake.seen[0]["messages"][0]["content"]
    assert "Renter's situation: Eviction notice" in first and "ACME RENTALS LLC" in first
    assert "## Draft message" in fake.seen[0]["system"]
    assert res["property"]["owner"] == "ACME RENTALS LLC" and res["situation"] == "Eviction notice"
    assert "Property data" in events and "## Draft message" in res["answer"]


# ---- time zone: the cloud server runs in UTC, the city and renters are on Detroit time
def test_last_updated_is_detroit_time(monkeypatch):
    epoch_ms = int(dt.datetime(2026, 12, 12, 9, 26, tzinfo=dt.timezone.utc).timestamp() * 1000)  # 04:26 EST
    monkeypatch.setattr(rc.requests, "get", lambda *a, **k: Resp({"editingInfo": {"lastEditDate": epoch_ms}}))
    assert rc._last_updated("layer") == "2026-12-12 04:26 EST"


def test_epoch_expiry_uses_detroit_date():
    # 2027-01-01 03:00 UTC is still Dec 31 in Detroit
    epoch_ms = int(dt.datetime(2027, 1, 1, 3, 0, tzinfo=dt.timezone.utc).timestamp() * 1000)
    assert rc._days_left({"expired_date": epoch_ms}, dt.date(2026, 12, 31)) == 0


# ---- sources and escrow guardrails reach Tavily / Claude
def test_search_excludes_property_management_sites():
    seen = {}
    client = SimpleNamespace(search=lambda **kw: seen.update(kw) or {"results": []})
    rc.run_tool(client, "tavily_search", {"query": "detroit rent escrow"})
    assert "greatlakespmg.com" in seen["exclude_domains"]


def test_prompt_has_escrow_and_source_rules():
    assert "never tell the renter to stop paying or withhold rent" in rc.SYSTEM
    assert "Never cite landlord or property-management company sites" in rc.SYSTEM


def test_situation_steers_first_search(monkeypatch):
    fake = FakeMessages()
    monkeypatch.setattr(rc, "Anthropic", lambda **kw: SimpleNamespace(messages=fake))
    monkeypatch.setattr(rc, "TavilyClient", lambda: None)
    monkeypatch.setattr(rc, "lookup_rental", lambda a: dict(LOOKUP))
    rc.check_rental("17189 Wisconsin St", situation="No heat / repairs")
    assert "The renter's situation is: No heat / repairs" in fake.seen[0]["system"]
    assert "Your FIRST search must target this situation" in fake.seen[0]["system"]
    fake2 = FakeMessages()
    monkeypatch.setattr(rc, "Anthropic", lambda **kw: SimpleNamespace(messages=fake2))
    rc.check_rental("17189 Wisconsin St")
    assert "FIRST search must target" not in fake2.seen[0]["system"]


def test_property_fallback_respects_direction():
    p = rc.lookup_property({"input": "320 W Grand Blvd", "status": "not_found", "certificates": [], "registrations": []})
    assert p["status"] == "not_found" and p["owner"] is None


def test_blight_retries_once_after_timeout(monkeypatch):
    calls = {"blight": 0}

    def flaky(url, params=None, timeout=None):
        if "blight_tickets" in url:
            calls["blight"] += 1
            if calls["blight"] == 1:
                raise requests.exceptions.ReadTimeout("slow")
            assert timeout == 15
        return fake_get(url, params, timeout)

    monkeypatch.setattr(rc.requests, "get", flaky)
    p = rc.lookup_property(LOOKUP)
    assert calls["blight"] == 2 and p["blight_total"] == 3
