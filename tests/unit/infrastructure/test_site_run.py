"""The site says which run built it, and never mixes two runs silently (spec 004 AC76)."""

from porphyry_geomodel.infrastructure.site.builder import QUOTED_RUN, run_note


def test_a_site_built_from_the_quoted_run_says_everything_is_one_run() -> None:
    note = run_note(QUOTED_RUN)
    assert QUOTED_RUN == "configs/default.yaml"
    assert "one run" in note
    assert "README" in note
    assert "differ" not in note


def test_a_site_built_from_another_run_says_the_method_text_differs() -> None:
    note = run_note("configs/ci-small.yaml")
    assert "configs/ci-small.yaml" in note
    assert QUOTED_RUN in note
    assert "differ" in note


def test_windows_and_absolute_paths_name_the_same_run() -> None:
    assert run_note("configs\\default.yaml") == run_note(QUOTED_RUN)
    assert run_note("C:\\work\\repo\\configs\\default.yaml") == run_note(QUOTED_RUN)
