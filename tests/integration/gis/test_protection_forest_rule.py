"""The protection-forest (Hutan Lindung) overlay codes the rule of UU 41/1999 Pasal 38(4).

The law prohibits open-pit mining in protection forest; PP 23/2021 Pasal 92(1)(b) allows only
underground mining there, under a forest-area use approval (PPKH). The overlay, its code list
and the map legend must therefore not say "no mining".
"""

import csv
from importlib.resources import files

from porphyry_geomodel.infrastructure.maps.figures import FOREST_STYLES
from porphyry_geomodel.interfaces.gis_settings import OverlaySettings


def test_the_configured_protection_forest_zone_carries_the_open_pit_rule() -> None:
    hl = [z for z in OverlaySettings().forest if z.code == "HL"]
    assert hl
    for zone in hl:
        assert zone.ppkh_status == "OPEN_PIT_PROHIBITED"
        assert "open-pit mining prohibited" in zone.name
        assert "no mining" not in zone.name


def test_the_code_list_and_the_legend_state_the_open_pit_rule() -> None:
    text = files("porphyry_geomodel.standards").joinpath("ppkh_status.csv").read_text("utf-8")
    codes = {row["code"]: row["description"] for row in csv.DictReader(text.splitlines())}
    assert "NOT_PERMITTED" not in codes
    assert "Pasal 38(4)" in codes["OPEN_PIT_PROHIBITED"]
    legend = {code: label for code, _, _, label in FOREST_STYLES}
    assert "open-pit mining prohibited" in legend["HL"]
    assert "no mining" not in legend["HL"]
