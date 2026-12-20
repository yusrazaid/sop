# OrbitalPath Explorer

- **GitHub Repository**: [https://github.com/yusrazaid/sop](https://github.com/yusrazaid/sop)
- **Live Web App (GitHub Pages)**: [https://yusrazaid.github.io/sop/](https://yusrazaid.github.io/sop/) *(served statically from `docs/` — runs the full SI astrodynamics engine, live Python code inspector, `localStorage` trial logger, and offline Evidence Builder in-browser)*

An interactive, local-first web prototype helping sixth-form (A-Level) **Mathematics**, **Further Mathematics**, **Physics**, and **Computer Science** students bridge classroom concepts to university **Astronautical Engineering** through real astrodynamics simulation and quantitative application portfolio building.

## Features

1. **Interactive Curriculum-to-Engineering Map**
   - 14 filterable topic cards linking **Maths**, **Further Maths** (toggleable depth switch), **Physics**, and **Computer Science** to university **Orbital Mechanics**, **Propulsion**, **GNC**, and **Mission Design**.
   - Every card includes a live **"See It in the Code"** inspector that fetches the real Python source lines from the backend and jumps directly to the matching simulator preset and highlighted math derivation step.

2. **Interactive Hohmann Transfer & Fuel Margin Simulator**
   - Presets for **Earth LEO → GEO** (200 → 35,786 km), **Earth LEO → MEO** (200 → 20,200 km), **Heliocentric Earth → Mars** (1.000 → 1.524 AU), and **Custom Orbit** mode (Earth, Sun, Mars, Moon).
   - Pure SI two-body vis-viva mechanics and Tsiolkovsky rocket equation sizing with selectable engine presets (**RP-1/LOX**, **LH2/LOX**, **Hypergolic**, **Ion**) and mission reserve margin (%).
   - Fail-closed Pydantic v2 validation producing clear, educational error messages for non-physical inputs.
   - HiDPI **HTML5 Canvas** 2D Keplerian transfer visualizer with play/pause/reset, phase scrubber, speed controls (`0.5×`–`5×`), burn callouts, live telemetry HUD, and **Enhanced / True Scale** toggle.
   - Expandable **"Show the Math"** drawer displaying all 9 substituted equations alongside clickable Python function chips.

3. **Simulation-to-SoP / UCAS Evidence Builder**
   - Persists simulation snapshots locally in SQLite (`data/orbitalpath.db`) and compares 2–3 logged iterations side-by-side with exact engineering deltas.
   - Guided reflection inputs (*Hypothesis Tested*, *Key Trade-off Observed*, *A-Level Concept Applied*).
   - Deterministic, **100% offline** Evidence Synthesizer (no LLM API keys required; includes a stubbed `OptionalLLMRefiner` protocol for optional future extension) with **UCAS Personal Statement** vs. **Statement of Purpose** modes, cliché detection, and one-click `.md` / `.json` export.

## Architecture (Zero Build Step)

```text
Yusra-SOP/
├── app.py                     # FastAPI backend + allowlisted live code inspector + static serving
├── engine/
│   ├── models.py              # Pydantic v2 schemas & fail-closed validation
│   ├── astrodynamics.py       # Pure SI vis-viva, Kepler solver, Hohmann & Tsiolkovsky math
│   └── evidence.py            # Offline deterministic UCAS / SoP Evidence Synthesizer
├── data/
│   └── curriculum.json        # 14 A-Level → University module mappings (4 Further Maths)
├── storage/
│   └── trials.py              # Thread-safe SQLite TrialStore
├── static/
│   ├── index.html             # Three-tab Mission Control shell
│   ├── styles.css             # Dark-mode scientific Mission Control CSS
│   ├── canvas_visualizer.js   # HiDPI HTML5 Canvas orbital renderer
│   ├── curriculum.js          # Curriculum Map & Python source modal
│   ├── evidence.js            # Trial logger, comparison matrix & exporter
│   └── app.js                 # Simulator & tab orchestration
├── tests/
│   ├── test_astrodynamics.py  # Benchmark physics, Kepler accuracy & validation tests
│   ├── test_evidence.py       # SQLite persistence & Evidence Synthesizer tests
│   └── test_api.py            # FastAPI TestClient integration tests
├── scripts/
│   └── build_pages.py         # Generates self-contained GitHub Pages bundle into docs/
├── docs/                      # Static GitHub Pages build (relative paths + static_bundle.json)
├── requirements.txt
├── pytest.ini
└── BUILD_STATE.md
```

## Dual-Mode Runtime (GitHub Pages vs. Local FastAPI)

- **Static Web Mode (`docs/`, GitHub Pages)**: Reuses the exact UI and runs SI orbital mechanics, curriculum filtering, pre-extracted Python code snippets (`docs/static_bundle.json`), `localStorage` trial persistence, and offline Evidence Synthesis directly in the browser via `static/api_client.js`. Rebuild after editing Python or `static/` files:
  ```bash
  .venv/bin/python scripts/build_pages.py
  ```
- **Local FastAPI Mode (`app.py`)**: Serves the same UI backed by live FastAPI endpoints, Pydantic v2 validation, dynamic `inspect.getsourcelines()` inspection, and SQLite persistence (`data/orbitalpath.db`).

## Quickstart (Python 3.12+)

> Note: On macOS where system `/usr/bin/python3` may be 3.9, create `.venv` explicitly with Python 3.12 via `uv`.

```bash
# 1. Create isolated Python 3.12 virtual environment and install dependencies
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt

# 2. Launch locally with a single command (use --port 8008 if 8000 is occupied)
.venv/bin/uvicorn app:app --host 127.0.0.1 --port 8000 --reload
```

Open `http://127.0.0.1:8000` (or `http://127.0.0.1:8008` if you passed `--port 8008`).

### Alternative without `uv`

```bash
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app:app --host 127.0.0.1 --port 8000 --reload
```

## Verification & Physics Benchmarks

Run the full unit and API integration suite:

```bash
.venv/bin/pytest -v
```

Latest verified run: **50 passed in 0.51s** (plus live browser QA pass with **0 console errors** and **0 failed network requests**).

### Standard IAU / NASA Constants Used
- $\mu_{\text{Earth}} = 3.986004418 \times 10^{14}\ \text{m}^3/\text{s}^2$
- $R_{\text{Earth}} = 6{,}371\ \text{km}$
- $g_0 = 9.80665\ \text{m/s}^2$

### Verified Benchmark Missions

| Mission | $\Delta v_1$ (km/s) | $\Delta v_2$ (km/s) | $\Delta v_{\text{total}}$ (km/s) | Transfer Time | $m_{\text{req}}$ (+5% res.) | Fuel Margin | Verdict |
|---|---:|---:|---:|---|---:|---:|---|
| Earth LEO (200 km) → GEO (35,786 km), LH2/LOX (450 s) | 2.4566 | 1.4780 | 3.9346 | 5.2566 h | 1,550.2 kg | +449.8 kg (+29.0%) | **GO** |
| Earth LEO (200 km) → GEO (35,786 km), RP-1/LOX (311 s) | 2.4566 | 1.4780 | 3.9346 | 5.2566 h | 2,875.2 kg | -875.2 kg (-30.4%) | **NO-GO** |
| Earth LEO (200 km) → MEO (20,200 km), Hypergolic (320 s) | 2.0739 | 1.4342 | 3.5081 | 2.9485 h | 2,681.1 kg | -281.1 kg (-10.5%) | **NO-GO** |
| Sun Earth (1.000 AU) → Mars (1.524 AU), LH2/LOX (450 s) | 2.9447 | 2.6489 | 5.5936 | 258.87 days | 4,176.7 kg | +623.3 kg (+14.9%) | **GO** |

## Optional Recommended Antigravity MCP Servers & Skills

OrbitalPath Explorer requires **zero** external MCP servers to run. If you extend this project inside Google Antigravity, the following optional servers can speed up iteration:

- **Context7 MCP** (up-to-date FastAPI / Pydantic v2 docs lookup):
  ```bash
  npx -y @upstash/context7-mcp
  ```
- **Chrome DevTools MCP** (automated DOM, console & Lighthouse QA):
  ```bash
  npx -y chrome-devtools-mcp@latest
  ```
- **Playwright MCP** (cross-browser end-to-end assertions):
  ```bash
  npx -y @playwright/mcp@latest
  ```
