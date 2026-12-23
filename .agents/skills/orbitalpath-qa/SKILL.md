---
name: orbitalpath-qa
description: >-
  Run automated physics benchmarks, lint/typecheck, regenerate the static
  GitHub Pages bundle, and perform live FastAPI and browser QA for OrbitalPath
  Explorer. Use when modifying astrodynamics math, API endpoints, curriculum
  cards, trial persistence, or static UI assets.
---

# OrbitalPath Explorer QA Workflow

Run commands from the repository root (`yusrazaid/sop`).

## 1. Automated Verification

```bash
.venv/bin/pytest -v
.venv/bin/ruff check .
.venv/bin/mypy .
```

## 2. Rebuild Static GitHub Pages Bundle (`docs/`)

Whenever `static/`, `data/curriculum.json`, or any allowlisted function in `app.py` (`CODE_SNIPPET_ALLOWLIST`) changes:

```bash
.venv/bin/python scripts/build_pages.py
git status --short
```

## 3. Live FastAPI & Browser QA

Start the server (or use the auto-started terminal on port `8000`):

```bash
.venv/bin/uvicorn app:app --host 127.0.0.1 --port 8008 --reload
```

- Check `GET /api/health` returns `{"status":"ok","service":"orbitalpath-explorer"}`.
- Check `GET /api/curriculum` returns `14` cards (`10` when `include_further_maths=false`).
- Use `chrome-devtools` or `playwright` MCP to verify:
  - `0` console errors and `0` failed (`4xx`/`5xx`) network requests.
  - **Tab 1 (Curriculum Map)**: Further Maths toggle, live Python code inspector modal, and simulator deep-link.
  - **Tab 2 (Hohmann Simulator)**: `LEO→GEO` LH2/LOX (`GO`) vs. RP-1/LOX (`NO-GO`), HiDPI HTML5 Canvas animation, and "Show the Math" drawer.
  - **Tab 3 (Evidence Builder)**: multi-trial comparison matrix, UCAS / SoP synthesis modes, cliché detection, and `.md`/`.json` export.
- Use `orbitalpath-sqlite` MCP to inspect `data/orbitalpath.db` when debugging persistence, and delete any temporary QA rows afterwards.
