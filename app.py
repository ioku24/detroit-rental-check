"""Detroit Rental Check - Streamlit UI over rental_check.py (UI only; no business logic)."""
import html
import inspect
import re
from datetime import datetime
from urllib.parse import urlparse

import streamlit as st
from dotenv import find_dotenv, load_dotenv

load_dotenv(find_dotenv())

from rental_check import DETROIT, DEFAULT_MODEL, check_rental, explain, lookup_rental  # noqa: E402

EXAMPLE_CERTIFIED = "17189 Wisconsin St"
EXAMPLE_NOT_CERTIFIED = "12772 Griggs St"
MODELS = ["claude-sonnet-5-5", "claude-opus-5-5"]
STEPS = [("City data", "🏛️"), ("Tavily search", "🔎"), ("Tavily extract", "📄"), ("Claude", "🧠")]
LOG_ICONS = {**dict(STEPS), "Property data": "🏘️"}
SITUATIONS = ["No heat / repairs", "Eviction notice", "Rent question", "Just checking"]
# Pass situation= only once the engine accepts it, so this UI works before and after that engine change.
ENGINE_TAKES_SITUATION = "situation" in inspect.signature(check_rental).parameters

# Verdict card copy, keyed by lookup status: (tone, icon, headline, plain one-liner)
VERDICT = {
    "certified": ("ok", "✅", "Certified rental",
                  "This home passed the city's rental inspection and has an active City of Detroit Certificate of Compliance."),
    "expiring": ("warn", "⚠️", "Certificate expires soon",
                 "This home is certified today, but the certificate runs out within 60 days."),
    "expired": ("bad", "❌", "Certificate EXPIRED",
                "This home had a Certificate of Compliance, but it expired on {date}. "
                "See below for what that means for your rent."),
    "registered_only": ("bad", "❌", "Registered, but NOT certified",
                        "The landlord registered this rental with the city, but it has no active Certificate of Compliance. "
                        "See below for what that means for your rent."),
    "not_found": ("bad", "❌", "Not on the city's rental lists",
                  "No registration and no certificate found for this address. This is not final proof: "
                  "address formats differ and city data can lag."),
    "error": ("neutral", "❓", "Could not check city data", ""),
    "multi_unit": ("warn", "🏢", "Which unit?",
                   "This building has separate city records per unit. Add your unit number, then press Check rental."),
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

/* Landing "how it works" strip (the sidebar is hidden on phones). */
.how {display: grid; grid-template-columns: repeat(3, 1fr); gap: .6rem; margin: 1.4rem 0 .4rem 0;}
.how .h {border: 1px solid rgba(127,127,127,.35); border-radius: 12px; padding: .75rem .85rem;}
.how .h .n {font-size: .72rem; font-weight: 600; opacity: .6; text-transform: uppercase; letter-spacing: .05em;}
.how .h .t {font-weight: 700; margin: .15rem 0 .2rem 0;}
.how .h .d {font-size: .86rem; opacity: .8; line-height: 1.35;}
@media (max-width: 640px) { .how {grid-template-columns: 1fr;} }
/* Make numbered next steps scannable. */
.stMarkdown ol li::marker {color: #818CF8; font-weight: 700;}
.again {display: inline-block; margin: 1rem 0 .2rem 0; font-weight: 600; color: #818CF8 !important;
        text-decoration: none !important;}
/* Land the auto-scroll below Streamlit's opaque 60px header. */
#result-anchor {scroll-margin-top: 72px;}
#top {scroll-margin-top: 120px;}
/* Focused address box: brand indigo, not Streamlit's default red (reads as an error). */
[data-testid="stTextInputRootElement"]:focus-within {border-color: #6366F1 !important;}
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

for key, default in (("address", ""), ("run_now", False), ("addr_ver", 0), ("last", None)):
    if key not in st.session_state:
        st.session_state[key] = default


def addr_key() -> str:
    """Widget key for the address box. It changes on each example click so the box is rebuilt
    with the example's value even if the click interrupted a run (a reused key can keep stale text)."""
    v = st.session_state.addr_ver
    return "address" if v == 0 else f"address_{v}"


def pick_example(value: str) -> None:
    st.session_state.addr_ver += 1
    st.session_state[addr_key()] = value
    st.session_state.run_now = True


def fmt_date(value) -> str:
    """ArcGIS dates arrive as epoch ms; fall back to the raw value."""
    if value in (None, ""):
        return "unknown"
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value / 1000, tz=DETROIT).strftime("%b %d, %Y")
        return str(value)
    except Exception:
        return str(value)


def verdict_card(lookup: dict) -> str:
    tone, icon, head, sub = VERDICT.get(lookup.get("status"), VERDICT["error"])
    if lookup.get("status") == "error":
        sub = lookup.get("detail") or "The city data service did not answer. Try again in a minute."
    if lookup.get("status") == "multi_unit":
        sub = (lookup.get("detail") or sub).rstrip()
        if sub and sub[-1] not in ".!?":
            sub += "."
        units = [str(u) for u in lookup.get("units") or []]
        if units:
            shown = ", ".join(units[:12]) + (f" (+{len(units) - 12} more)" if len(units) > 12 else "")
            sub += f" Units on city record: {shown}."
        return (f'<div class="verdict v-warn"><div class="head"><span>{icon}</span><span>{html.escape(head)}</span>'
                f'</div><div class="sub">{html.escape(sub)}</div></div>')
    expired = lookup.get("expired_certificates") or []
    if "{date}" in sub:
        sub = sub.format(date=fmt_date(expired[0].get("expired_date")) if expired else "an earlier date")
    facts = []
    certs = lookup.get("certificates") or []
    regs = lookup.get("registrations") or []
    row = certs[0] if certs else (expired[0] if expired else (regs[0] if regs else None))
    if row:
        facts.append(("Address", row.get("address")))
        if row.get("neighborhood"):
            facts.append(("Neighborhood", row.get("neighborhood")))
    if certs:
        facts.append(("Certificate expires", fmt_date(certs[0].get("expired_date"))))
    elif expired:
        facts.append(("Certificate expired", fmt_date(expired[0].get("expired_date"))))
    elif regs:
        facts.append(("Registered", fmt_date(regs[0].get("issued_date"))))
    if lookup.get("matched_unit"):
        facts.append(("Unit", lookup["matched_unit"]))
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


# City open-data layers the engine cites, by their service name.
LAYER_NAMES = {
    "parcel_file_current": "City parcel records",
    "bseed_building_rental_compliance_public_view": "BSEED rental compliance",
    "blight_tickets": "City blight tickets",
}


def short_label(u: str) -> str | None:
    """'https://detroitmi.gov/.../rental-certificate' -> 'detroitmi.gov · rental certificate'.
    None for a malformed or hostless URL (e.g. "https://[broken")."""
    try:
        parsed = urlparse(u)
        host = (parsed.hostname or "").removeprefix("www.")
    except ValueError:
        return None
    if not host:
        return None
    segs = [x.split("::")[-1] for x in parsed.path.split("/") if x]
    segs = [x for x in segs if x.lower() not in {"about", "index.html", "node", "b", "form", "term", "taxonomy",
                                                  "featureserver", "mapserver", "query"}
            and not x.isdigit() and not re.fullmatch(r"[0-9a-f]{16,}", x)]
    if host.endswith("arcgis.com") and segs:
        # City open-data layers: name the layer, not the map server.
        if segs[-1] in LAYER_NAMES:
            return LAYER_NAMES[segs[-1]]
        host = "city data"
    page = re.sub(r"[-_]+|%20|\.pdf$", " ", segs[-1] if segs else "").strip()
    page = (page[:26] + "…") if len(page) > 27 else page
    return f"{host} · {page}" if page and not page.isdigit() else host


def shorten_links(md: str) -> str:
    """Give raw-URL links readable text: [https://x](https://x) and bare https://x -> [label](url)."""
    def named(m: re.Match) -> str:
        text, url = m.group(1), m.group(2)
        if not re.match(r"https?://", text):
            return m.group(0)
        return f"[{short_label(url) or text}]({url})"

    md = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", named, md)

    def bare(m: re.Match) -> str:
        url = m.group(1).rstrip(".,;:")
        tail = m.group(1)[len(url):]
        label = short_label(url)
        return (f"[{label}]({url})" if label else url) + tail

    return re.sub(r"(?<![(\[<])(?<!\]\()\b(https?://[^\s)\]>]+)", bare, md)


def source_chips(body: str) -> str:
    urls = re.findall(r"https?://[^\s)\]>]+", body)
    seen, chips = set(), []
    for u in urls:
        if u in seen:
            continue
        seen.add(u)
        label = short_label(u)
        if not label:
            continue
        chips.append(f'<a class="chip" href="{html.escape(u)}" target="_blank" title="{html.escape(u)}">'
                     f"{html.escape(label)}</a>")
    return f'<div class="chips">{"".join(chips)}</div>', len(chips)


# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("About")
    st.caption(
        "Detroit Rental Check uses live City of Detroit open data, Tavily web research and Claude. "
        "Every claim links to its source. Not legal advice."
    )
    with st.expander("Advanced"):
        default_idx = MODELS.index(DEFAULT_MODEL) if DEFAULT_MODEL in MODELS else 0
        model = st.selectbox("Claude model", MODELS, index=default_idx)

# ---------------------------------------------------------------- hero
st.markdown(
    """
<div id="top"></div>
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

situation = st.pills("What's going on? (optional)", SITUATIONS, key="situation")

with st.form("check", border=False):
    c_in, c_btn = st.columns([4, 1.3], vertical_alignment="bottom")
    with c_in:
        st.text_input("Your Detroit rental address", key=addr_key(), placeholder="e.g. 17189 Wisconsin St")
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

if not run and not st.session_state.last:
    st.markdown(
        """
<div class="how">
  <div class="h"><div class="n">Step 1 · seconds</div><div class="t">🏛️ City data</div>
    <div class="d">We check your address against Detroit's live lists of registered and certified rentals.</div></div>
  <div class="h"><div class="n">Step 2 · Tavily</div><div class="t">🔎 Today's rules</div>
    <div class="d">Tavily searches detroitmi.gov and local news, then reads the official pages in full.</div></div>
  <div class="h"><div class="n">Step 3 · Claude</div><div class="t">🧠 Your next steps</div>
    <div class="d">Claude explains what it means for you, with a source link for every claim.</div></div>
</div>
""",
        unsafe_allow_html=True,
    )


def near_miss_caption(lookup: dict) -> str | None:
    others = lookup.get("other_streets_same_number") or []
    if not others:
        return None
    return "Did you mean: " + " · ".join(others[:5]) + "? (same house number, different street)"


def done_label(result: dict) -> str:
    return (f"Done: {result.get('tool_calls', 0)} Tavily calls in {result.get('seconds', 0):.0f}s "
            f"· {result.get('model', '')} · live log of every call")


def _count(v) -> str:
    return "unknown" if v is None else str(v)


def render_property(prop: dict | None) -> None:
    """'Your landlord & this property' from the city's owner, blight and violation data."""
    if not prop or prop.get("status") != "ok":
        return
    with st.container(border=True):
        st.markdown("#### 🏘️ Your landlord & this property")
        owner = prop.get("owner") or "not listed"
        where = ", ".join(x for x in (prop.get("owner_city"), prop.get("owner_state")) if x)
        lines = [f"**Owner on city record:** {owner}" + (f" ({where})" if where else "")]
        if prop.get("owner_out_of_state"):
            lines.append("**Out-of-state owner:** the mailing address on record is outside Michigan")
        n = prop.get("owner_property_count")
        if n is not None:
            shown = f"{n}+" if prop.get("owner_property_count_capped") else str(n)
            lines.append(f"**Detroit properties this owner holds:** {shown}"
                         f" · **registered:** {_count(prop.get('owner_registered_count'))}"
                         f" · **certified:** {_count(prop.get('owner_certified_count'))}")
        if prop.get("blight_total") == 0:
            lines.append("**Blight tickets:** No blight tickets on record")
        else:
            blight = f"**Open blight tickets:** {_count(prop.get('blight_open'))}"
            if prop.get("blight_total") is not None:
                blight += f" of {prop['blight_total']} total"
            lines.append(blight)
        if prop.get("violations_open") is not None:
            lines.append(f"**Open code violations:** {prop['violations_open']}")
        st.markdown("  \n".join(lines))
        tickets = prop.get("blight_tickets") or []
        if tickets:
            st.markdown("**Blight tickets**\n" + "\n".join(
                f"- {t.get('issued') or ''} · {t.get('violation') or 'violation'} · {t.get('status') or ''}"
                + (f" · ${t['amount_due']} due" if t.get("amount_due") else "") for t in tickets[:5]))
        viols = prop.get("violations") or []
        if viols:
            st.markdown("**Code violations**\n" + "\n".join(
                f"- {v.get('date') or ''} · {v.get('description') or 'violation'} · {v.get('status') or ''}"
                for v in viols[:5]))
        for note in prop.get("notes") or []:
            st.caption(note)
        srcs = [u for u in (prop.get("sources") or []) if short_label(u)]
        if srcs:
            st.caption("Source: " + " · ".join(f"[{short_label(u)}]({u})" for u in srcs))


def render_draft(body: str) -> None:
    with st.container(border=True):
        st.markdown("#### ✉️ Draft message")
        st.caption("Copy it with the button at the top right of the box, then edit it before you send it.")
        st.code(body.strip(), language=None, wrap_lines=True)


def render_answer(result: dict) -> None:
    """Claude's answer as cards; inline raw URLs get short labels, sources become chips."""
    answer = result.get("answer") or ""
    sections = split_sections(answer)
    if not sections:
        render_property(result.get("property"))
        st.markdown(shorten_links(answer) if answer else "Claude did not return an answer. Try again.")
        return
    meaning = sections.get("What this means for you")
    steps = sections.get("Your next 3 steps")
    watch = sections.get("Watch out")
    sources = sections.get("Sources")
    if meaning:
        with st.container(border=True):
            st.markdown("#### What this means for you")
            st.markdown(shorten_links(meaning))
    render_property(result.get("property"))
    if steps:
        with st.container(border=True):
            st.markdown("#### Your next 3 steps")
            st.markdown(shorten_links(steps))
    draft = sections.get("Draft message")
    if draft:
        render_draft(draft)
    if watch:
        with st.expander("⚠️ Watch out", expanded=True):
            st.markdown(shorten_links(watch))
    if sources:
        chips, n = source_chips(sources)
        st.markdown(f'<div class="section-label">{n} source{"" if n == 1 else "s"}</div>{chips}', unsafe_allow_html=True)
        with st.expander("Full source links"):
            st.markdown(sources)
    known = {"What this means for you", "Your next 3 steps", "Watch out", "Sources", "Draft message"}
    for head, body in sections.items():
        if head not in known:
            st.markdown(f"#### {head}\n{shorten_links(body)}")


def scroll_to_result_on_phones() -> None:
    """On narrow screens the result renders ~3 screens below the button; bring it into view.
    Desktop (>640px) is left alone so a screen recording does not jump."""
    st.iframe(  # constant script, no user/model input
        """<script>
        const w = window.parent;
        if (w.innerWidth <= 640) {
          // The result keeps growing below the anchor, so an early scroll stops short.
          // Retry a few times, and only while the anchor is still well below its landing spot (never yank a reader back).
          [200, 900, 2500].forEach((ms) => setTimeout(() => {
            const el = w.document.getElementById("result-anchor");
            if (el && el.getBoundingClientRect().top > 90) el.scrollIntoView({behavior: "smooth", block: "start"});
          }, ms));
        }
        </script>""",
        height=1,
    )


AGAIN_LINK = '<a class="again" href="#top" target="_self">↑ Check another address</a>'


def again_link() -> None:
    """'↑ Check another address': jump to the top and put the cursor in the address box."""
    st.markdown(AGAIN_LINK, unsafe_allow_html=True)
    st.iframe(  # constant script, no user/model input
        """<script>
        const d = window.parent.document;
        d.querySelectorAll("a.again:not([data-focus])").forEach((a) => {
          a.dataset.focus = "1";
          a.addEventListener("click", () => setTimeout(() => {
            const box = d.querySelector('[data-testid="stTextInput"] input');
            if (box) { box.focus({preventScroll: true}); box.select(); }
          }, 350));
        });
        </script>""",
        height=1,
    )
RESULT_ANCHOR = '<div id="result-anchor"></div><div class="section-label">Result</div>'

# ---------------------------------------------------------------- run
# One slot for the whole result area: a new run (even an empty-box submit) replaces the old result at once,
# instead of leaving it on screen until the new run finishes.
result_area = st.empty()
with result_area.container():
    if run:
        address = st.session_state[addr_key()].strip()
        st.session_state.last = None  # any new submit replaces the old result, even one that fails validation
        if not address:
            st.warning("Enter a Detroit street address first, like 17189 Wisconsin St.")
            st.stop()

        st.markdown(RESULT_ANCHOR, unsafe_allow_html=True)
        verdict_slot = st.empty()
        near_slot = st.empty()

        # Step 1: city data first, so the renter sees their status in seconds, not after the research.
        with st.spinner("Checking the City of Detroit's live rental lists..."):
            quick = lookup_rental(address)
        detail = str(quick.get("detail", ""))
        if quick.get("status") == "error" and detail.startswith("Could not read"):
            # Input problem, not a data problem: ask for a fix instead of spending ~40s of research.
            if detail.startswith("Could not read a street number"):
                verdict_slot.info("Add the house number and street, like **17189 Wisconsin St**, then press Check rental.")
            else:  # the engine names the specific problem (e.g. a range of house numbers)
                msg = detail.removeprefix("Could not read a single address: ").strip()
                verdict_slot.info(f"{msg[:1].upper()}{msg[1:]} Then press Check rental.")
            st.stop()
        if quick.get("status") == "multi_unit":
            # No single home to explain yet: ask for the unit instead of spending ~40s of research.
            verdict_slot.markdown(verdict_card(quick), unsafe_allow_html=True)
            st.stop()
        verdict_slot.markdown(verdict_card(quick), unsafe_allow_html=True)
        scroll_to_result_on_phones()
        if near_miss_caption(quick):
            near_slot.caption(near_miss_caption(quick))

        st.markdown('<div class="section-label">What we checked, live</div>', unsafe_allow_html=True)
        tracker_slot = st.empty()
        counts: dict = {}
        log: list[str] = []
        tracker_slot.markdown(tracker_html(counts, "City data", False), unsafe_allow_html=True)

        try:
            with st.status("Researching today's renter rules with Tavily + Claude (usually under a minute)...",
                           expanded=True) as status:

                def on_event(kind: str, detail: str) -> None:
                    if kind == "Done":
                        return
                    if kind == "City data" and detail.startswith("Checking"):
                        counts["City data"] = 1
                    elif kind != "City data":
                        counts[kind] = counts.get(kind, 0) + 1
                    tracker_slot.markdown(tracker_html(counts, kind, False), unsafe_allow_html=True)
                    line = f"{LOG_ICONS.get(kind, '•')} **{kind}**: {detail}"
                    log.append(line)
                    st.write(line)

                extra = {"situation": situation or ""} if ENGINE_TAKES_SITUATION else {}
                result = check_rental(address, model=model, on_event=on_event, **extra)
                status.update(label=done_label(result), state="complete", expanded=False)
            tracker_slot.markdown(tracker_html(counts, None, True), unsafe_allow_html=True)

            # The engine re-runs the lookup; show its copy (identical source, latest).
            verdict_slot.markdown(verdict_card(result["lookup"]), unsafe_allow_html=True)
            render_answer(result)
            again_link()
            # Keep the finished result so other reruns (e.g. changing the model) redraw it instead of clearing it.
            st.session_state.last = {"address": address, "situation": situation or "", "result": result,
                                     "counts": counts, "log": log}
        except Exception as exc:  # noqa: BLE001
            msg = explain(exc)
            if msg:
                st.error(msg)
            else:
                st.exception(exc)

    elif st.session_state.last:
        last = st.session_state.last
        result = last["result"]
        if (situation or "") != last.get("situation", ""):
            st.info(f"Inputs changed. Press **Check rental** to update. Showing the earlier result for "
                    f"**{last['address']}**.")
        st.markdown(RESULT_ANCHOR, unsafe_allow_html=True)
        st.markdown(verdict_card(result["lookup"]), unsafe_allow_html=True)
        if near_miss_caption(result["lookup"]):
            st.caption(near_miss_caption(result["lookup"]))
        st.markdown('<div class="section-label">What we checked, live</div>', unsafe_allow_html=True)
        st.markdown(tracker_html(last["counts"], None, True), unsafe_allow_html=True)
        with st.expander(done_label(result), expanded=False):
            for line in last["log"]:
                st.write(line)
        render_answer(result)
        again_link()

st.divider()
st.caption(
    "Not legal advice. City data can lag and address formats differ. Confirm with BSEED "
    "(Buildings, Safety Engineering & Environmental Dept.) or a legal aid group before you act."
)
