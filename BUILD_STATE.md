# OrbitalPath Explorer — BUILD_STATE.md

## Current Status
- **Active Phase**: **GitHub Publish & Static Pages Verified (Pushing to `yusrazaid/sop`)**
- **Workspace**: `/Users/zaidabbasi/Downloads/Yusra-SOP`
- **Last Updated**: Dual-mode static client + `docs/` Pages bundle verified (51/51 pytest, 0 console/404 errors)

## Environment & Capability Audit
- **Python Toolchain**: System `/usr/bin/python3` is `3.9.6` (unused). Isolated `.venv` created via `uv venv --python 3.12 .venv` using `cpython-3.12.16-macos-aarch64-none`.
- **Installed Packages (`.venv`)**: `fastapi==0.168.3`, `pydantic==2.14.4`, `uvicorn==0.58.0`, `pytest==8.4.2`, `httpx==0.29.0`.
- **Discovered Skills / Rules**: No workspace `.agents/skills/`, `AGENTS.md`, or `GEMINI.md` present.
- **Discovered MCP Servers**: `~/.gemini/config/mcp_config.json` is empty. Optional recommendations documented in `README.md`.
- **Active Tools Used**: Native Antigravity terminal, file tools, and built-in `browser` subagent for live QA.

## Architecture Decisions
- Zero-build-step stack: FastAPI + Pydantic v2 backend serving static ES6+ vanilla JS, dark-mode Mission Control CSS, and HiDPI HTML5 Canvas.
- Strict SI internal calculations (`m`, `kg`, `s`, `m/s`) converted to display units (`km`, `km/s`, `hours`/`days`) at the API/UI boundary.
- Deterministic offline SQLite persistence (`data/orbitalpath.db`) and offline Evidence Synthesizer (no LLM API keys required).
- Allowlisted live Python source code inspection (`inspect.getsourcelines`) powering "See It in the Code" deep-links.

## Complete File Inventory
- `app.py` — FastAPI backend & static mount
- `engine/__init__.py`, `engine/models.py`, `engine/astrodynamics.py`, `engine/evidence.py`
- `data/curriculum.json` (14 A-Level → University cards, 4 Further Maths)
- `storage/__init__.py`, `storage/trials.py`
- `static/index.html`, `static/styles.css`, `static/canvas_visualizer.js`, `static/curriculum.js`, `static/evidence.js`, `static/app.js`
- `tests/test_astrodynamics.py`, `tests/test_evidence.py`, `tests/test_api.py`
- `requirements.txt`, `pytest.ini`, `README.md`, `BUILD_STATE.md`

## Verified Test & Benchmark Results
- **Automated Suite**: `.venv/bin/pytest -v` → **50 passed, 1 Starlette deprecation warning**.
- **Live Browser QA (`http://127.0.0.1:8008`)**:
  - `0` console errors, `39` network requests, `0` failed requests (`4xx`/`5xx`).
  - Tab 1 Curriculum Map: `14/14` → Further Maths OFF `10/14` → ON `14/14`; live Python code modal & jump to simulator verified.
  - Tab 2 Hohmann Simulator: LEO→GEO LH2/LOX (`3.935 km/s`, `5.26 h`, `+449.8 kg`, **GO**) and RP-1/LOX (`-875.2 kg`, **NO-GO**); Canvas & Show the Math drawer verified.
  - Tab 3 Evidence Builder: side-by-side comparison matrix (`GO → NO-GO`, `ΔI_sp = -139 s`, `Δm_req = +1325.0 kg`, `ΔMargin = -1325.0 kg`); UCAS (`168` words) & SoP (`296` words) synthesized with zero clichés; `.md` and `.json` exports verified.
- **Post-QA Polish**: Fixed indefinite article helper (`"an Earth mission"`) in `engine/evidence.py` and `white-space: nowrap` on `.card-head .small` in `static/styles.css`.
- **Hygiene**: Background QA `uvicorn` server stopped; QA SQLite rows cleared so `data/orbitalpath.db` initializes cleanly on launch.

## Benchmarks
| Mission | Δv₁ (km/s) | Δv₂ (km/s) | Δv_tot (km/s) | Transfer Time | m_req (kg) | Margin (kg / %) | Verdict |
|---|---:|---:|---:|---|---:|---:|---|
| Earth LEO→GEO (LH2/LOX, 450 s) | 2.4566 | 1.4780 | 3.9346 | 5.2566 h | 1,550.2 | +449.8 (+29.0%) | **GO** |
| Earth LEO→GEO (RP-1/LOX, 311 s) | 2.4566 | 1.4780 | 3.9346 | 5.2566 h | 2,875.2 | -875.2 (-30.4%) | **NO-GO** |
| Earth LEO→MEO (Hypergolic, 320 s) | 2.0739 | 1.4342 | 3.5081 | 2.9485 h | 2,681.1 | -281.1 (-10.5%) | **NO-GO** |
| Sun Earth→Mars (LH2/LOX, 450 s) | 2.9447 | 2.6489 | 5.5936 | 258.87 d | 4,176.7 | +623.3 (+14.9%) | **GO** |
