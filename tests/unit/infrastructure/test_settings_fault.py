"""Spec 004 AC73: the configuration does not carry the generator's fault plane."""

from porphyry_geomodel.interfaces.geomodel_settings import FaultSettings, ModelSettings


def test_the_default_fault_is_derived_from_the_data_with_no_plane_configured() -> None:
    fault = ModelSettings().fault
    assert fault is not None
    assert fault.method == "derived"
    assert fault.point is None  # nothing of the generator's plane
    assert fault.dip_deg is None
    assert fault.plan().method == "derived"


def test_a_plane_can_be_given_and_perturbed_with_a_seed() -> None:
    given = FaultSettings(
        method="plane", point=(0.0, 0.0, 1000.0), dip_deg=70.0, dip_azimuth_deg=45.0, throw_m=35.0
    )
    assert given.plan().plane is not None
    shaken = given.model_copy(update={"perturb": True})
    a, b = shaken.plan(), shaken.plan()
    assert a.plane == b.plane != given.plan().plane
    assert "perturbed" in a.note
