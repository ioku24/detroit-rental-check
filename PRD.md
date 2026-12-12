# PRD — Detroit Rental Check
Claude Detroit Build Day (Tavily x Claude) · Solo · Due 3:00 PM ET, Sat 2026-12-12

## 0. In one paragraph
Detroit law says a landlord must pass a city safety inspection (a "Certificate of Compliance") before they can legally collect rent. Only about 1 in 6 Detroit rentals has one. Most renters don't know this rule exists, can't easily check their home, and don't know what to do about it. **Detroit Rental Check**: a renter types their address → the app checks the city's live list of approved rentals → Tavily pulls today's renter rules and help resources from the web → Claude explains, in plain English, what the result means for this renter and their next 3 steps, with sources.

---

## 1. What the event requires (from brief, slide photos, kickoff transcript)
| Requirement | Source |
|---|---|
| Use BOTH Claude and Tavily, with visible proof | brief, kickoff ("you have to show proof") |
| Public GitHub repo (private = no prize) | brief, slide, kickoff (said 3x) |
| Demo video ≤ 2 min, open to anyone with link; judge samples frames + transcribes audio | slide, kickoff |
| Judge = Claude, 5 criteria × 1–5: Local impact (**breaks ties**), It works, Real Claude+Tavily, Originality, Usefulness | slide, kickoff |
| Form: team+emails, LinkedIn, track, **Tavily skills used**, repo URL, 2–3 sentences, video, OK to share | slide |
| Method: plan mode → PRD → build in phases, test each → CLAUDE.md file map | Tavily DevRel talk (kickoff) |
| Tavily's strengths to show: grounded sources on every claim, visible tool calls | Tavily DevRel talk |
| Starter repo: `lakshyaag-tavily/tavily-hackathon-starter` — `quickstart/claude.py` has a working Claude+Tavily tool loop; IDEAS.md: "best projects stack two or three Tavily skills" | repo (read this session) |

## 2. Discovery — what we searched and found
Method: asked Tavily "what is hurting Detroiters right now?" across local newsrooms (BridgeDetroit, Outlier Media, Planet Detroit, Free Press, Detroit News, CBS Detroit, ClickOnDetroit) and detroitmi.gov, then checked whether each problem has live, usable data.

| Problem found | Evidence | Usable today? |
|---|---|---|
| **Renters in uninspected homes** | ~81k rentals, ~14% certified; city plan to reach 25% in a year (CBS Detroit, Aug 2026). Tenants' suit vs 36th District Court over rent/evictions without certificates (BridgeDetroit). Nov 2026: renters organize a union, get eviction notices 4 days later (ClickOnDetroit). | **Yes** — city list is live (tested below) |
| Property tax relief (HOPE) | Deadline Nov 6, 2026; application now closed | No — deadline passed |
| City Council / public meetings | Council in winter recess from Nov 25 | No — nothing upcoming to demo |
| Winter storm / warming centers | Top city page was last year's shelter dates | Risky — stale pages |
| Water shutoffs | 10,431 shutoffs last year; Lifeline H2O closed to new applicants | Weak — main help program closed |
| City "who do I call" | Ombudsman found ~2,400 online complaints never opened | Generic — hard to make sharp |
| Building permits | Official BSEED + Historic District Commission pages exist | Yes, but less urgent pain |

**Data check (run this session, not assumed):** City dataset "Active Residential Certificates of Compliance" (ArcGIS FeatureServer, `services2.arcgis.com/qvkbeam7Wirps6zC/.../bseed_active_residential_compliance_certificates/FeatureServer/0`)
- Last updated **2026-12-12 04:26** (today) · **13,603** active certificates
- Fields: address, issued_date, expired_date, num_days_until_expired, neighborhood, council_district, zip, parcel_id, lat/long
- Address lookup works: `17189 Wisconsin St` → found (Bagley, expires 2029-05-19); `99999 Fake` → no match (check can fail = check is real)

## 3. Ideation — options scored against the judge's 5 criteria (my judgment, 1–5)
| Idea | Local impact | Works | Claude+Tavily | Original | Useful | **Total** |
|---|---|---|---|---|---|---|
| **Rental Check (renter side)** | 5 | 5 | 4 | 4 | 5 | **23** |
| Rental Check (landlord side) | 4 | 5 | 4 | 3 | 4 | 20 |
| Permit Pathfinder | 4 | 4 | 4 | 3 | 4 | 19 |
| Winter Storm Desk | 4 | 3 | 4 | 2 | 4 | 17 |
| Council Watch | 4 | 2 | 4 | 4 | 3 | 17 |
| Property tax helper | 4 | 4 | 3 | 3 | 2 | 16 |

## 4. Decision: Detroit Rental Check (renter side) — Track: City Hall Decoded
Why: biggest current pain found (≈5 of 6 rentals unapproved), in the news this month, live official data tested today, and a clear before/after for a real person. Local impact (the tiebreaker) is strongest here.

## 5. The problem
**User:** a Detroit renter (especially one with repair problems, a rent dispute, or an eviction threat).

**Pain points:**
1. They don't know the rule (no certificate = landlord can't legally collect rent).
2. They can't easily check their home (data is buried in a city map portal).
3. They don't know their options (complaint, rent escrow, legal help), and the rules changed in 2025; escrow program status has been reported differently by different sources.
4. Result: they pay for unsafe homes, lose disputes and get evicted without using rights they have.

## 6. The solution — what the user sees
Type address → press Check → in ~1 minute:
1. **Status:** ✅ Approved (expires DATE) / ⚠️ Expires soon / ❌ Not on the city's approved list
2. **What it means for you** (2–3 plain sentences)
3. **Your next 3 steps**, each with a link or phone number
4. **Watch out:** caveats (e.g., "not on the list" isn't final proof: address formats differ; check with BSEED)
5. **Sources** (every claim linked)
6. A **live activity log** showing each step: City data → Tavily search → Tavily extract → Claude

## 7. Requirements
**Must:**
- R1 Address lookup against the live city dataset (exact + fuzzy street match; show the match it used)
- R2 Tavily **search** (detroitmi.gov first, then local news) for current renter rules, escrow status, complaint site, free legal help
- R3 Tavily **extract** of the official pages so answers come from full page text, not snippets
- R4 Claude writes the answer: status → meaning → 3 next steps → caveats → sources; every claim cited; flags conflicting or stale sources
- R5 Web UI (Streamlit) with the live activity log + 2 example-address buttons (one approved, one not)
- R6 README that shows the judge exactly where Claude and Tavily are called (file + function)
- R7 "Not legal advice" note

**Nice to have (only if time):** Tavily **map** of the detroitmi.gov rental section; a "message to your landlord" draft.

**Won't (out of scope):** accounts, saving history, non-Detroit cities, landlord side, maps.

## 8. How it works
```
Renter's address
   │
   ├─ 1. City data (lookup_certificate)  → ArcGIS query → approved? expiry? neighborhood
   ├─ 2. Tavily search (run_tool)        → today's rules, escrow status, legal help, news
   ├─ 3. Tavily extract (run_tool)       → full text of official detroitmi.gov pages
   └─ 4. Claude (check_rental)           → reads 1–3, writes the plain-English answer + sources
```
- Tavily = the researcher (current facts from the web). Claude = the advisor (decides what applies to this renter, explains it, flags what it couldn't confirm).
- Model: `claude-sonnet-5-5` (starter default, fast); `--model claude-opus-5-5` switch.
- Reuse from the starter's `quickstart/claude.py`: `TOOLS`, `run_tool()`, `explain()`, the `ask()` tool loop (copy + credit).

**Files** (new folder `~/claude-community/detroit-rental-check/`, fresh git repo):
`rental_check.py` (lookup + Claude/Tavily loop + CLI) · `app.py` (Streamlit) · `PRD.md` (this doc) · `README.md` · `CLAUDE.md` · `pyproject.toml` · `.env.example` · `.gitignore` · `docs/screenshot.png`

## 9. Build phases (test each before moving on)
| Phase | What | Test (must pass) |
|---|---|---|
| 1 Setup | folder, deps (`anthropic`, `tavily-python`, `streamlit`, `python-dotenv`, `requests`), `.env.example`; Josh pastes both keys into `.env` (Claude never reads them); save PRD.md | smoke call to Claude + Tavily returns |
| 2 Lookup | `lookup_certificate()` | known address found; fake address not found |
| 3 Brain | Claude + Tavily loop, `check_rental()` CLI | approved vs not-approved addresses give different, cited answers |
| 4 Screen | `app.py` with live log | full run in browser; screenshot saved |
| 5 Ship | README, CLAUDE.md; Josh runs `! gh auth login` → personal **ioku24** (gh is currently jgatewood-brinker: don't push from it); create public repo, push | `gh repo view` = PUBLIC; `.env` not in repo |
| 6 Submit | Josh records video, uploads (anyone with link), submits form; Tavily skills: search, extract (+ map if built) | form submitted before 3:00 |

## 10. Demo video script (< 2 min; say "Claude" and "Tavily" out loud)
1. "In Detroit, a landlord can't legally collect rent without passing a city inspection — but only about 1 in 6 rentals has. Most renters have no idea."
2. Type a not-approved address → Check.
3. Point at the log: "First, the city's live approved-rentals list. Then Tavily searches detroitmi.gov and local news and extracts today's renter rules."
4. Show the answer: "Claude explains what this means for this renter and gives three next steps — report it, rent escrow, free legal help — every line sourced."
5. Run the approved address: "Different home, different answer. Built with Claude and Tavily so any Detroit renter knows where they stand in a minute."

## 11. Risks and fallbacks
- Address format mismatch → fuzzy match + show the matched address + caveat.
- Escrow program status conflicting across sources → Claude must say so, not pick one silently.
- Tavily or Claude errors → `explain()` shows a plain error; the demo uses pre-tested addresses.
- Time → cut "nice to have" first, never the README or video.
