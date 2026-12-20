"""Build a self-contained static GitHub Pages bundle into docs/.

Run with:
    .venv/bin/python scripts/build_pages.py
"""

from __future__ import annotations

import inspect
import json
import shutil
import sys
from dataclasses import asdict
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from app import CODE_SNIPPET_ALLOWLIST, _load_curriculum  # noqa: E402
from engine import astrodynamics  # noqa: E402

STATIC_DIR = BASE_DIR / "static"
DOCS_DIR = BASE_DIR / "docs"

COPY_ASSETS = (
    "styles.css",
    "api_client.js",
    "canvas_visualizer.js",
    "curriculum.js",
    "evidence.js",
    "app.js",
)


def build_pages() -> None:
    if DOCS_DIR.exists():
        shutil.rmtree(DOCS_DIR)
    DOCS_DIR.mkdir(parents=True, exist_ok=True)

    # Bypass Jekyll processing so dotfiles and JSON assets serve directly
    (DOCS_DIR / ".nojekyll").write_text("", encoding="utf-8")

    # Copy CSS/JS assets verbatim
    for filename in COPY_ASSETS:
        shutil.copy2(STATIC_DIR / filename, DOCS_DIR / filename)

    # Rewrite index.html for static subpath hosting (e.g., https://<user>.github.io/sop/)
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    html = html.replace('data-runtime="api"', 'data-runtime="static"')
    html = html.replace('href="/static/', 'href="./')
    html = html.replace('src="/static/', 'src="./')
    html = html.replace("SI · LOCAL API", "SI · STATIC WEB")
    (DOCS_DIR / "index.html").write_text(html, encoding="utf-8")

    # Extract presets, curriculum cards, and real Python code snippets
    bodies = {
        body_id: {
            **asdict(body),
            "radius_km": body.radius_m / 1000.0,
        }
        for body_id, body in astrodynamics.CENTRAL_BODIES.items()
    }
    presets = {
        "central_bodies": bodies,
        "engine_presets": astrodynamics.ENGINE_PRESETS,
        "mission_presets": astrodynamics.MISSION_PRESETS,
        "constants": {
            "g0_m_s2": astrodynamics.G0_M_S2,
            "au_km": astrodynamics.AU_M / 1000.0,
            "earth_mu_m3_s2": astrodynamics.CENTRAL_BODIES["earth"].mu_m3_s2,
            "earth_radius_km": astrodynamics.CENTRAL_BODIES["earth"].radius_m / 1000.0,
        },
    }

    code_snippets: dict[str, dict[str, object]] = {}
    for fn_name, fn in CODE_SNIPPET_ALLOWLIST.items():
        source_file = Path(inspect.getsourcefile(fn) or "").resolve()
        try:
            rel_path = source_file.relative_to(BASE_DIR).as_posix()
        except ValueError:
            rel_path = source_file.name
        lines, start_line = inspect.getsourcelines(fn)
        code_snippets[fn_name] = {
            "function_name": fn_name,
            "file_path": rel_path,
            "start_line": start_line,
            "end_line": start_line + len(lines) - 1,
            "docstring": inspect.getdoc(fn) or "",
            "source": "".join(lines),
        }

    bundle = {
        "presets": presets,
        "curriculum": _load_curriculum(),
        "code_snippets": code_snippets,
    }
    (DOCS_DIR / "static_bundle.json").write_text(
        json.dumps(bundle, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(
        f"Built docs/ with {len(COPY_ASSETS)} assets, "
        f"{len(bundle['curriculum'])} curriculum cards, and "
        f"{len(code_snippets)} Python code snippets."
    )


if __name__ == "__main__":
    build_pages()
