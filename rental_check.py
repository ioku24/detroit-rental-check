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
from typing import Callable

import anthropic
import requests
import tavily.errors
from anthropic import Anthropic
from dotenv import find_dotenv, load_dotenv
from tavily import TavilyClient

DEFAULT_MODEL = "claude-sonnet-5-5"  # switch: --model claude-opus-5-5

# City of Detroit open data (BSEED), ArcGIS feature layers.
ARCGIS = "https://services2.arcgis.com/qvkbeam7Wirps6zC/arcgis/rest/services"
CERT_LAYER = f"{ARCGIS}/bseed_active_residential_compliance_certificates/FeatureServer/0"
REG_LAYER = f"{ARCGIS}/bseed_rental_registrations/FeatureServer/0"
CERT_PAGE = "https://data.detroitmi.gov/datasets/detroitmi::active-residential-certificates-of-compliance/about"
REG_PAGE = "https://data.detroitmi.gov/datasets/detroitmi::rental-registrations/about"

DIR_CANON = {"N": "N", "NORTH": "N", "S": "S", "SOUTH": "S", "E": "E", "EAST": "E", "W": "W", "WEST": "W"}
LOCAL_NEWS = [
    "bridgedetroit.com", "outliermedia.org", "freep.com", "detroitnews.com",
    "cbsnews.com", "clickondetroit.com", "planetdetroit.org", "michiganlegalhelp.org",
]

EventFn = Callable[[str, str], None]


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


# City data mixes "Seven Mile" / "7 Mile", "Second" / "2nd": compare in digit form.
NUM_WORDS = {
    "ONE": "1", "TWO": "2", "THREE": "3", "FOUR": "4", "FIVE": "5", "SIX": "6", "SEVEN": "7",
    "EIGHT": "8", "NINE": "9", "TEN": "10", "ELEVEN": "11", "TWELVE": "12",
    "FIRST": "1ST", "SECOND": "2ND", "THIRD": "3RD", "FOURTH": "4TH", "FIFTH": "5TH", "SIXTH": "6TH",
    "SEVENTH": "7TH", "EIGHTH": "8TH", "NINTH": "9TH", "TENTH": "10TH", "ELEVENTH": "11TH", "TWELFTH": "12TH",
}
WORD_FOR = {v: k for k, v in NUM_WORDS.items()}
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
    return prefix, " ".join(NUM_WORDS.get(t, t) for t in tokens), typ


def street_key(name: str) -> str:
    """Street name without direction/type, numbers in digit form: 'W. Grand Blvd' -> 'GRAND'."""
    return split_street(_tokens(name))[1]


def parse_street_input(address: str) -> tuple[int | None, str | None, str | None, str | None]:
    """'100-110 W Grand Blvd Apt 2, Detroit MI' -> (100, 'W', 'GRAND', 'BLVD')."""
    a = address.upper().split(",")[0]
    a = re.sub(r"\b(APT|UNIT|STE|SUITE)\b\.?\s*\S+|#\s*\S+", " ", a).strip()
    a = re.sub(r"^(\d+)\s*-\s*\d+[A-Z]?\b", r"\1", a)  # range '100-110 Main' -> 100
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


def parse_address(address: str) -> tuple[int | None, str | None]:
    """'17189 Wisconsin St, Detroit MI' -> (17189, 'WISCONSIN')."""
    number, _, name, _ = parse_street_input(address)
    return number, name


def _record_parts(rec: dict) -> tuple[str | None, str, str | None]:
    """City row -> (direction, name, type), preferring the structured street_prefix/street_type fields."""
    prefix, name, typ = split_street(_tokens(rec.get("street_name")))
    p = DIR_CANON.get((rec.get("street_prefix") or "").upper().strip(". "))
    t = TYPE_CANON.get((rec.get("street_type") or "").upper().strip(". "))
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
            return (dt.datetime.fromtimestamp(value / 1000).date() - today).days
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
        return dt.datetime.fromtimestamp(ms / 1000).strftime("%Y-%m-%d %H:%M") if ms else None
    except Exception:
        return None


def lookup_rental(address: str) -> dict:
    """Check the City of Detroit's live rental lists for one address.

    status: "certified" | "expiring" (<60 days) | "expired" | "registered_only" | "not_found" | "error"
    """
    number, prefix, street, typ = parse_street_input(address)
    result: dict = {"input": address, "sources": [CERT_PAGE, REG_PAGE]}
    if number is None or street is None:
        result.update(status="error", detail="Could not read a street number and name. Try '17189 Wisconsin St'.")
        return result
    try:
        certs = _query(CERT_LAYER, number, street,
                       "address,street_prefix,street_name,street_type,issued_date,expired_date,num_days_until_expired,"
                       "neighborhood,council_district,record_id")
        regs = _query(REG_LAYER, number, street,
                      "address,street_prefix,street_name,street_type,issued_date,registration_type,neighborhood,"
                      "council_district,record_id")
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
    today = dt.date.today()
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


STATUS_TEXT = {
    "certified": "✅ Has an active City of Detroit Certificate of Compliance",
    "expiring": "⚠️ Certificate of Compliance expires within 60 days",
    "registered_only": "❌ Registered as a rental, but NO active Certificate of Compliance",
    "not_found": "❌ Not found on the city's rental lists (no registration, no certificate)",
    "expired": "❌ Certificate of Compliance EXPIRED (no active certificate)",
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
        kwargs: dict = {"query": args["query"], "search_depth": "advanced", "max_results": 5, "timeout": 30}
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
- If sources disagree or look out of date (e.g. escrow program launch), say so plainly.
- A "not found" lookup is not final proof: address formats differ and data can lag. Say that.
- If the lookup lists other_streets_same_number, mention them once in case the renter meant one of those \
streets, but base the status only on the exact match.
- Write for a stressed renter: short sentences, plain words, no legal jargon. This is not legal advice.

Answer in this exact markdown structure:
## What this means for you
(2-4 sentences specific to this address's status)
## Your next 3 steps
1. ... (each step: what to do + link or phone, with source)
## Watch out
(1-3 bullets: caveats, conflicting/stale info, retaliation protections if relevant)
## Sources
(bulleted list of every URL you used)"""


def check_rental(
    address: str,
    *,
    model: str = DEFAULT_MODEL,
    max_turns: int = 8,
    on_event: EventFn = _noop,
) -> dict:
    """Full pipeline: city lookup -> Claude-driven Tavily research -> cited answer."""
    started = time.time()

    on_event("City data", f"Checking Detroit's live rental lists for '{address}'")
    lookup = lookup_rental(address)
    on_event("City data", STATUS_TEXT[lookup["status"]])

    client = Anthropic(timeout=90.0, max_retries=1)  # fail fast in a live demo, not after 10 min
    tav = TavilyClient()
    system = SYSTEM.format(today=dt.date.today().isoformat(), news=", ".join(LOCAL_NEWS))
    messages: list = [{
        "role": "user",
        "content": (
            f"Renter's address: {address}\n\n"
            f"City of Detroit open-data lookup (live):\n{json.dumps(lookup, indent=2, default=str)}\n\n"
            f"Status summary: {STATUS_TEXT[lookup['status']]}"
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
    parser.add_argument("--lookup-only", action="store_true", help="Only query city data (no API keys needed).")
    args = parser.parse_args()
    load_dotenv(find_dotenv())

    if args.lookup_only:
        print(json.dumps(lookup_rental(args.address), indent=2, default=str))
        return
    try:
        res = check_rental(args.address, model=args.model,
                           on_event=lambda k, d: print(f"→ {k}: {d}", file=sys.stderr))
    except Exception as exc:
        msg = explain(exc)
        if msg is None:
            raise
        sys.exit(msg)
    print(f"\n# {res['status_text']}\n\n{res['answer']}")


if __name__ == "__main__":
    main()
