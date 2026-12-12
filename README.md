# Detroit Rental Check

**Type a Detroit address. Find out in about a minute whether the landlord is legally allowed to collect rent, and what you can do about it.**

Detroit Rental Check looks up an address in the City of Detroit's live rental data, then uses Tavily to pull today's renter rules and help resources from detroitmi.gov and local news. Claude reads all of it and writes a plain-English answer: what the result means for this renter, three next steps, caveats, and a source link for every claim. Built for the Claude Detroit Build Day (Tavily x Claude), track **City Hall Decoded**.

**Try it live:** https://detroit-rental-check-bmwlk7zoi2bstyragtd9bg.streamlit.app/

**See real runs:** [not certified](docs/example-not-certified.md) · [certified](docs/example-certified.md) (live city data + 8 Tavily calls + Claude's cited answer, 48s).

## The problem in Detroit

A Detroit landlord must hold a BSEED **Certificate of Compliance** (a city safety inspection) before they can legally collect rent. Most renters have never heard of this rule.

- The City says Detroit has about **81,000 rentals and only about 14% are certified** ([CBS Detroit, Aug 2026](https://www.cbsnews.com/detroit/news/detroit-rental-compliance-plan)).
- The City's live open data today shows **13,603 active certificates** and **46,351 rental registrations** (City of Detroit open data, checked 2026-12-12).
- Tenants have sued the 36th District Court over rent and evictions processed without certificates ([BridgeDetroit](https://www.bridgedetroit.com/detroit-rental-compliance-code-efforts)).
- The rent escrow program's status is reported inconsistently across sources, and renters who organize have faced eviction notices within days ([ClickOnDetroit](https://www.clickondetroit.com/news/local/2026/11/19/detroit-renters-organized-a-tenants-union-four-days-later-they-got-eviction-notices)).

**What renters run into:**

1. They do not know the rule: no certificate means the landlord cannot legally collect rent.
2. They cannot easily check their home. The data is buried in a city map portal.
3. They do not know their options (complaint, rent escrow, legal help). The rules changed in 2025, and sources disagree on escrow.
4. So they pay for unsafe homes, lose disputes, and get evicted without using rights they have.

## Who it helps

- **Detroit renters** facing ignored repairs, rent disputes, or eviction threats.
- **Tenant organizers**, who can check every address in a building in seconds.
- **Legal aid intake**, which gets a sourced first read on a caller's address before the first conversation.

## What it does

Address in, status card out:

| Status | Meaning |
|---|---|
| ✅ Certified | Active Certificate of Compliance on the city list (expiry date shown) |
| ⚠️ Expiring | Certificate expires in under 60 days |
| ❌ Registered, not certified | On the city's rental registration list, no active certificate found |
| ❌ Not found | No match on either list (not proof of anything, see limitations) |
| ❓ Which unit? | The building has separate city records per unit and no unit was given: the app asks for it instead of guessing |

Then **who owns the home** (from City of Detroit parcel records: owner, whether they are out of state, how many other Detroit parcels they own and how many of those are certified, and blight tickets on this property), and the answer: **what it means for you**, **your next 3 steps** (each with a link or phone number), **watch out** caveats, a **draft message** the renter can copy (to the landlord or a complaint to the City), and **sources**. The renter can add their situation (for example "eviction notice" or "no heat") and the steps are tailored to it. A live log shows every city-data query and every Tavily call as it happens.

## How it works

```
Renter's address
   |
   +-- 1. City open data   lookup_rental()  -> ArcGIS: active certificates + rental registrations
   |
   +-- 1b. Property facts  lookup_property() -> ArcGIS: parcel owner, owner's other parcels + their
   |                                            certificates, blight tickets (best effort, 10s limit)
   |
   +-- 2. Claude tool-use loop  check_rental()  -> anthropic messages.create()
   |        Claude decides what it still needs and calls:
   |        +-- tavily_search   (detroitmi.gov first, then local news)
   |        +-- tavily_extract  (full text of official pages)
   |        ...repeats until it has enough...
   |
   +-- 3. Claude writes the cited answer  (status, meaning, 3 steps, caveats, sources)
   |
   +-- 4. app.py (Streamlit) shows the card + the live log of every call
```

### Where Claude and Tavily are used

| Piece | Where | What happens |
|---|---|---|
| City of Detroit data | `rental_check.py: lookup_rental()` | Queries ArcGIS open data layers `bseed_active_residential_compliance_certificates` and `bseed_rental_registrations` for the address |
| Tavily search | `rental_check.py: run_tool()` -> `TavilyClient.search()` | `tavily_search`: detroitmi.gov-scoped first, then local news domains |
| Tavily extract | `rental_check.py: run_tool()` -> `TavilyClient.extract()` | `tavily_extract`: full text of official pages, not snippets |
| Claude | `rental_check.py: check_rental()` -> `anthropic.Anthropic().messages.create()` | Tool-use loop: Claude chooses the Tavily queries, reconciles sources, writes the cited answer |
| Property facts | `rental_check.py: lookup_property()` | Parcel owner (`parcel_file_current`), the owner's other parcels joined to `bseed_building_rental_compliance_public_view`, and `blight_tickets` for the parcel. Owner names on old tickets are never requested |
| Renter's situation + draft message | `rental_check.py: check_rental(situation=...)` | The situation goes into Claude's prompt; the answer ends with a copyable `## Draft message` |
| Tests | `tests/` (pytest, `uv run pytest`) | 60 tests with mocked city data, Claude and Tavily: street matching (direction, type, spelled numbers, units), expired certificates, property facts, privacy, timeouts, time zone. Each bug fix has a test that failed before it |
| Visible proof | `app.py` live log | Shows every city query, Tavily search, Tavily extract, and Claude step |

- **Model:** `claude-sonnet-5-5` by default; switch to Opus with `--model claude-opus-5-5`.
- **Tavily skills used:** search, extract.

## Why Claude + Tavily (not just a lookup)

A lookup says "certified" or "not found." It cannot tell a renter what to do.

- **The rules changed in 2025** and the **rent escrow status shifts** and is reported differently by different sources. A static page goes stale; Tavily fetches what is current and cited.
- **Claude reconciles conflicting sources**, says so when it cannot confirm something, and tailors the steps to the status: a certified home and an uncertified one get different advice.
- **Grounded answers:** every claim links to a source the renter can open.

## Run it

Prerequisite: uv.

```bash
uv sync
cp .env.example .env        # then add ANTHROPIC_API_KEY and TAVILY_API_KEY
uv run streamlit run app.py
```

Command line:

```bash
uv run rental_check.py "17189 Wisconsin St"
uv run rental_check.py --lookup-only "17189 Wisconsin St"   # city data + property facts, no API keys needed
uv run rental_check.py --situation "eviction notice" "12772 Griggs St"
uv run pytest                                               # tests, no network or keys
```

## Discovery and how we chose this

We asked Tavily "what is hurting Detroiters right now?" across local newsrooms and detroitmi.gov, then tested which problems have live, usable data. Ideas were scored 1-5 on the judging criteria (my own judgment).

| Idea | Total /25 | Why not chosen |
|---|---|---|
| **Rental Check (renter side)** | **23** | **Chosen**: biggest current pain, in the news this month, live official data tested the same day |
| Rental Check (landlord side) | 20 | Less local impact, less original |
| Permit Pathfinder | 19 | Real pages exist, but less urgent pain |
| Winter Storm Desk | 17 | Top city page was last year's shelter dates; stale |
| Council Watch | 17 | Council in winter recess; nothing upcoming to demo |
| Property tax helper (HOPE) | 16 | Deadline of Nov 6, 2026 had passed |

Also rejected: water shutoffs (main help program closed to new applicants) and a generic "who do I call" tool (hard to make sharp). Full notes in [PRD.md](PRD.md).

## Limitations and responsible use

- **Owner facts are tax records.** The owner shown is the taxpayer on the City's parcel file; it can be an LLC or a management company. Blight tickets load best-effort (the City's ticket service is sometimes slow; then they show as unknown). Code-violation history is not shown: the City's inspections dataset has not been updated since 2024.
- **Not legal advice.** This is a starting point; contact legal aid or BSEED to act on it.
- **"Not found" is not proof** a home is uncertified. Address formats differ between datasets.
- **Certificates are per unit.** Type your unit ("Apt 23", "#23", "Unit 23") for apartment buildings; only that unit's records count. A house-number range ("100-110 Main") is not guessed: the app asks for one address. Rare city address formats with two house numbers (e.g. "522 534 Watson") can miss.
- **Data lag:** city data updates on its own schedule; the app shows the dataset's last-updated time.
- **Matching is by street number plus exact street name** (direction and suffix ignored, so "W. Grand Blvd" = "Grand"). A home with the same number on a similar street (e.g. 35 Grand River Ave vs 35 W Grand Blvd) is listed as a near miss, never counted as a match. Number words and digits are treated alike ("Seven Mile" = "7 Mile", "Second" = "2nd"), because the city data uses both. Unit numbers and unusual spellings can still miss; the app shows the matched address it used.
- Rent escrow status is contested across sources; Claude is instructed to say so rather than pick silently.

## Credits

Built on the [Tavily hackathon starter](https://github.com/lakshyaag-tavily/tavily-hackathon-starter) (tool loop pattern) and City of Detroit open data. Built at Claude Community x Tavily Build Day, Detroit, Dec 12 2026.
