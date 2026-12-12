# Detroit Rental Check — file map

Purpose: address in -> City of Detroit rental-compliance status + Claude/Tavily-written, cited next steps for the renter.

## Files
- `rental_check.py`: the engine and CLI. `lookup_rental()` (ArcGIS city data), `run_tool()` (Tavily search/extract), `check_rental()` (Claude tool-use loop), `main()` (argparse CLI).
- `app.py`: Streamlit UI with the live activity log. Calls `check_rental()`; owns no business logic.
- `PRD.md`: requirements, discovery, decision, build phases.
- `README.md`: judge-facing doc. Keep file/function names in its table in sync with the code.
- `pyproject.toml` / `uv.lock`: dependencies (managed by uv).
- `.env.example`: key names only. Real keys go in `.env`.
- `docs/`: `screenshot.png` and other assets.

## Run
- `uv sync`
- `uv run streamlit run app.py`
- `uv run rental_check.py "17189 Wisconsin St"`
- `uv run rental_check.py --lookup-only "17189 Wisconsin St"` (no API keys)

## Conventions
- Never commit `.env`; never read it.
- Every factual claim in answers must cite a URL; flag conflicting or stale sources.
- Do not add frameworks (no LangChain etc.); plain `anthropic` + `tavily-python`.
- Default model `claude-sonnet-5-5`; keep the `--model` switch.
- Not legal advice; keep the caveats.
