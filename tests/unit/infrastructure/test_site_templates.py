"""Site templates make no literal claim that belongs to a run (spec 005 B, AC91)."""

import re
from pathlib import Path

import pytest
from jinja2 import Environment, PackageLoader, select_autoescape

from porphyry_geomodel.infrastructure.site import builder
from porphyry_geomodel.infrastructure.site.facts import (
    BlindResult,
    InjectedDetection,
    SiteFacts,
    TypeDetection,
)

TEMPLATES = sorted((Path(builder.__file__).parent / "templates").glob("*.j2"))

#: Phrases that state a detection result as a fact; the value must come from the run.
CLAIMS = [
    (r"\ball\b[^<{]{0,40}\bdetected\b", "'all ... detected'"),
    (r"\b\d+\s+(?:injected\s+)?(?:data\s+)?defects?\b", "a literal defect count"),
    (r"\b\d+\s+(?:of\s+\d+\s+)?(?:defect\s+)?types\b", "a literal number of defect types"),
    (r"\brecall\b[^<{]{0,20}\d", "a literal recall"),
    (r"\bfalse positives?\b[^<{]{0,12}\b\d", "a literal false-positive count"),
]


def _text(path: Path) -> str:
    return re.sub(r"\{#.*?#\}", "", path.read_text(encoding="utf-8"), flags=re.S)


def test_the_templates_exist() -> None:
    assert {p.name for p in TEMPLATES} >= {"index.html.j2", "map.html.j2", "report.html.j2"}


@pytest.mark.parametrize("path", TEMPLATES, ids=lambda p: p.name)
@pytest.mark.parametrize(("pattern", "what"), CLAIMS, ids=[w for _, w in CLAIMS])
def test_no_template_hard_codes_a_defect_claim(path: Path, pattern: str, what: str) -> None:
    # Jinja expressions are removed first: a number that is printed from a variable is the point.
    literal = re.sub(r"\{\{.*?\}\}|\{%.*?%\}", " ", _text(path), flags=re.S | re.I)
    hits = re.findall(pattern, literal, flags=re.I)
    assert not hits, f"{path.name} states {what}: {hits[:2]}"


def test_the_viewer_and_the_home_page_hold_no_literal_run_values() -> None:
    """The mean-gate tolerance and the shell level are read from the run, not typed."""
    index = _text(Path(builder.__file__).parent / "templates" / "index.html.j2")
    assert not re.search(r"within\s+\d+\s*%", index)
    viewer = _text(Path(builder.__file__).parent / "templates" / "viewer.html.j2")
    assert not re.search(r"is the\s+[0-9.]+\s*%\s+iso", viewer)
    map_page = _text(Path(builder.__file__).parent / "templates" / "map.html.j2")
    assert not re.search(r"contours\s*\(\s*[0-9.]+\s*/", map_page)


def _render(facts: SiteFacts) -> str:
    env = Environment(
        loader=PackageLoader("porphyry_geomodel.infrastructure.site", "templates"),
        autoescape=select_autoescape(["html", "j2"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )
    env.filters["sig"] = lambda v, n=2: f"{v:.{n}g}"
    links = builder.SiteLinks("r", "s", "a", "g", "l")
    return env.get_template("index.html.j2").render(
        facts=facts, figures=[], hero="", links=links, nav=builder.NAV, page="home",
        title="t", built_on="d", run="configs/x.yaml", run_note="n", wide=False,
    )  # fmt: skip


def _detection(found: int) -> InjectedDetection:
    return InjectedDetection((TypeDetection("a", 4, found), TypeDetection("b", 3, 3)))


def test_the_home_page_prints_the_computed_detection_and_blind_claims() -> None:
    facts = SiteFacts(
        n_holes=10,
        n_samples=100,
        n_qc_samples=20,
        detection=_detection(4),
        blind=BlindResult(61, 87, 0, 29, "configs/x.yaml"),
    )
    html = _render(facts)
    assert "all 7 injected defects of 2 types found by rules written for those types" in html
    assert "blind set: 61 of 87 found (70 %), 0 false positives" in html


def test_the_home_page_does_not_say_all_when_some_were_missed() -> None:
    html = _render(SiteFacts(n_holes=10, n_samples=100, n_qc_samples=20, detection=_detection(2)))
    assert "5 of 7 injected defects of 2 types found by rules written for those types" in html
    assert "all 7" not in html


def test_without_a_blind_run_the_home_page_says_so() -> None:
    html = _render(SiteFacts(n_holes=10, n_samples=100, n_qc_samples=20, detection=_detection(4)))
    assert "blind set: not run for this build" in html
