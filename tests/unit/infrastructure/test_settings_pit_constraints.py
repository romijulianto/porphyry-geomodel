"""Spec 005 AC85: which GIS layers constrain the pit shell, in which order, and from where."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from porphyry_geomodel.interfaces import pit_container
from porphyry_geomodel.interfaces.estimation_settings import PitSettings
from tests.conftest import small_settings

ORDER = ("permit", "protection_forest", "river_buffer", "neighbour_permit")


def test_the_four_constraints_apply_in_the_stated_order_by_default() -> None:
    assert PitSettings().constraints == ORDER


def test_an_unknown_or_repeated_constraint_is_refused() -> None:
    with pytest.raises(ValidationError):
        PitSettings(constraints=("permit", "national_park"))  # type: ignore[arg-type]
    with pytest.raises(ValidationError, match="more than once"):
        PitSettings(constraints=("permit", "permit"))


def test_constraint_zones_come_from_the_permit_and_the_overlays(tmp_path: Path) -> None:
    s = small_settings(tmp_path)
    zones = pit_container.constraint_zones(s)
    assert [z.key for z in zones] == list(ORDER)
    by_key = {z.key: z for z in zones}
    assert by_key["permit"].mode == "outside"
    assert all(by_key[k].mode == "inside" for k in ORDER[1:])
    o = s.gis.overlays
    # only the protection forest, where open-pit mining is prohibited, not the production forests
    assert len(by_key["protection_forest"].rings) == sum(
        z.ppkh_status == "OPEN_PIT_PROHIBITED" for z in o.forest
    )
    assert len(by_key["river_buffer"].rings) == sum(z.code == "PROT" for z in o.spatial_plan)
    assert len(by_key["neighbour_permit"].rings) == len(o.neighbour)
    assert "38" in by_key["protection_forest"].basis  # UU 41/1999 Pasal 38(4)
    assert "illustrative" in by_key["river_buffer"].basis


def test_no_constraint_source_when_the_list_is_empty(tmp_path: Path) -> None:
    s = small_settings(tmp_path)
    r = s.estimation.resource
    empty = s.model_copy(
        update={
            "estimation": s.estimation.model_copy(
                update={
                    "resource": r.model_copy(
                        update={"pit": r.pit.model_copy(update={"constraints": ()})}
                    )
                }
            )
        }
    )
    assert pit_container.build_pit_constraints(empty) is None
    assert pit_container.build_pit_constraints(s) is not None


def test_the_shell_layers_measure_every_constraint_even_when_fewer_apply(tmp_path: Path) -> None:
    s = small_settings(tmp_path)
    pit = s.estimation.resource.pit.model_copy(update={"constraints": ("permit",)})
    resource = s.estimation.resource.model_copy(update={"pit": pit})
    s = s.model_copy(update={"estimation": s.estimation.model_copy(update={"resource": resource})})
    builder = pit_container.build_pit_shell_layers(s)
    assert [z.key for z in builder.zones] == list(ORDER)
    assert builder.execute() == []  # no report has run in this folder
    assert pit_container.pit_shells_path(s).name == "pit_shells.npz"


def test_the_river_buffer_codes_are_shared_with_the_mine_grid_export(tmp_path: Path) -> None:
    """Integration of workstreams A and B: one setting names the river-buffer zones.

    The pit constraint and the mine-grid export (``gis.mine_grid.river_buffer_codes``) read the
    same list, so the shell is limited by the polygons a mine geologist receives.
    """
    s = small_settings(tmp_path)
    default = pit_container.constraint_zones(s, ["river_buffer"])[0]
    assert default.rings
    grid = s.gis.mine_grid.model_copy(update={"river_buffer_codes": ["NO_SUCH_CODE"]})
    other = s.model_copy(update={"gis": s.gis.model_copy(update={"mine_grid": grid})})
    assert pit_container.constraint_zones(other, ["river_buffer"])[0].rings == ()
