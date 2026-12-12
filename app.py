"""Detroit Rental Check - Streamlit UI over rental_check.py."""
from datetime import datetime, timezone

import streamlit as st
from dotenv import find_dotenv, load_dotenv

load_dotenv(find_dotenv())

from rental_check import DEFAULT_MODEL, check_rental, explain  # noqa: E402

EXAMPLE_CERTIFIED = "17189 Wisconsin St"
EXAMPLE_NOT_CERTIFIED = "12772 Griggs St"
MODELS = ["claude-sonnet-5-5", "claude-opus-5-5"]
ICONS = {"City data": "🏛️", "Tavily search": "🔎", "Tavily extract": "📄", "Claude": "🧠", "Done": "✅"}

st.set_page_config(page_title="Detroit Rental Check", page_icon="🏠", layout="centered")

if "address" not in st.session_state:
    st.session_state.address = ""


def set_address(value: str) -> None:
    st.session_state.address = value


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


# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.header("Settings")
    default_idx = MODELS.index(DEFAULT_MODEL) if DEFAULT_MODEL in MODELS else 0
    model = st.selectbox("Model", MODELS, index=default_idx)
    st.subheader("How it works")
    st.markdown(
        "1. **City data** - live check of Detroit's open rental lists\n"
        "2. **Tavily search** - find current renter rules\n"
        "3. **Tavily extract** - read the official pages\n"
        "4. **Claude** - writes a cited answer"
    )

# ---------------------------------------------------------------- header
st.title("Detroit Rental Check")
st.subheader("Is your landlord allowed to collect rent? Check any Detroit rental in a minute.")
st.caption("Powered by Claude (Anthropic) + Tavily + City of Detroit open data")
st.markdown(
    "Detroit landlords need a city **Certificate of Compliance** (from BSEED, after a rental inspection) "
    "before they can legally collect rent. Only about 1 in 6 Detroit rentals has one "
    "(13,603 active certificates vs ~81,000 rentals)."
)

st.text_input("Rental address", key="address", placeholder="e.g. 17189 Wisconsin St")
c1, c2, c3 = st.columns([1, 1.2, 1.6])
with c1:
    run = st.button("Check this rental", type="primary")
with c2:
    st.button("Example: certified rental", on_click=set_address, args=(EXAMPLE_CERTIFIED,))
with c3:
    st.button("Example: registered, not certified", on_click=set_address, args=(EXAMPLE_NOT_CERTIFIED,))

# ---------------------------------------------------------------- run
if run:
    address = st.session_state.address.strip()
    if not address:
        st.warning("Enter a Detroit address first.")
    else:
        try:
            with st.status("Checking...", expanded=True) as status:
                n_tavily = 0

                def on_event(kind: str, detail: str) -> None:
                    global_count = kind.startswith("Tavily")
                    if global_count:
                        counter.append(1)
                    st.write(f"{ICONS.get(kind, '•')} **{kind}** - {detail}")

                counter: list[int] = []
                result = check_rental(address, model=model, on_event=on_event)
                n_tavily = len(counter)
                status.update(
                    label=f"Done - {n_tavily} Tavily calls in {result.get('seconds', 0):.0f}s",
                    state="complete",
                    expanded=True,
                )

            lookup = result["lookup"]
            kind = lookup["status"]
            text = result["status_text"]
            {"certified": st.success, "expiring": st.warning,
             "registered_only": st.error, "not_found": st.error}.get(kind, st.info)(text)

            certs = lookup.get("certificates") or []
            regs = lookup.get("registrations") or []
            if certs:
                for c in certs:
                    st.markdown(
                        f"**Address:** {c.get('address', 'n/a')}  \n"
                        f"**Neighborhood:** {c.get('neighborhood') or 'n/a'}  \n"
                        f"**Certificate expires:** {fmt_date(c.get('expired_date'))}"
                    )
            elif regs:
                r = regs[0]
                st.markdown(
                    f"**Address:** {r.get('address', 'n/a')}  \n"
                    f"**Registered:** {fmt_date(r.get('issued_date'))}"
                )
            st.caption(f"City data last updated: {lookup.get('cert_data_updated') or 'unknown'}")

            st.markdown(result["answer"])
        except Exception as exc:  # noqa: BLE001
            msg = explain(exc)
            if msg:
                st.error(msg)
            else:
                st.exception(exc)

st.divider()
st.caption(
    "Not legal advice. City data can lag and address formats differ - confirm with BSEED "
    "(Buildings, Safety Engineering & Environmental Dept.)."
)
