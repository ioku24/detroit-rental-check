"""Detroit Rental Check: is this Detroit rental certified, and what can the renter do?

Three layers:
  1. City of Detroit open data (deterministic): `lookup_rental()` checks the live
     BSEED rental-registration and Certificate-of-Compliance lists for the address.
  2. Tavily (live web): `run_tool()` runs `tavily_search` / `tavily_extract` to pull
     TODAY's renter rules, rent-escrow status, complaint process and legal help.
  3. Claude (reasoning): `check_rental()` runs a tool-calling loop where Claude decides
     what to look up with Tavily, reads it, and writes a plain-English, cited answer.

The Claude + Tavily tool loop is adapted from the Tavily hackathon starter
(github.com/lakshyaag-tavily/tavily-hackathon-starter, quickstart/claude.py).

Run:
    uv run rental_check.py "17189 Wisconsin St"
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable
from zoneinfo import ZoneInfo

import anthropic
import requests
import tavily.errors
from anthropic import Anthropic
from dotenv import find_dotenv, load_dotenv
from tavily import TavilyClient

DETROIT = ZoneInfo("America/Detroit")  # city data and renters are on Detroit time, the cloud server is UTC
DEFAULT_MODEL = "claude-sonnet-5-5"  # switch: --model claude-opus-5-5

# City of Detroit open data (BSEED), ArcGIS feature layers.
ARCGIS = "https://services2.arcgis.com/qvkbeam7Wirps6zC/arcgis/rest/services"
CERT_LAYER = f"{ARCGIS}/bseed_active_residential_compliance_certificates/FeatureServer/0"
REG_LAYER = f"{ARCGIS}/bseed_rental_registrations/FeatureServer/0"
CERT_PAGE = "https://data.detroitmi.gov/datasets/detroitmi::active-residential-certificates-of-compliance/about"
REG_PAGE = "https://data.detroitmi.gov/datasets/detroitmi::rental-registrations/about"
PARCEL_LAYER = f"{ARCGIS}/parcel_file_current/FeatureServer/0"
BLIGHT_LAYER = f"{ARCGIS}/blight_tickets/FeatureServer/0"
COMPLIANCE_VIEW = f"{ARCGIS}/bseed_building_rental_compliance_public_view/FeatureServer/0"
PROPERTY_TIMEOUT = 10  # seconds per call; property facts are best-effort and never block the answer

DIR_CANON = {"N": "N", "NORTH": "N", "S": "S", "SOUTH": "S", "E": "E", "EAST": "E", "W": "W", "WEST": "W"}
# Landlord / property-management marketing sites: never a source for renter advice.
EXCLUDE_DOMAINS = [
    "greatlakespmg.com", "biggerpockets.com", "turbotenant.com", "rentecdirect.com", "avail.co",
    "rentprep.com", "landlordology.com", "landlordstudio.com", "baselane.com", "rentredi.com",
    "zillow.com", "apartments.com", "realtor.com", "redfin.com",
]
LOCAL_NEWS = [
    "bridgedetroit.com", "outliermedia.org", "freep.com", "detroitnews.com",
    "cbsnews.com", "clickondetroit.com", "planetdetroit.org", "michiganlegalhelp.org",
]

EventFn = Callable[[str, str], None]


def _today() -> dt.date:
    return dt.datetime.now(DETROIT).date()


def _noop(kind: str, detail: str) -> None:
    pass


# ---------------------------------------------------------------- 1. City data

TYPE_CANON = {
    "ST": "ST", "STREET": "ST", "AVE": "AVE", "AV": "AVE", "AVENUE": "AVE", "BLVD": "BLVD", "BOULEVARD": "BLVD",
    "RD": "RD", "ROAD": "RD", "DR": "DR", "DRIVE": "DR", "CT": "CT", "COURT": "CT", "PL": "PL", "PLACE": "PL",
    "LN": "LN", "LANE": "LN", "PKWY": "PKWY", "PARKWAY": "PKWY", "TER": "TER", "TERRACE": "TER",
    "HWY": "HWY", "HIGHWAY": "HWY", "CIR": "CIR", "CIRCLE": "CIR", "WAY": "WAY",
    # Also used as street_type in the city data ('15330 Asbury Park' = name Asbury, type Park).
    "PARK": "PARK", "ROW": "ROW", "GDNS": "GDNS", "GARDENS": "GDNS", "FWY": "FWY", "FREEWAY": "FWY",
    "SQ": "SQ", "SQUARE": "SQ", "TRL": "TRL", "TRAIL": "TRL",
}


# City data mixes "Seven Mile" / "7 Mile", "Second" / "2nd", "Twenty-Second" / "22nd": compare in digit form.
_ONES = ["ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE"]
_ONES_ORD = ["FIRST", "SECOND", "THIRD", "FOURTH", "FIFTH", "SIXTH", "SEVENTH", "EIGHTH", "NINTH"]
_TEENS = ["TEN", "ELEVEN", "TWELVE", "THIRTEEN", "FOURTEEN", "FIFTEEN", "SIXTEEN", "SEVENTEEN", "EIGHTEEN", "NINETEEN"]
_TEENS_ORD = ["TENTH", "ELEVENTH", "TWELFTH", "THIRTEENTH", "FOURTEENTH", "FIFTEENTH", "SIXTEENTH", "SEVENTEENTH",
              "EIGHTEENTH", "NINETEENTH"]
_TENS = ["TWENTY", "THIRTY", "FORTY", "FIFTY", "SIXTY", "SEVENTY", "EIGHTY", "NINETY"]
_TENS_ORD = ["TWENTIETH", "THIRTIETH", "FORTIETH", "FIFTIETH", "SIXTIETH", "SEVENTIETH", "EIGHTIETH", "NINETIETH"]


def _ordinal(n: int) -> str:
    return f"{n}{'TH' if 11 <= n % 100 <= 13 else {1: 'ST', 2: 'ND', 3: 'RD'}.get(n % 10, 'TH')}"


NUM_WORDS = {
    **{w: str(i) for i, w in enumerate(_ONES, 1)}, **{w: _ordinal(i) for i, w in enumerate(_ONES_ORD, 1)},
    **{w: str(i) for i, w in enumerate(_TEENS, 10)}, **{w: _ordinal(i) for i, w in enumerate(_TEENS_ORD, 10)},
    **{w: str(i * 10) for i, w in enumerate(_TENS, 2)}, **{w: _ordinal(i * 10) for i, w in enumerate(_TENS_ORD, 2)},
}


def _first_word(n: int, ordinal: bool) -> str:
    """First word of n (1-99) spelled out: 25, ordinal -> 'TWENTY' (Twenty-Fifth); 7 -> 'SEVEN'."""
    if n < 10:
        return (_ONES_ORD if ordinal else _ONES)[n - 1]
    if n < 20:
        return (_TEENS_ORD if ordinal else _TEENS)[n - 10]
    return (_TENS_ORD if ordinal and n % 10 == 0 else _TENS)[n // 10 - 2]


# Digit form -> first spelled word, so the city query also finds the spelled-out street name.
WORD_FOR = {**{str(n): _first_word(n, False) for n in range(1, 100)},
            **{_ordinal(n): _first_word(n, True) for n in range(1, 100)}}


def _numberize(tokens: list[str]) -> list[str]:
    """['TWENTY', 'FIFTH'] -> ['25TH']; ['SEVEN', 'MILE'] -> ['7', 'MILE']."""
    out, i = [], 0
    while i < len(tokens):
        t, nxt = tokens[i], tokens[i + 1] if i + 1 < len(tokens) else None
        if t in _TENS and nxt in _ONES + _ONES_ORD:
            n = (_TENS.index(t) + 2) * 10 + (_ONES + _ONES_ORD).index(nxt) % 9 + 1
            out.append(_ordinal(n) if nxt in _ONES_ORD else str(n))
            i += 2
            continue
        out.append(NUM_WORDS.get(t, t))
        i += 1
    return out


CITY_STATE = {"DETROIT", "MI", "MICH", "MICHIGAN"}


def _tokens(text: str | None) -> list[str]:
    return re.sub(r"[^A-Z0-9 ]", " ", (text or "").upper()).split()


def split_street(tokens: list[str]) -> tuple[str | None, str, str | None]:
    """['W', 'GRAND', 'BLVD'] -> ('W', 'GRAND', 'BLVD'); ['SEVEN', 'MILE'] -> (None, '7 MILE', None).

    Direction and type are canonical (WEST -> W, STREET -> ST). The name always keeps at least one word,
    so 'North St' stays name 'NORTH'.
    """
    tokens = list(tokens)
    prefix = typ = None
    if len(tokens) > 2 and tokens[-1] in DIR_CANON and tokens[-2] in TYPE_CANON:  # 'Main St W'
        prefix = DIR_CANON[tokens.pop()]
    if len(tokens) > 1 and tokens[-1] in TYPE_CANON:
        typ = TYPE_CANON[tokens.pop()]
    if prefix is None and len(tokens) > 1 and tokens[0] in DIR_CANON:
        prefix = DIR_CANON[tokens.pop(0)]
    return prefix, " ".join(_numberize(tokens)), typ


def street_key(name: str) -> str:
    """Street name without direction/type, numbers in digit form: 'W. Grand Blvd' -> 'GRAND'."""
    return split_street(_tokens(name))[1]


def parse_street_input(address: str) -> tuple[int | None, str | None, str | None, str | None]:
    """'100-110 W Grand Blvd Apt 2, Detroit MI' -> (100, 'W', 'GRAND', 'BLVD')."""
    a = address.upper().split(",")[0]
    a = re.sub(r"\b(APT|APARTMENT|UNIT|STE|SUITE)\b\.?\s*\S+|#\s*\S+", " ", a)
    a = re.sub(r"\bBLDG\b\.?\s*([A-Z0-9-]{1,3}\b)?", " ", a).strip()  # '1535 CHERBONEAU PL BLDG B #22'
    a = re.sub(r"\s\d{5}-\d{4}$", "", a)  # ZIP+4, e.g. 48221-1234
    a = re.sub(r"^(\d+)\s+\d+/\d+\b", r"\1", a)        # fraction '123 1/2 Main' -> 123
    a = re.sub(r"^(\d+)[A-Z]\b", r"\1", a)                # letter '100A Main' -> 100
    tokens = _tokens(a)
    if not tokens or not tokens[0].isdigit():
        return None, None, None, None
    street = tokens[1:]
    # '17189 Wisconsin St Detroit MI 48221': drop trailing city/state/ZIP, keep at least one street word.
    while len(street) > 1 and (street[-1] in CITY_STATE or re.fullmatch(r"\d{5}", street[-1])):
        street.pop()
    if not street:
        return int(tokens[0]), None, None, None
    prefix, name, typ = split_street(street)
    return int(tokens[0]), prefix, (name or None), typ


UNIT_RE = re.compile(r"(?:\b(?:APT|APARTMENT|UNIT|STE|SUITE)\b\.?\s*#?|#)\s*([A-Z0-9]+(?:[/-][A-Z0-9]+)*)")


def parse_unit(text: str | None) -> str | None:
    """'4535 Cadieux Rd, Apt 46' -> '46'; '4535 CADIEUX UNIT 38/206' -> '38/206'; '16233 Joy Rd, #B' -> 'B'."""
    m = UNIT_RE.search((text or "").upper())
    return m.group(1) if m else None


def _unit_aliases(unit: str) -> set[str]:
    """'48/216' -> {'48', '216'} (the city lists some units under two numbers); '046' -> {'46'}."""
    return {part.lstrip("0") or "0" for part in unit.split("/") if part}


def _unit_sort_key(unit: str) -> tuple:
    m = re.match(r"\d+", unit)
    return (int(m.group()) if m else 10**9, unit)


def parse_address(address: str) -> tuple[int | None, str | None]:
    """'17189 Wisconsin St, Detroit MI' -> (17189, 'WISCONSIN')."""
    number, _, name, _ = parse_street_input(address)
    return number, name


def _record_parts(rec: dict) -> tuple[str | None, str, str | None]:
    """City row -> (direction, name, type), preferring the structured street_prefix/street_type fields."""
    p = DIR_CANON.get((rec.get("street_prefix") or "").upper().strip(". "))
    t = TYPE_CANON.get((rec.get("street_type") or "").upper().strip(". "))
    tokens = _tokens(rec.get("street_name"))
    if t:  # type given separately: don't take a type word off the name ('Chandler Park' + 'Dr')
        prefix = None
        if len(tokens) > 1 and tokens[0] in DIR_CANON and not p:
            prefix = DIR_CANON[tokens.pop(0)]
        name, typ = " ".join(_numberize(tokens)), None
    else:
        prefix, name, typ = split_street(tokens)
    return p or prefix, name, t or typ


def _same_street(want: tuple, rec: dict) -> bool:
    """Name must match. Direction and type must match when BOTH sides have one (Park Ave != Park St)."""
    w_prefix, w_name, w_type = want
    r_prefix, r_name, r_type = _record_parts(rec)
    return (r_name == w_name
            and (w_prefix is None or r_prefix is None or w_prefix == r_prefix)
            and (w_type is None or r_type is None or w_type == r_type))


def _days_left(cert: dict, today: dt.date) -> int | None:
    """Days until expiry from expired_date (authoritative); num_days_until_expired only as a fallback."""
    value = cert.get("expired_date")
    try:
        if isinstance(value, (int, float)):
            return (dt.datetime.fromtimestamp(value / 1000, tz=DETROIT).date() - today).days
        if value:
            return (dt.date.fromisoformat(str(value)[:10]) - today).days
    except (ValueError, OSError):
        pass
    return cert.get("num_days_until_expired")


def _query(layer: str, number: int, street: str, fields: str) -> list[dict]:
    first = street.split()[0]
    words = {first} | ({WORD_FOR[first]} if first in WORD_FOR else set())  # '7' -> also 'SEVEN'
    # Word at the start of street_name, or later in it ('W. 10 Mile'). Exact matching happens in Python.
    like = " OR ".join(f"UPPER(street_name) LIKE '{w}%' OR UPPER(street_name) LIKE '% {w}%'" for w in sorted(words))
    r = requests.get(
        f"{layer}/query",
        params={
            "where": f"street_number = {number} AND ({like})",
            "outFields": fields,
            "f": "json",
        },
        timeout=20,
    )
    r.raise_for_status()
    data = r.json()
    if "error" in data:
        raise RuntimeError(data["error"])
    return [f["attributes"] for f in data.get("features", [])]


def _last_updated(layer: str) -> str | None:
    try:
        info = requests.get(layer, params={"f": "json"}, timeout=20).json()
        ms = info.get("editingInfo", {}).get("lastEditDate")
        return dt.datetime.fromtimestamp(ms / 1000, tz=DETROIT).strftime("%Y-%m-%d %H:%M %Z") if ms else None
    except Exception:
        return None


def lookup_rental(address: str) -> dict:
    """Check the City of Detroit's live rental lists for one address.

    status: "certified" | "expiring" (<60 days) | "expired" | "registered_only" | "not_found" | "multi_unit" | "error"
    """
    result: dict = {"input": address, "sources": [CERT_PAGE, REG_PAGE]}
    if re.match(r"^\s*\d+\s*-\s*\d+", address or ""):  # '100-110 Main St' could be any of 11 homes
        result.update(status="error", detail="Could not read a single address: that looks like a range of house "
                                              "numbers. Enter your own home's address, like '17189 Wisconsin St'.")
        return result
    number, prefix, street, typ = parse_street_input(address)
    if number is None or street is None:
        result.update(status="error", detail="Could not read a street number and name. Try '17189 Wisconsin St'.")
        return result
    try:
        certs = _query(CERT_LAYER, number, street,
                       "address,street_prefix,street_name,street_type,issued_date,expired_date,num_days_until_expired,"
                       "neighborhood,council_district,record_id,parcel_id")
        regs = _query(REG_LAYER, number, street,
                      "address,street_prefix,street_name,street_type,issued_date,registration_type,neighborhood,"
                      "council_district,record_id,parcel_id")
    except Exception as exc:  # network / ArcGIS error: keep going without city data
        result.update(status="error", detail=f"City data lookup failed: {exc}")
        return result

    # The query is broad ('GRAND%' also hits Grand River, E Grand Blvd, W Grand St...).
    # Only exact street matches decide the status; the rest are reported as near misses.
    want = (prefix, street, typ)
    exact = lambda rows: [r for r in rows if _same_street(want, r)]
    near = sorted({r.get("address") for r in certs + regs if r.get("address")}
                  - {r.get("address") for r in exact(certs) + exact(regs)})
    certs, regs = exact(certs), exact(regs)
    identities = {_record_parts(r) for r in certs + regs}
    clash = lambda a, b: (a[0] and b[0] and a[0] != b[0]) or (a[2] and b[2] and a[2] != b[2])
    if any(clash(a, b) for a in identities for b in identities):  # '35 Park' typed, city has 35 Park St AND 35 Park Ave: never pick one
        near = sorted({r.get("address") for r in certs + regs if r.get("address")} | set(near))
        certs, regs = [], []
        result["ambiguous"] = True
    # Certificates are per unit. With a unit typed, only that unit's records count (unit-less records only
    # when the city lists no units here). Without one, a building with several units gets no verdict.
    unit = parse_unit(address)
    record_units = {u for r in certs + regs if (u := parse_unit(r.get("address")))}
    if unit:
        result["matched_unit"] = unit
        if record_units:
            mine = lambda r: (u := parse_unit(r.get("address"))) and _unit_aliases(u) & _unit_aliases(unit)
            certs, regs = [c for c in certs if mine(c)], [r for r in regs if mine(r)]
    elif len(record_units) > 1:
        units = sorted(record_units, key=_unit_sort_key)
        example = f"{address.split(',')[0].strip()} Apt {units[0].split('/')[0]}"
        result.update(status="multi_unit", units=units, certificates=[], expired_certificates=[], registrations=[],
                      matched_street=" ".join(x for x in (prefix, street, typ) if x),
                      detail=f"This building has {len(units)} units with separate city records. "
                             f"Add your unit number, like '{example}'.",
                      cert_data_updated=_last_updated(CERT_LAYER), reg_data_updated=_last_updated(REG_LAYER))
        return result
    today = _today()
    valid = [c for c in certs if (_days_left(c, today) is None or _days_left(c, today) >= 0)]
    expired = [c for c in certs if c not in valid]
    if near:
        result["other_streets_same_number"] = near
    result.update(
        matched_street=" ".join(x for x in (prefix, street, typ) if x),
        certificates=valid,
        expired_certificates=expired,
        registrations=regs,
        cert_data_updated=_last_updated(CERT_LAYER),
        reg_data_updated=_last_updated(REG_LAYER),
    )
    if valid:
        days = min(d if (d := _days_left(c, today)) is not None else 9999 for c in valid)
        result["status"] = "expiring" if days < 60 else "certified"
    elif expired:
        result["status"] = "expired"
    elif regs:
        result["status"] = "registered_only"
    else:
        result["status"] = "not_found"
    return result


# ---------------------------------------------------------------- 1b. Property facts (owner, blight)

def _arcgis(layer: str, where: str, fields: str, timeout: float = PROPERTY_TIMEOUT, **extra) -> list[dict]:
    r = requests.get(f"{layer}/query", params={"where": where, "outFields": fields, "f": "json", **extra},
                     timeout=timeout)
    r.raise_for_status()
    data = r.json()
    if "error" in data:
        raise RuntimeError(data["error"])
    return [f["attributes"] for f in data.get("features", [])]


def _sql(value: str) -> str:
    return str(value).replace("'", "''")


def _owner_portfolio(owner: str) -> dict:
    """How many Detroit parcels this taxpayer owns, and how many are registered / certified today."""
    parcels = [r["parcel_id"] for r in _arcgis(PARCEL_LAYER, f"taxpayer_1 = '{_sql(owner)}'", "parcel_id",
                                               resultRecordCount=200) if r.get("parcel_id")]
    registered = certified = 0
    today = _today().isoformat()
    for i in range(0, len(parcels), 100):
        ids = ",".join(f"'{_sql(p)}'" for p in parcels[i:i + 100])
        for row in _arcgis(COMPLIANCE_VIEW, f"parcel_id IN ({ids})",
                           "parcel_id,current_reg_record,current_cofc_expired_date"):
            registered += bool(row.get("current_reg_record"))
            certified += bool(row.get("current_cofc_expired_date")) and str(row["current_cofc_expired_date"])[:10] >= today
    return {"owner_property_count": len(parcels), "owner_property_count_capped": len(parcels) >= 200,
            "owner_registered_count": registered, "owner_certified_count": certified}


def _blight(parcel_id: str) -> dict:
    """Blight tickets on this parcel. Owner-name fields are never requested (privacy)."""
    for attempt in (1, 2):  # the city's ticket service is slow at times: 15s, one retry
        try:
            rows = _arcgis(BLIGHT_LAYER, f"parcel_id = '{_sql(parcel_id)}'",
                           "ticket_number,ticket_issued_date,ordinance_description,amt_fine,amt_balance_due,"
                           "payment_status", timeout=15)
            break
        except requests.exceptions.Timeout:
            if attempt == 2:
                raise
    rows.sort(key=lambda r: str(r.get("ticket_issued_date") or ""), reverse=True)
    cutoff = (_today() - dt.timedelta(days=5 * 365)).isoformat()
    shown = [r for r in rows if str(r.get("ticket_issued_date") or "")[:10] >= cutoff or (r.get("amt_balance_due") or 0) > 0]
    return {
        "blight_total": len(rows),
        "blight_open": sum(1 for r in rows if (r.get("amt_balance_due") or 0) > 0),
        "blight_tickets": [{
            "ticket": r.get("ticket_number"), "violation": r.get("ordinance_description"),
            "issued": str(r.get("ticket_issued_date") or "")[:10], "status": r.get("payment_status"),
            "fine": r.get("amt_fine"), "amount_due": r.get("amt_balance_due"),
        } for r in shown[:5]],
    }


def lookup_property(lookup: dict) -> dict:
    """Owner, the owner's other Detroit rentals, and blight tickets for the parcel behind a lookup_rental() result.

    Best effort: every city call has a short timeout; a failed part comes back as None with a note, never an error.
    """
    out: dict = {"status": "not_found", "parcel_id": None, "owner": None, "owner_property_count": None,
                 "owner_registered_count": None, "owner_certified_count": None, "blight_open": None,
                 "blight_tickets": [], "violations_open": None, "violations": [],
                 "sources": [PARCEL_LAYER, COMPLIANCE_VIEW, BLIGHT_LAYER], "notes": []}
    rows = (lookup.get("certificates") or []) + (lookup.get("expired_certificates") or []) + (lookup.get("registrations") or [])
    parcel_id = next((r.get("parcel_id") for r in rows if r.get("parcel_id")), None)
    try:
        if parcel_id is None:  # not on the rental lists: find the parcel by street number + name
            number, _, street, _ = parse_street_input(lookup.get("input", ""))
            if number is None or not street:
                return out
            hits = _arcgis(PARCEL_LAYER, f"street_number = '{number}' AND street_name LIKE '{_sql(street.split()[0])}%'",
                           "parcel_id,street_prefix,street_name")
            _, want_prefix, _, _ = parse_street_input(lookup.get("input", ""))
            hits = [h for h in hits if street_key(h.get("street_name", "")) == street
                    and (want_prefix is None or not h.get("street_prefix")
                         or DIR_CANON.get(str(h["street_prefix"]).upper().strip(". ")) == want_prefix)]
            if len(hits) != 1:
                return out
            parcel_id = hits[0]["parcel_id"]
        out["parcel_id"] = parcel_id
        parcel = _arcgis(PARCEL_LAYER, f"parcel_id = '{_sql(parcel_id)}'",
                         "taxpayer_1,taxpayer_city,taxpayer_state,sale_date,amt_sale_price,year_built")
    except Exception as exc:
        out.update(status="error", detail=f"Parcel lookup failed: {exc}")
        return out
    if not parcel:
        return out
    p = parcel[0]
    owner = (p.get("taxpayer_1") or "").strip() or None
    out.update(status="ok", owner=owner, owner_city=p.get("taxpayer_city"), owner_state=p.get("taxpayer_state"),
               owner_out_of_state=bool(p.get("taxpayer_state")) and p.get("taxpayer_state") != "MI",
               sale_date=p.get("sale_date"), sale_price=p.get("amt_sale_price"), year_built=p.get("year_built"))
    with ThreadPoolExecutor(2) as pool:
        jobs = {"blight tickets": pool.submit(_blight, parcel_id)}
        if owner:
            jobs["owner's other properties"] = pool.submit(_owner_portfolio, owner)
        for name, job in jobs.items():
            try:
                out.update(job.result())
            except Exception as exc:  # timeout or city API error: say so, keep going
                out["notes"].append(f"Could not load {name} from city data ({type(exc).__name__}).")
    out["notes"].append("Code-violation history is not included: the city's inspections dataset has not been "
                        "updated since 2024.")
    return out


STATUS_TEXT = {
    "certified": "✅ Has an active City of Detroit Certificate of Compliance",
    "expiring": "⚠️ Certificate of Compliance expires within 60 days",
    "registered_only": "❌ Registered as a rental, but NO active Certificate of Compliance",
    "not_found": "❌ Not found on the city's rental lists (no registration, no certificate)",
    "expired": "❌ Certificate of Compliance EXPIRED (no active certificate)",
    "multi_unit": "❓ Several units here have separate city records: add your unit number",
    "error": "❓ Could not check city data",
}


# ---------------------------------------------------------------- 2. Tavily tools

TOOLS = [
    {
        "name": "tavily_search",
        "description": (
            "Search the live web for current facts. Use include_domains=['detroitmi.gov'] for official "
            "City of Detroit rules, or local news domains for recent changes and enforcement news."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Focused search query (concise)."},
                "time_range": {"type": "string", "enum": ["day", "week", "month", "year"]},
                "include_domains": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["query"],
        },
    },
    {
        "name": "tavily_extract",
        "description": "Read the full text of specific URLs (e.g. official detroitmi.gov pages found by search).",
        "input_schema": {
            "type": "object",
            "properties": {"urls": {"type": "array", "items": {"type": "string"}, "description": "Up to 3 URLs."}},
            "required": ["urls"],
        },
    },
]


def run_tool(client: TavilyClient, name: str, args: dict) -> dict:
    """Execute one Tavily call. Results are trimmed to keep Claude's context small."""
    if name == "tavily_search":
        kwargs: dict = {"query": args["query"], "search_depth": "advanced", "max_results": 5, "timeout": 30,
                        "exclude_domains": EXCLUDE_DOMAINS}
        if args.get("time_range"):
            kwargs["time_range"] = args["time_range"]
        if args.get("include_domains"):
            kwargs["include_domains"] = args["include_domains"]
        res = client.search(**kwargs)
        return {"results": [
            {"url": r.get("url"), "title": r.get("title"), "content": (r.get("content") or "")[:1500]}
            for r in res.get("results", [])
        ]}
    if name == "tavily_extract":
        urls = args["urls"]
        urls = [urls] if isinstance(urls, str) else urls[:3]
        res = client.extract(urls=urls, timeout=30)
        return {
            "results": [{"url": r.get("url"), "content": (r.get("raw_content") or "")[:7000]}
                        for r in res.get("results", [])],
            "failed": [f.get("url") for f in res.get("failed_results", [])],
        }
    return {"error": f"Unknown tool: {name}"}


def explain(exc: Exception) -> str | None:
    """Turn common key/credit errors into one plain line (from the starter)."""
    if isinstance(exc, anthropic.AuthenticationError):
        return "Claude rejected ANTHROPIC_API_KEY. Copy it again from https://console.anthropic.com/ into .env."
    if isinstance(exc, anthropic.NotFoundError):
        return "Claude does not know that model ID. Try --model claude-sonnet-5-5."
    if isinstance(exc, anthropic.APIStatusError) and "credit balance" in str(exc).lower():
        return "This Claude API account has no credits yet."
    if isinstance(exc, (tavily.errors.InvalidAPIKeyError, tavily.errors.MissingAPIKeyError)):
        return "Tavily rejected TAVILY_API_KEY. Copy it again from https://app.tavily.com/ into .env."
    if isinstance(exc, tavily.errors.UsageLimitExceededError):
        return "This Tavily key is out of credits."
    return None


# ---------------------------------------------------------------- 3. Claude

SYSTEM = """Today is {today}. You are Detroit Rental Check. You help a Detroit RENTER understand whether \
their rental has a City of Detroit Certificate of Compliance (issued by BSEED after a rental inspection) \
and what they can do about it.

You are given the result of a live lookup in the City of Detroit's open data (rental registrations and \
active certificates). Then use the tools to confirm the CURRENT rules from the web:
- what a missing certificate means for paying rent and for evictions in Detroit
- whether the city's rent escrow program is operating now, and how a tenant uses it
- how a tenant files a complaint / requests an inspection with the City
- free tenant legal help in Detroit
Search detroitmi.gov first (include_domains=["detroitmi.gov"]), then local news ({news}) for recent \
changes. Read the key official page(s) with tavily_extract before relying on them. Be efficient: \
about 3-5 searches and 1-2 extracts, then answer.

Rules:
- Cite a source URL inline for every factual claim. Only use URLs, phone numbers and organization names \
that appear in the lookup or tool results. Never invent them.
- If sources disagree or look out of date, say so plainly.
- Cite only government, court, legal-aid, tenant-organization and news sources. Never cite landlord or \
property-management company sites.
- Rent escrow: never tell the renter to stop paying or withhold rent. Mention the city's rent escrow program \
only as "confirm its current status before relying on it", with the source and that source's date. If sources \
conflict, or none confirms the program is operating today, say so explicitly under "Watch out".
- Unless the renter's situation (if given below) calls for a different first step, keep the next steps in this \
order, skipping one only if the status makes it irrelevant: (1) file a complaint / request an \
inspection with the City, (2) get free legal help (first if the renter mentions an eviction notice or court \
date), (3) rent escrow, with the caveat above.
- A "not found" lookup is not final proof: address formats differ and data can lag. Say that.
- If the lookup lists other_streets_same_number, mention them once in case the renter meant one of those \
streets, but base the status only on the exact match.
- Write for a stressed renter: short sentences, plain words, no legal jargon. This is not legal advice.
- Property facts (owner, the owner's other properties, blight tickets) come from City of Detroit data in the \
lookup: use them where they help the renter, cite the dataset URL given in property.sources, and do not \
speculate about the owner beyond those facts. If a part could not be loaded, say it is unknown.
- If the renter described their situation, tailor the steps to it.

Answer in this exact markdown structure:
## What this means for you
(2-4 sentences specific to this address's status)
## Your next 3 steps
1. ... (each step: what to do + link or phone, with source)
## Watch out
(1-3 bullets: caveats, conflicting/stale info, retaliation protections if relevant)
## Draft message
(a short message the renter can copy: to the landlord, or a complaint to the City, whichever fits the status \
and situation best; plain and polite, no legal threats, with [brackets] for details the renter must fill in)
## Sources
(bulleted list of every URL you used)"""


SITUATION_RULE = """

The renter's situation is: {situation}
Your FIRST search must target this situation in Detroit. Examples: no heat or repairs -> Detroit/Michigan heat \
requirements, no-heat emergency complaint, BSEED property maintenance complaint; eviction notice -> 36th District \
Court, Right to Counsel, eviction defense; a rent question -> rent escrow status and rent withholding rules. \
Step 1 of "Your next 3 steps" must address this situation directly."""


def check_rental(
    address: str,
    *,
    model: str = DEFAULT_MODEL,
    max_turns: int = 8,
    on_event: EventFn = _noop,
    situation: str = "",
) -> dict:
    """Full pipeline: city lookup -> property facts -> Claude-driven Tavily research -> cited answer.

    situation: optional free text from the renter (e.g. "eviction notice", "no heat").
    """
    started = time.time()

    on_event("City data", f"Checking Detroit's live rental lists for '{address}'")
    lookup = lookup_rental(address)
    on_event("City data", STATUS_TEXT[lookup["status"]])
    if lookup["status"] == "multi_unit":  # no verdict without a unit: ask, don't research
        on_event("Done", "Unit number needed")
        return {"lookup": lookup, "property": {"status": "not_found"}, "situation": situation,
                "status_text": STATUS_TEXT["multi_unit"], "answer": lookup["detail"], "tool_calls": 0,
                "seconds": round(time.time() - started, 1), "model": model}
    on_event("Property data", "Looking up the owner, their other Detroit properties and blight tickets")
    prop = lookup_property(lookup)
    if prop["status"] == "ok":
        on_event("Property data", f"Owner on city records: {prop.get('owner') or 'unknown'}"
                 + (f" · owns {prop['owner_property_count']} Detroit parcels" if prop.get("owner_property_count") else "")
                 + (f" · {prop['blight_open']} unpaid blight tickets" if prop.get("blight_open") is not None else ""))
    else:
        on_event("Property data", "No parcel record found for this address")

    client = Anthropic(timeout=90.0, max_retries=1)  # fail fast in a live demo, not after 10 min
    tav = TavilyClient()
    system = SYSTEM.format(today=_today().isoformat(), news=", ".join(LOCAL_NEWS))
    if situation.strip():
        system += SITUATION_RULE.format(situation=situation.strip()[:300])
    messages: list = [{
        "role": "user",
        "content": (
            f"Renter's address: {address}\n\n"
            f"City of Detroit open-data lookup (live):\n{json.dumps(lookup, indent=2, default=str)}\n\n"
            f"Status summary: {STATUS_TEXT[lookup['status']]}\n\n"
            f"City of Detroit property facts (live):\n{json.dumps(prop, indent=2, default=str)}\n\n"
            f"Renter's situation: {situation.strip() or '(not given)'}"
        ),
    }]

    tool_calls = 0
    answer = ""
    for turn in range(max_turns):
        use_tools = turn < max_turns - 1
        on_event("Claude", "Reasoning about what to look up next" if use_tools else "Writing the answer")
        response = client.messages.create(
            model=model,
            max_tokens=4000,
            system=system,
            messages=messages,
            **({"tools": TOOLS} if use_tools else {}),
        )
        messages.append({"role": "assistant", "content": response.content})
        tool_uses = [b for b in response.content if b.type == "tool_use"]
        if not tool_uses:
            answer = "\n".join(b.text for b in response.content if b.type == "text").strip()
            if response.stop_reason == "max_tokens":
                answer += "\n\n_(Answer was cut off at the length limit. Run again or check the sources above.)_"
            break

        results = []
        for block in tool_uses:
            tool_calls += 1
            if block.name == "tavily_search":
                doms = block.input.get("include_domains")
                on_event("Tavily search", block.input.get("query", "") + (f"  [{', '.join(doms)}]" if doms else ""))
            else:
                on_event("Tavily extract", ", ".join(block.input.get("urls", []) if isinstance(block.input.get("urls"), list) else [str(block.input.get("urls"))]))
            try:
                out = run_tool(tav, block.name, block.input)
            except Exception as exc:
                if explain(exc):
                    raise
                out = {"error": str(exc)}
            results.append({"type": "tool_result", "tool_use_id": block.id, "content": json.dumps(out)})
        messages.append({"role": "user", "content": results})

    on_event("Done", f"{tool_calls} Tavily calls · {time.time() - started:.0f}s · {model}")
    return {
        "lookup": lookup,
        "property": prop,
        "situation": situation,
        "status_text": STATUS_TEXT[lookup["status"]],
        "answer": answer,
        "tool_calls": tool_calls,
        "seconds": round(time.time() - started, 1),
        "model": model,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Detroit Rental Check (Claude + Tavily)")
    parser.add_argument("address")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--situation", default="", help='e.g. "eviction notice" or "no heat"')
    parser.add_argument("--lookup-only", action="store_true", help="Only query city data (no API keys needed).")
    args = parser.parse_args()
    load_dotenv(find_dotenv())

    if args.lookup_only:
        lookup = lookup_rental(args.address)
        print(json.dumps({"lookup": lookup, "property": lookup_property(lookup)}, indent=2, default=str))
        return
    try:
        res = check_rental(args.address, model=args.model, situation=args.situation,
                           on_event=lambda k, d: print(f"→ {k}: {d}", file=sys.stderr))
    except Exception as exc:
        msg = explain(exc)
        if msg is None:
            raise
        sys.exit(msg)
    print(f"\n# {res['status_text']}\n\n{res['answer']}")


if __name__ == "__main__":
    main()
