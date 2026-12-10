"""Helpers to describe PROJ operations: clean name, EPSG code(s) of the steps, ballpark test."""

from pyproj.transformer import Transformer

_AXIS = " (with axis order normalized for visualization)"


def clean_name(text: str | None) -> str:
    """Operation description without the axis-order note pyproj appends."""
    return (text or "").replace(_AXIS, "")


def authority(transformer: Transformer) -> str:
    """EPSG codes of the transformation step(s); a concatenated operation lists each step."""
    info = transformer.to_json_dict()
    steps = info.get("steps") or [info]
    codes = [
        f"EPSG:{(step.get('id') or {}).get('code')}"
        for step in steps
        if step.get("type") == "Transformation" and (step.get("id") or {}).get("code")
    ]
    return " + ".join(codes) if codes else "n/a"


def is_ballpark(transformer: Transformer) -> bool:
    """True for PROJ's approximate fallbacks (no real datum shift is applied)."""
    description = transformer.description or ""
    return "ballpark" in description.lower() or "Null geographic" in description
