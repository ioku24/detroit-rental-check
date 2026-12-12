"""Detroit Rental Check - Streamlit UI over rental_check.py (UI only; no business logic)."""
import html
import re
from datetime import datetime, timezone
from urllib.parse import urlparse

import streamlit as st
from dotenv import find_dotenv, load_dotenv

load_dotenv(find_dotenv())

from rental_check import DEFAULT_MODEL, check_rental, explain, lookup_rental  # noqa: E402

EXAMPLE_CERTIFIED = "17189 Wisconsin St"
EXAMPLE_NOT_CERTIFIED = "12772 Griggs St"
MODELS = ["claude-sonnet-5-5", "claude-opus-5-5"]
STEPS = [("City data", "🏛️"), ("Tavily search", "🔎"), ("Tavily extract", "📄"), ("Claude", "🧠")]

# Verdict card copy, keyed by lookup status: (tone, icon, headline, plain one-liner)
VERDICT = {
    "certified": ("ok", "✅", "Certified rental",
                  "This home passed the city's rental inspection and has an active City of Detroit Certificate of Compliance."),
    "expiring": ("warn", "⚠️", "Certificate expires soon",
                 "This home is certified today, but the certificate runs out within 60 days."),
    "registered_only": ("bad", "❌", "Registered, but NOT certified",
                        "The landlord registered this rental with the city, but it has no active Certificate of Compliance. "
                        "See below for what that means for your rent."),
    "not_found": ("bad", "❌", "Not on the city's rental lists",
                  "No registration and no certificate found for this address. This is not final proof: "
                  "address formats differ and city data can lag."),
    "error": ("neutral", "❓", "Could not check city data", ""),
}

st.set_page_config(page_title="Detroit Rental Check", page_icon="🏠", layout="centered")

st.markdown(
    """
<style>
.block-container {padding-top: 2.2rem; max-width: 780px;}
.hero h1 {font-size: 2.3rem; line-height: 1.15; margin: 0 0 .3rem 0;}
.hero p.lede {font-size: 1.12rem; opacity: .8; margin: 0 0 .9rem 0;}
.stats {display: flex; gap: .6rem; flex-wrap: wrap; margin-bottom: .4rem;}
.stat {background: rgba(127,127,127,.14); border-radius: 10px; padding: .45rem .8rem; font-size: .9rem;}
.stat b {font-size: 1.05rem;}
.powered {font-size: .82rem; opacity: .7; margin-top: .3rem;}

.verdict {border-radius: 14px; padding: 1.1rem 1.25rem; margin: .4rem 0 .8rem 0; border: 1.5px solid;}
.verdict .head {display: flex; align-items: center; gap: .6rem; font-size: 1.45rem; font-weight: 700;}
.verdict .sub {margin: .35rem 0 .7rem 0; font-size: 1.02rem;}
.verdict .facts {display: flex; flex-wrap: wrap; gap: .4rem 1.4rem; font-size: .9rem; opacity: .85;}
.verdict .facts span b {font-weight: 600;}
.v-ok {background: rgba(16,185,129,.13); border-color: rgba(16,185,129,.6);}
.v-warn {background: rgba(245,158,11,.14); border-color: rgba(245,158,11,.65);}
.v-bad {background: rgba(239,68,68,.13); border-color: rgba(239,68,68,.6);}
.v-neutral {background: rgba(127,127,127,.12); border-color: rgba(127,127,127,.45);}

.tracker {display: grid; grid-template-columns: repeat(4, 1fr); gap: .5rem; margin: .3rem 0 .6rem 0;}
.step {border: 1px solid rgba(127,127,127,.35); border-radius: 12px; padding: .6rem .7rem;}
.step .t {font-size: .78rem; opacity: .75; text-transform: uppercase; letter-spacing: .03em;}
.step .n {font-size: 1.05rem; font-weight: 600;}
.step.active {border-color: #6366f1; box-shadow: 0 0 0 3px rgba(99,102,241,.25);}
.step.done {border-color: rgba(16,185,129,.7); background: rgba(16,185,129,.10);}
.step.idle {opacity: .5;}

.chips {display: flex; flex-wrap: wrap; gap: .35rem; margin: .2rem 0 .4rem 0;}
.chip {background: rgba(99,102,241,.16); color: inherit !important; border-radius: 999px;
       padding: .18rem .65rem; font-size: .8rem; text-decoration: none !important;}
.chip:hover {background: rgba(99,102,241,.3);}
.section-label {font-size: .8rem; font-weight: 600; opacity: .65; text-transform: uppercase;
                letter-spacing: .04em; margin: 1rem 0 .2rem 0;}

/* Camera polish: no heading anchor icons, no Deploy button. */
[data-testid="stHeaderActionElements"], [data-testid="stAppDeployButton"] {display: none !important;}
/* Primary action in indigo: red is reserved for "not certified". */
[data-testid="stFormSubmitButton"] button {background: #6366F1 !important; border-color: #6366F1 !important;
                                           color: #fff !important;}
[data-testid="stFormSubmitButton"] button:hover {background: #4F46E5 !important; border-color: #4F46E5 !important;}

@media (max-width: 640px) {
  .hero h1 {font-size: 1.75rem;}
  .tracker {grid-template-columns: repeat(2, 1fr);}
  .verdict .head {font-size: 1.2rem;}
}
</style>
""",
    unsafe_allow_html=True,
)

for key, default in (("address", ""), ("run_now", False)):
    if key not in st.session_state:
        st.session_state[key] = default


def pick_example(value: str) -> None:
    st.session_state.address = value
    st.session_state.run_now = True


def fmt_date(value) -> str:
    """ArcGIS dates arrive as epoch ms; fall back to the raw value."""
    if value in (None, ""):
        return "unknown"
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value / 1000, tz=timezone.utc).strftime("%b %d, %Y")
        return str(value)
    except Exception:
        return str(value)


def verdict_card(lookup: dict) -> str:
    tone, icon, head, sub = VERDICT.get(lookup.get("status"), VERDICT["error"])
    if lookup.get("status") == "error":
        sub = lookup.get("detail") or "The city data service did not answer. Try again in a minute."
    facts = []
    certs = lookup.get("certificates") or []
    regs = lookup.get("registrations") or []
    row = certs[0] if certs else (regs[0] if regs else None)
    if row:
        facts.append(("Address", row.get("address")))
        if row.get("neighborhood"):
            facts.append(("Neighborhood", row.get("neighborhood")))
    if certs:
        facts.append(("Certificate expires", fmt_date(certs[0].get("expired_date"))))
    elif regs:
        facts.append(("Registered", fmt_date(regs[0].get("issued_date"))))
    if lookup.get("cert_data_updated"):
        facts.append(("City data updated", lookup["cert_data_updated"]))
    facts_html = "".join(f"<span>{html.escape(k)}: <b>{html.escape(str(v))}</b></span>" for k, v in facts if v)
    return (
        f'<div class="verdict v-{tone}"><div class="head"><span>{icon}</span>'
        f"<span>{html.escape(head)}</span></div>"
        f'<div class="sub">{html.escape(sub)}</div><div class="facts">{facts_html}</div></div>'
    )


def tracker_html(counts: dict, active: str | None, finished: bool) -> str:
    cells = []
    for name, icon in STEPS:
        n = counts.get(name, 0)
        if finished:
            state = "done" if n else "idle"
        elif name == active:
            state = "active"
        else:
            state = "done" if n else "idle"
        unit = {"City data": "lookup", "Claude": "step"}.get(name, "call")
        label = unit if n == 1 else unit + "s"
        cells.append(
            f'<div class="step {state}"><div class="t">{icon} {name}</div>'
            f'<div class="n">{n} {label}</div></div>'
        )
    return f'<div class="tracker">{"".join(cells)}</div>'


def split_sections(md: str) -> dict:
    """Split Claude's answer on '## ' headings -> {heading: body}. Empty dict if no headings."""
    parts = re.split(r"^##\s+(.+)$", md, flags=re.M)
    if len(parts) < 3:
        return {}
    return {parts[i].strip(): parts[i + 1].strip() for i in range(1, len(parts) - 1, 2)}


def source_chips(body: str) -> str:
    urls = re.findall(r"https?://[^\s)\]>]+", body)
    seen, chips = set(), []
    for u in urls:
        if u in seen:
            continue
        seen.add(u)
        try:
            parsed = urlparse(u)
            host = (parsed.hostname or "").removeprefix("www.")
        except ValueError:  # malformed URL from the model (e.g. "https://[broken"): skip the chip
            continue
        if not host:
            continue
        segs = [x.split("::")[-1] for x in parsed.path.split("/") if x]
        segs = [x for x in segs if x.lower() not in {"about", "index.html", "node", "b", "form", "term", "taxonomy"}
                and not x.isdigit() and not re.fullmatch(r"[0-9a-f]{16,}", x)]
        page = re.sub(r"[-_]+|%20|\.pdf$", " ", segs[-1] if segs else "").strip()
        page = (page[:26] + "…") if len(page) > 27 else page
        label = f"{host} · {page}" if page and not page.isdigit() else host
        chips.append(f'<a class="chip" href="{html.escape(u)}" target="_blank" title="{html.escape(u)}">'
                     f"{html.escape(label)}</a>")
    return f'<div class="chips">{"".join(chips)}</div>', len(chips)


# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("How it works")
    st.markdown(
        "1. 🏛️ **City data**: live check of Detroit's open rental lists\n"
        "2. 🔎 **Tavily search**: finds today's renter rules on detroitmi.gov and local news\n"
        "3. 📄 **Tavily extract**: reads the full official pages\n"
        "4. 🧠 **Claude**: explains what it means for you, with a source for every claim"
    )
    st.divider()
    default_idx = MODELS.index(DEFAULT_MODEL) if DEFAULT_MODEL in MODELS else 0
    model = st.selectbox("Claude model", MODELS, index=default_idx)

# ---------------------------------------------------------------- hero
st.markdown(
    """
<div class="hero">
  <h1>Is your landlord allowed to collect rent?</h1>
  <p class="lede">Detroit landlords need a city <b>Certificate of Compliance</b> (a BSEED safety inspection)
  before they can legally collect rent. Type your address to check yours in about a minute.</p>
  <div class="stats">
    <div class="stat"><b>~81,000</b> Detroit rentals</div>
    <div class="stat"><b>13,603</b> active certificates</div>
    <div class="stat">about <b>1 in 6</b> certified</div>
  </div>
</div>
""",
    unsafe_allow_html=True,
)

with st.form("check", border=False):
    c_in, c_btn = st.columns([4, 1.3], vertical_alignment="bottom")
    with c_in:
        st.text_input("Your Detroit rental address", key="address", placeholder="e.g. 17189 Wisconsin St")
    with c_btn:
        submitted = st.form_submit_button("Check rental", type="primary", use_container_width=True)

st.caption("No address handy? Try an example:")
e1, e2, _ = st.columns([1, 1.25, 1])
with e1:
    st.button("✅ A certified home", on_click=pick_example, args=(EXAMPLE_CERTIFIED,), use_container_width=True)
with e2:
    st.button("❌ A not-certified home", on_click=pick_example, args=(EXAMPLE_NOT_CERTIFIED,),
              use_container_width=True)
st.markdown(
    '<div class="powered">Powered by <b>Claude</b> (Anthropic) + <b>Tavily</b> + City of Detroit open data</div>',
    unsafe_allow_html=True,
)

run = submitted or st.session_state.run_now
st.session_state.run_now = False

# ---------------------------------------------------------------- run
if run:
    address = st.session_state.address.strip()
    if not address:
        st.warning("Enter a Detroit street address first, like 17189 Wisconsin St.")
        st.stop()

    st.markdown('<div class="section-label">Result</div>', unsafe_allow_html=True)
    verdict_slot = st.empty()
    near_slot = st.empty()

    # Step 1: city data first, so the renter sees their status in seconds, not after the research.
    with st.spinner("Checking the City of Detroit's live rental lists..."):
        quick = lookup_rental(address)
    if quick.get("status") == "error" and str(quick.get("detail", "")).startswith("Could not read"):
        # Input problem, not a data problem: ask for a fix instead of spending ~40s of research.
        verdict_slot.info("Add the house number and street, like **17189 Wisconsin St**, then press Check rental.")
        st.stop()
    verdict_slot.markdown(verdict_card(quick), unsafe_allow_html=True)
    others = quick.get("other_streets_same_number") or []
    if others:
        near_slot.caption("Did you mean: " + " · ".join(others[:5]) + "? (same house number, different street)")

    st.markdown('<div class="section-label">What we checked, live</div>', unsafe_allow_html=True)
    tracker_slot = st.empty()
    counts: dict = {}
    tracker_slot.markdown(tracker_html(counts, "City data", False), unsafe_allow_html=True)

    try:
        with st.status("Researching today's renter rules with Tavily + Claude...", expanded=True) as status:

            def on_event(kind: str, detail: str) -> None:
                if kind == "Done":
                    return
                if kind == "City data" and detail.startswith("Checking"):
                    counts["City data"] = 1
                elif kind != "City data":
                    counts[kind] = counts.get(kind, 0) + 1
                tracker_slot.markdown(tracker_html(counts, kind, False), unsafe_allow_html=True)
                icon = dict(STEPS).get(kind, "•")
                st.write(f"{icon} **{kind}**: {detail}")

            result = check_rental(address, model=model, on_event=on_event)
            status.update(
                label=f"Done: {result.get('tool_calls', 0)} Tavily calls in {result.get('seconds', 0):.0f}s "
                      f"· {result.get('model', model)} · live log of every call",
                state="complete",
                expanded=True,
            )
        tracker_slot.markdown(tracker_html(counts, None, True), unsafe_allow_html=True)

        # The engine re-runs the lookup; show its copy (identical source, latest).
        verdict_slot.markdown(verdict_card(result["lookup"]), unsafe_allow_html=True)

        answer = result.get("answer") or ""
        sections = split_sections(answer)
        if not sections:
            st.markdown(answer or "Claude did not return an answer. Try again.")
        else:
            meaning = sections.get("What this means for you")
            steps = sections.get("Your next 3 steps")
            watch = sections.get("Watch out")
            sources = sections.get("Sources")
            if meaning:
                with st.container(border=True):
                    st.markdown("#### What this means for you")
                    st.markdown(meaning)
            if steps:
                with st.container(border=True):
                    st.markdown("#### Your next 3 steps")
                    st.markdown(steps)
            if watch:
                with st.expander("⚠️ Watch out", expanded=True):
                    st.markdown(watch)
            if sources:
                chips, n = source_chips(sources)
                st.markdown(f'<div class="section-label">{n} sources</div>{chips}', unsafe_allow_html=True)
                with st.expander("Full source links"):
                    st.markdown(sources)
            known = {"What this means for you", "Your next 3 steps", "Watch out", "Sources"}
            for head, body in sections.items():
                if head not in known:
                    st.markdown(f"#### {head}\n{body}")
    except Exception as exc:  # noqa: BLE001
        msg = explain(exc)
        if msg:
            st.error(msg)
        else:
            st.exception(exc)

st.divider()
st.caption(
    "Not legal advice. City data can lag and address formats differ. Confirm with BSEED "
    "(Buildings, Safety Engineering & Environmental Dept.) or a legal aid group before you act."
)
