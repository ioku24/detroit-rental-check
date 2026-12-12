"""lookup_rental() against a mocked City of Detroit ArcGIS API (no network).

The fake server applies the same filter the real one does for our query
(street_number = N AND a LIKE on street_name), so the matching logic in
rental_check.py is what gets tested.
"""
import datetime as dt
import re

import pytest

import rental_check as rc

TODAY = dt.date.today()
FUTURE = (TODAY + dt.timedelta(days=900)).isoformat()
SOON = (TODAY + dt.timedelta(days=30)).isoformat()
PAST = (TODAY - dt.timedelta(days=30)).isoformat()


def row(number, name, *, prefix=None, type_=None, expired=FUTURE, days=900, address=None):
    parts = [str(number), prefix, name, type_]
    return {
        "address": address if address is not None else " ".join(p for p in parts if p),
        "street_number": number, "street_prefix": prefix, "street_name": name, "street_type": type_,
        "issued_date": "2026-01-01", "expired_date": expired, "num_days_until_expired": days,
        "neighborhood": "Test", "council_district": "1", "record_id": f"R-{number}-{name}",
        "registration_type": "Rental Registration",
    }


CERTS = [
    row(17189, "Wisconsin", type_="St"),
    row(35, "Grand River", type_="Ave"),
    row(35, "Park", type_="St"),
    row(320, "Grand", prefix="E", type_="Blvd"),
    row(12601, "7 Mile", prefix="W", type_="Rd"),
    row(100, "Main", type_="St"),
    row(123, "Main", type_="St"),
    row(500, "Expired", type_="St", expired=PAST, days=400),  # stale num_days says valid; the date says expired
    row(600, "Soon", type_="St", expired=SOON, days=400),
    row(700, "Nulladdr", type_="St"),
    row(700, "Nulladdress", type_="St", address=None),
]
CERTS[-1]["address"] = None
REGS = [
    row(17189, "Wisconsin", type_="St"),
    row(12772, "Griggs", type_="St"),
    row(15330, "Asbury", type_="Park"),
    row(35, "Grand", prefix="W", type_="Blvd"),
    row(35, "Park", type_="Ave"),
    row(500, "Expired", type_="St"),
]


class FakeResp:
    def __init__(self, data):
        self._data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self._data


def fake_get(url, params=None, timeout=None):
    where = (params or {}).get("where")
    if where is None:  # _last_updated() metadata call
        return FakeResp({"editingInfo": {"lastEditDate": 1765500000000}})
    rows = CERTS if "compliance_certificates" in url else REGS
    number = int(re.search(r"street_number = (\d+)", where).group(1))
    likes = re.findall(r"LIKE '([^']*)'", where)

    def like(value, pat):
        rx = "^" + re.escape(pat).replace("%", ".*") + "$"
        return re.match(rx, value) is not None

    hits = [r for r in rows if r["street_number"] == number
            and any(like((r["street_name"] or "").upper(), p) for p in likes)]
    return FakeResp({"features": [{"attributes": dict(r)} for r in hits]})


@pytest.fixture(autouse=True)
def mock_arcgis(monkeypatch):
    monkeypatch.setattr(rc.requests, "get", fake_get)


def status(address):
    return rc.lookup_rental(address)["status"]


# ---- regression pair + earlier fixes
@pytest.mark.parametrize("address,want", [
    ("17189 Wisconsin St", "certified"),
    ("12772 Griggs St", "registered_only"),
    ("17189 Wisconsin", "certified"),                       # no suffix typed: still matches
    ("17189 wisconsin street, detroit, mi", "certified"),
    ("17189 Wisconsin St Detroit MI 48221", "certified"),
    ("35 Grand River Ave", "certified"),
    ("35 W Grand Blvd", "registered_only"),                 # not Grand River's certificate
    ("12601 Seven Mile Rd", "certified"),                   # Seven Mile == 7 Mile
    ("12601 W 7 Mile", "certified"),
])
def test_known_addresses(address, want):
    assert status(address) == want


# ---- 7b bugs (these failed on fc28014 / efe282c)
def test_park_ave_is_not_park_st():
    res = rc.lookup_rental("35 Park Ave")
    assert res["status"] == "registered_only"
    assert "35 Park St" in res.get("other_streets_same_number", [])


def test_park_without_suffix_is_ambiguous_never_certified():
    res = rc.lookup_rental("35 Park")  # city has 35 Park St (certified) AND 35 Park Ave (registered)
    assert res["status"] == "not_found" and res.get("ambiguous") is True
    assert {"35 Park St", "35 Park Ave"} <= set(res["other_streets_same_number"])


@pytest.mark.parametrize("address", ["17189 Wisconsin St Detroit MI 48221-1234",
                                     "17189 Wisconsin St, Detroit, MI 48221-1234"])
def test_zip_plus_four(address):
    assert status(address) == "certified"


def test_direction_mismatch_is_not_a_match():
    res = rc.lookup_rental("320 W Grand Blvd")
    assert res["status"] == "not_found"
    assert "320 E Grand Blvd" in res.get("other_streets_same_number", [])


def test_direction_spelled_out():
    assert status("320 East Grand Boulevard") == "certified"


def test_expired_certificate_uses_date_not_days():
    res = rc.lookup_rental("500 Expired St")
    assert res["status"] == "expired"
    assert res["certificates"] == []
    assert [c["expired_date"] for c in res["expired_certificates"]] == [PAST]


def test_expiring_uses_date():
    assert status("600 Soon St") == "expiring"


@pytest.mark.parametrize("address", ["100-110 Main St", "100 - 110 Main St", "123 1/2 Main St", "100A Main St"])
def test_ranges_fractions_unit_letters(address):
    assert status(address) == "certified"


def test_park_as_street_type():
    # City data: '15330 Asbury Park' is name 'Asbury' + type 'Park'. Missed on efe282c.
    assert status("15330 Asbury Park") == "registered_only"


def test_null_address_in_city_data_does_not_crash():
    assert status("700 Nulladdr St") == "certified"


# ---- negative controls: the matcher must be able to say no
@pytest.mark.parametrize("address", ["99999 Fake St", "17191 Wisconsin St", "36 Grand River Ave"])
def test_negative_control(address):
    assert status(address) == "not_found"


def test_unparseable_input():
    res = rc.lookup_rental("Wisconsin St")
    assert res["status"] == "error" and res["detail"].startswith("Could not read")
