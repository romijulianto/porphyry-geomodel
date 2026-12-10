"""Contact picking and orientation derivation from drillhole logs."""

import numpy as np

from porphyry_geomodel.domain.desurvey import desurvey
from porphyry_geomodel.domain.drillhole import Collar, Drillhole, LithologyInterval, SurveyStation
from porphyry_geomodel.domain.structural import (
    Contact,
    FaultSurface,
    StructuralParams,
    build_structural_inputs,
    fit_plane,
    pick_contacts,
)


def _hole(hole_id, x, y, z, az, dip, logs, depth):  # type: ignore[no-untyped-def]
    collar = Collar(hole_id, x, y, z, depth)
    liths = [LithologyInterval(hole_id, a, b, lith, weath) for a, b, lith, weath in logs]
    hole = Drillhole.create(collar, [SurveyStation(hole_id, 0.0, az, dip)], [], liths)
    return hole, desurvey((x, y, z), [0.0], [az], [dip])


def test_contact_position_direction_and_sides() -> None:
    hole, trace = _hole(
        "H1", 100.0, 200.0, 1400.0, 0.0, -90.0,
        [(0, 10, "AND", "LCH"), (10, 20, "POR", "HYP")], 20.0,
    )  # fmt: skip
    (c,) = pick_contacts(hole, trace, "lithology")
    assert (c.above, c.below) == ("AND", "POR")
    assert np.allclose(c.xyz, (100.0, 200.0, 1390.0))
    assert np.allclose(c.direction, (0.0, 0.0, -1.0))
    (w,) = pick_contacts(hole, trace, "weathering")
    assert (w.above, w.below) == ("LCH", "HYP")


def test_same_unit_runs_are_merged_and_log_gaps_are_not_contacts() -> None:
    hole, trace = _hole(
        "H1", 0.0, 0.0, 1400.0, 0.0, -90.0,
        [(0, 5, "AND", "LCH"), (5, 10, "AND", "OXD"), (12, 20, "POR", "OXD")], 20.0,
    )  # fmt: skip
    assert pick_contacts(hole, trace, "lithology") == []
    assert len(pick_contacts(hole, trace, "weathering")) == 1  # LCH to OXD only


def test_logging_slivers_are_not_picked_as_contacts() -> None:
    """A run thinner than ``min_run_m`` (a mis-logged piece next to a contact) is absorbed.

    Without the filter the sliver adds two false contacts and the model gains a surface the
    deposit does not have; the real contact stays where the long runs meet.
    """
    hole, trace = _hole(
        "H1", 0.0, 0.0, 1400.0, 0.0, -90.0,
        [(0, 20, "AND", "HYP"), (20, 21, "POR", "HYP"), (21, 24, "AND", "HYP"), (24, 60, "POR", "HYP")],
        60.0,
    )  # fmt: skip
    assert len(pick_contacts(hole, trace, "lithology")) == 3  # no filter: sliver and its two edges
    (c,) = pick_contacts(hole, trace, "lithology", min_run_m=4.0)
    assert (c.above, c.below) == ("AND", "POR")
    assert np.allclose(c.xyz, (0.0, 0.0, 1400.0 - 24.0))  # the contact that has 36 m of POR below


def test_a_thin_dyke_is_not_removed_by_the_sliver_filter() -> None:
    hole, trace = _hole(
        "H1", 0.0, 0.0, 1400.0, 0.0, -90.0,
        [(0, 20, "AND", "HYP"), (20, 32, "DYK", "HYP"), (32, 60, "AND", "HYP")], 60.0,
    )  # fmt: skip
    assert len(pick_contacts(hole, trace, "lithology", min_run_m=4.0)) == 2


def test_host_contact_orientation_is_the_fitted_plane_pointing_up() -> None:
    contacts = []
    for i, (x, y) in enumerate([(0, 0), (80, 0), (0, 80), (80, 80), (40, 40)]):
        z = 1300.0 + 0.1 * x  # plane dipping gently to the west, normal tilted east
        contacts.append(Contact(f"H{i}", 50.0, (x, y, z), (0, 0, -1), "VCL", "AND"))
    inputs = build_structural_inputs(
        contacts, [], np.array([[0.0, 0.0, 1400.0]]), np.array([[0, 0, 1300.0], [80, 80, 1250.0]]),
        StructuralParams(),
    )  # fmt: skip
    assert inputs.host is not None
    gradient = inputs.host.orientations[0, 3:]
    assert gradient[2] > 0
    assert np.allclose(gradient, np.array([-0.1, 0.0, 1.0]) / np.hypot(0.1, 1.0), atol=1e-9)
    assert inputs.stock is None
    assert inputs.dyke_lower is None


def test_dyke_walls_are_split_by_the_direction_the_hole_crosses_them() -> None:
    east = (1.0, 0.0, 0.0)
    contacts = []
    for i, (y, z) in enumerate([(0.0, 1300.0), (60.0, 1340.0), (120.0, 1290.0)]):
        contacts.append(Contact(f"H{i}", 10.0, (100.0, y, z), east, "AND", "DYK"))
        contacts.append(Contact(f"H{i}", 25.0, (115.0, y, z), east, "DYK", "AND"))
    # a hole heading west crosses the same walls in the opposite order
    contacts.append(Contact("W", 5.0, (115.0, 30.0, 1320.0), (-1.0, 0.0, 0.0), "AND", "DYK"))
    contacts.append(Contact("W", 20.0, (100.0, 30.0, 1320.0), (-1.0, 0.0, 0.0), "DYK", "AND"))
    inputs = build_structural_inputs(
        contacts, [], np.array([[0.0, 0.0, 1400.0]]), np.array([[90, 0, 1200.0], [120, 120, 1300.0]]),
        StructuralParams(),
    )  # fmt: skip
    assert inputs.dyke_lower is not None
    assert inputs.dyke_upper is not None
    assert np.allclose(inputs.dyke_lower.points[:, 0], 100.0)
    assert np.allclose(inputs.dyke_upper.points[:, 0], 115.0)
    assert np.allclose(inputs.dyke_lower.orientations[0, 3:], (1.0, 0.0, 0.0), atol=1e-6)


def test_stock_orientations_point_into_the_body() -> None:
    rng = np.random.default_rng(3)
    centre = np.array([0.0, 0.0, 1200.0])
    contacts = []
    for i in range(40):
        u = rng.normal(size=3)
        u /= np.linalg.norm(u)
        p = centre + 60.0 * u
        # a vertical hole enters the sphere on its upper half and leaves on its lower half
        upper = u[2] > 0
        contacts.append(
            Contact(
                f"H{i}",
                10.0,
                (p[0], p[1], p[2]),
                (0, 0, -1),
                "AND" if upper else "POR",
                "POR" if upper else "AND",
            )
        )
    inputs = build_structural_inputs(
        contacts, [], np.array([[0.0, 0.0, 1400.0]]), np.array([[0, 0, 1100.0], [5, 5, 1300.0]]),
        StructuralParams(stock_neighbours=6),
    )  # fmt: skip
    assert inputs.stock is not None
    pts, ori = inputs.stock.points, inputs.stock.orientations
    inward = (centre - pts) / np.linalg.norm(centre - pts, axis=1)[:, None]
    assert (np.einsum("ij,ij->i", ori[:, 3:], inward) > 0).mean() > 0.9
    assert np.allclose(np.linalg.norm(ori[:, 3:], axis=1), 1.0)


def test_weathering_bases_cover_skipped_zones_and_extent_has_padding() -> None:
    contacts = [
        Contact("H", 10.0, (0, 0, 1390.0), (0, 0, -1), "LCH", "SUP"),  # OXD absent
        Contact("H", 50.0, (0, 0, 1350.0), (0, 0, -1), "SUP", "HYP"),
    ]
    inputs = build_structural_inputs(
        [], contacts, np.array([[0.0, 0.0, 1400.0]]), np.array([[0, 0, 1300.0]]),
        StructuralParams(padding_m=100.0, z_padding_m=50.0),
    )  # fmt: skip
    bases = inputs.weathering_bases
    assert len(bases["LCH"]) == 1
    assert len(bases["OXD"]) == 1  # the leached cap ends where the supergene starts
    assert len(bases["SUP"]) == 1
    assert inputs.extent[0] == -100.0
    assert inputs.extent[4] == 1250.0
    assert inputs.extent[5] == 1450.0


def test_fit_plane_needs_three_points() -> None:
    centre, normal = fit_plane(np.array([[0, 0, 5.0], [1, 0, 5.0], [0, 1, 5.0], [1, 1, 5.0]]))
    assert np.isclose(abs(normal[2]), 1.0)
    assert np.isclose(centre[2], 5.0)


def _scattered_host(n: int = 30) -> list[Contact]:
    rng = np.random.default_rng(5)
    contacts = []
    for i in range(n):
        x, y = rng.uniform(0.0, 400.0, 2)
        z = 1300.0 + 0.1 * x + rng.normal(0.0, 2.0)  # a logging error of a few metres
        if i == 0:
            z += 30.0  # one gross mis-pick
        contacts.append(Contact(f"H{i}", 50.0, (x, y, z), (0, 0, -1), "VCL", "AND"))
    return contacts


def test_host_contact_is_a_robust_plane_the_gross_pick_is_dropped_and_the_scatter_removed() -> None:
    """Noisy picks of a planar contact must not make the interpolated field oscillate."""
    inputs = build_structural_inputs(
        _scattered_host(), [], np.array([[0.0, 0.0, 1400.0]]), np.array([[0, 0, 1300.0]]),
        StructuralParams(),
    )  # fmt: skip
    host = inputs.host
    assert host is not None
    assert len(host.points) == 29  # the +30 m pick is rejected
    centre = host.orientations[0, :3]
    normal = host.orientations[0, 3:]
    assert np.allclose(host.points @ normal - centre @ normal, 0.0, atol=1e-9)  # on the plane
    assert np.allclose(normal, np.array([-0.1, 0.0, 1.0]) / np.hypot(0.1, 1.0), atol=0.01)


def test_fault_restoration_moves_hanging_wall_host_and_dyke_picks_but_not_the_stock() -> None:
    fault = FaultSurface.from_dip((100.0, 0.0, 1300.0), 70.0, 90.0, 35.0)  # dips east
    assert np.allclose(fault.restore(np.array([[500.0, 0.0, 1300.0]])), [[500.0, 0.0, 1335.0]])
    assert np.allclose(fault.restore(np.array([[-500.0, 0.0, 1300.0]])), [[-500.0, 0.0, 1300.0]])
    contacts = [
        Contact("A", 5.0, (0.0, y, 1300.0), (0, 0, -1), "VCL", "AND") for y in (0.0, 50.0, 100.0)
    ] + [Contact("B", 5.0, (300.0, y, 1265.0), (0, 0, -1), "VCL", "AND") for y in (0.0, 50.0)]
    params = StructuralParams(fault=fault)
    inputs = build_structural_inputs(
        contacts, [], np.array([[0.0, 0.0, 1400.0]]), np.array([[0, 0, 1300.0]]), params
    )
    assert inputs.host is not None
    assert inputs.fault is fault
    assert np.allclose(inputs.host.points[:, 2], 1300.0)  # the dropped block is lifted back
    assert np.allclose(inputs.host.orientations[0, 3:], [0.0, 0.0, 1.0], atol=1e-9)
    stock_only = [Contact("S", 5.0, (300.0, 0.0, 1265.0), (0, 0, -1), "AND", "POR")]
    assert (
        build_structural_inputs(
            stock_only, [], np.array([[0.0, 0.0, 1400.0]]), np.array([[0, 0, 1300.0]]), params
        ).stock
        is None
    )  # too few contacts, and a stock contact is never moved
