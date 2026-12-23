# OrbitalPath Explorer — Agent Guidelines

- **Strict SI Units Internally**: Keep all internal astrodynamics calculations in `engine/astrodynamics.py` in strict SI units (`m`, `kg`, `s`, `m/s`). Convert to display units (`km`, `km/s`, `hours`/`days`) only at the API/UI boundary.
- **Allowlisted Code Inspection**: Only expose Python source functions via `CODE_SNIPPET_ALLOWLIST` in `app.py`. Never pass arbitrary function names or module paths into `inspect.getsourcelines()`.
- **Keep Static Bundle Synchronized**: After editing files under `static/`, `data/curriculum.json`, or any function referenced by `CODE_SNIPPET_ALLOWLIST`, run `.venv/bin/python scripts/build_pages.py` so `docs/` (GitHub Pages) stays synchronized with the FastAPI app.
- **Verify Before Committing**:
  - Tests: `.venv/bin/pytest -v` (all benchmark, Kepler, validation, SQLite, and API tests must pass).
  - Lint / types (when dev tools are installed): `.venv/bin/ruff check .` and `.venv/bin/mypy .`.
- **Clean Runtime State**: Never commit SQLite databases (`data/orbitalpath.db`), virtualenvs (`.venv/`), or secrets/API keys.
