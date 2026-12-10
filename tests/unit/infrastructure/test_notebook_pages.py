"""AC63: executed notebooks become static HTML pages without a new dependency (nbformat only)."""

import base64

import pytest

from porphyry_geomodel.infrastructure.site.notebook_pages import (
    index_page,
    notebook_runs,
    render_notebook,
)

nbformat = pytest.importorskip("nbformat")

PNG = base64.b64encode(b"\x89PNG\r\n\x1a\nfake").decode()


def _notebook() -> "nbformat.NotebookNode":
    v4 = nbformat.v4
    markdown = v4.new_markdown_cell("# Title <b>\n\nSome **bold** text.")
    code = v4.new_code_cell("print('<hi>')\nx = 1")
    code.outputs = [
        v4.new_output("stream", name="stdout", text="<hi>\n"),
        v4.new_output("display_data", data={"image/png": PNG, "text/plain": "<Figure>"}),
        v4.new_output(
            "execute_result",
            data={"text/html": "<table><tr><td>7</td></tr></table>", "text/plain": "7"},
            execution_count=2,
        ),
    ]
    failing = v4.new_code_cell("1 / 0")
    failing.outputs = [
        v4.new_output(
            "error",
            ename="ZeroDivisionError",
            evalue="division by zero",
            traceback=["\x1b[31mZeroDivisionError\x1b[0m: division by zero"],
        )
    ]
    return v4.new_notebook(cells=[markdown, code, failing])


def test_markdown_code_and_outputs_are_rendered_and_escaped() -> None:
    page = render_notebook(_notebook(), "Notebook one")
    assert "<h1" in page
    assert "<strong>bold</strong>" in page
    assert "&lt;b&gt;" in page  # the markdown cell is escaped, never trusted
    assert "print(&#x27;&lt;hi&gt;&#x27;)" in page  # the source code is escaped
    assert "&lt;hi&gt;\n" in page  # stream output
    assert f"data:image/png;base64,{PNG}" in page
    assert "<table><tr><td>7</td></tr></table>" in page  # HTML output of our own execution
    assert "ZeroDivisionError" in page
    assert "\x1b" not in page  # ANSI colours of the traceback are stripped


def test_every_page_says_the_data_are_synthetic() -> None:
    page = render_notebook(_notebook(), "Notebook one")
    assert "Synthetic data" in page
    assert "fictional location" in page


def test_the_index_links_each_page_and_names_its_run() -> None:
    index = index_page(
        [
            ("01_drillhole_qaqc", "Drillhole QA/QC", ("configs/ci-small.yaml",)),
            ("02_x", "Model", ("configs/default.yaml",)),
        ]
    )
    assert 'href="01_drillhole_qaqc.html"' in index
    assert "Drillhole QA/QC" in index
    assert "configs/ci-small.yaml" in index
    assert "configs/default.yaml" in index


def test_every_page_names_the_configuration_it_runs() -> None:
    """Spec 004 AC76: a page whose numbers come from another run than the README says so."""
    nb = _notebook()
    nb.cells.insert(
        1, nbformat.v4.new_code_cell('s = Settings.from_yaml(Path("configs/ci-small.yaml"))')
    )
    assert notebook_runs(nb) == ("configs/ci-small.yaml",)
    page = render_notebook(nb, "Small run")
    assert "Run: configs/ci-small.yaml" in page
    assert "not the run of the README" in page
    joined = _notebook()  # the path built with pathlib, as the training notebooks do
    joined.cells.insert(1, nbformat.v4.new_code_cell('cfg = ROOT / "configs" / "ci-small.yaml"'))
    assert notebook_runs(joined) == ("configs/ci-small.yaml",)
    default = _notebook()
    default.cells.insert(1, nbformat.v4.new_code_cell('CONFIG = "configs/default.yaml"'))
    assert "Run: configs/default.yaml, the run of the README" in render_notebook(default, "D")
    assert "Run: not named in the notebook" in render_notebook(_notebook(), "None")
