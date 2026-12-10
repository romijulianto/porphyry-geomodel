"""Executed notebooks as static HTML pages (AC63), with no dependency beyond ``nbformat``.

``nbconvert`` is not a dependency of the project, so this is a small renderer for what the
training notebooks contain: Markdown cells (through the report converter, which escapes
everything), code cells (escaped), stream text, plain text, PNG images, HTML tables produced by
our own execution, and errors. Notebooks are stored without outputs in git (TD-004); the pages
are produced from a fresh execution (``nbclient``) in the Pages build.
"""

import html
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from porphyry_geomodel.infrastructure.site.markdown import render

_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
BANNER = "Synthetic data: every number comes from a generated deposit at a fictional location."
README_RUN = "configs/default.yaml"  # the run of the README, the report and the site pages
# "configs/x.yaml" in a string, or a pathlib join such as ROOT / "configs" / "x.yaml"
_CONFIG = re.compile(r"""configs["']?\s*/\s*["']?([\w.-]+\.ya?ml)""")
_CSS = """
body{font:16px/1.5 system-ui,sans-serif;max-width:60rem;margin:2rem auto;padding:0 1rem;color:#1b1b1b}
.banner{background:#fff4d6;border:1px solid #e0c060;padding:.4rem .8rem;border-radius:4px}
pre{background:#f5f5f5;padding:.6rem .8rem;overflow-x:auto;border-radius:4px}
.cell-in{border-left:3px solid #4a7bd0;margin:1rem 0}
.cell-out{border-left:3px solid #aaa;margin:0 0 1rem 0;padding-left:.2rem}
.err{background:#fde8e8}
img{max-width:100%}
table{border-collapse:collapse}td,th{border:1px solid #ccc;padding:.15rem .5rem}
"""


def _text(value: Any) -> str:
    return "".join(value) if isinstance(value, list | tuple) else str(value)


def _output(out: Any) -> str:
    kind = out.get("output_type")
    if kind == "stream":
        return f"<pre>{html.escape(_text(out.get('text', '')))}</pre>"
    if kind == "error":
        trace = _ANSI.sub("", "\n".join(out.get("traceback", [])))
        return f'<pre class="err">{html.escape(trace)}</pre>'
    data = out.get("data", {})
    if "image/png" in data:
        png = _text(data["image/png"]).replace("\n", "")
        return f'<img alt="notebook figure" src="data:image/png;base64,{png}">'
    if "text/html" in data:
        return _text(data["text/html"])  # produced by executing our own notebooks
    if "text/plain" in data:
        return f"<pre>{html.escape(_text(data['text/plain']))}</pre>"
    return ""


def notebook_runs(nb: Any) -> tuple[str, ...]:
    """The configuration files the code cells of a notebook name, in order of first use."""
    found: list[str] = []
    for cell in nb.cells:
        if cell.cell_type == "code":
            for name in _CONFIG.findall(_text(cell.get("source", ""))):
                if f"configs/{name}" not in found:
                    found.append(f"configs/{name}")
    return tuple(found)


def _run_line(runs: Sequence[str]) -> str:
    """Which run the numbers of a page come from (spec 004 AC76)."""
    if not runs:
        return "Run: not named in the notebook."
    if tuple(runs) == (README_RUN,):
        return f"Run: {README_RUN}, the run of the README and the report."
    return (
        f"Run: {', '.join(runs)}, executed in the notebook when the site was built; "
        f"its numbers are not the run of the README ({README_RUN})."
    )


def render_notebook(nb: Any, title: str) -> str:
    """One standalone HTML page for an executed notebook."""
    parts = [
        "<!doctype html><html lang=en><meta charset=utf-8>",
        f"<title>{html.escape(title)}</title><style>{_CSS}</style>",
        f'<p class="banner">Synthetic data, fictional location. {html.escape(BANNER)}</p>',
        f'<p class="run">{html.escape(_run_line(notebook_runs(nb)))}</p>',
        '<p><a href="index.html">All notebooks</a></p>',
    ]
    for cell in nb.cells:
        source = _text(cell.get("source", ""))
        if cell.cell_type == "markdown":
            parts.append(render(source))
        elif cell.cell_type == "code":
            parts.append(f'<div class="cell-in"><pre>{html.escape(source)}</pre></div>')
            outputs = "".join(_output(o) for o in cell.get("outputs", []))
            if outputs:
                parts.append(f'<div class="cell-out">{outputs}</div>')
    return "\n".join(parts) + "\n"


def index_page(pages: Sequence[tuple[str, str, Sequence[str]]]) -> str:
    """The list page: ``(file stem, title, configurations run)`` per executed notebook."""
    items = "".join(
        f'<li><a href="{html.escape(stem)}.html">{html.escape(title)}</a> '
        f"({html.escape(', '.join(runs) or 'run not named')})</li>"
        for stem, title, runs in pages
    )
    return (
        "<!doctype html><html lang=en><meta charset=utf-8><title>Notebooks</title>"
        f"<style>{_CSS}</style>"
        f'<p class="banner">Synthetic data, fictional location. {html.escape(BANNER)}</p>'
        f"<h1>Training notebooks, executed</h1><ul>{items}</ul>\n"
    )


def publish_notebooks(sources: Sequence[Path], out_dir: Path, root: Path) -> list[Path]:
    """Execute each notebook with ``root`` as working directory and write the pages and an index."""
    import asyncio
    import sys

    import nbformat
    from nbclient import NotebookClient

    if sys.platform == "win32":  # pyzmq needs the selector loop on Windows
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    pages: list[tuple[str, str, Sequence[str]]] = []
    for path in sources:
        nb = nbformat.read(path, as_version=4)
        NotebookClient(
            nb, timeout=900, kernel_name="python3", resources={"metadata": {"path": str(root)}}
        ).execute()
        first = next((c for c in nb.cells if c.cell_type == "markdown"), None)
        title = _text(first.source).splitlines()[0].lstrip("# ").strip() if first else path.stem
        target = out_dir / f"{path.stem}.html"
        target.write_text(render_notebook(nb, title), encoding="utf-8", newline="\n")
        written.append(target)
        pages.append((path.stem, title, notebook_runs(nb)))
    index = out_dir / "index.html"
    index.write_text(index_page(pages), encoding="utf-8", newline="\n")
    return [index, *written]
