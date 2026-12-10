"""Honest count of the export formats: distinct formats, plus header profiles of the drillhole CSV.

The nine exporters registered in the container are six distinct formats; the four drillhole CSV
exporters share one format and differ only in header names and dip sign (AC79). Every document
quotes these numbers, and a test derives them from the registered exporters.
"""

from collections.abc import Iterable

from porphyry_geomodel.infrastructure.interop.drillhole_csv import PROFILES

#: Distinct formats, in the order the documents list them.
DISTINCT_FORMATS = ("csv", "omf", "dxf", "gocad-tsurf", "surpac", "block-csv")
#: Package-specific header profiles of the drillhole CSV (Leapfrog, Micromine, Datamine, Surpac).
DRILLHOLE_CSV_PROFILES = len(PROFILES)


def distinct_format_names(format_names: Iterable[str]) -> tuple[str, ...]:
    """Collapse the registered ``format_name`` values (``csv-<package>``) to distinct formats."""
    seen: dict[str, None] = {}
    for name in format_names:
        seen.setdefault("csv" if name.startswith("csv-") else name, None)
    return tuple(seen)


def format_summary(format_names: Iterable[str]) -> str:
    """One honest line: distinct formats, then the drillhole CSV header profiles."""
    names = list(format_names)
    profiles = sum(1 for n in names if n.startswith("csv-"))
    return (
        f"{len(distinct_format_names(names))} distinct formats plus "
        f"{profiles} drillhole CSV header profiles"
    )
