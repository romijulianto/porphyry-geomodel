"""Density per estimation domain in the resource report (spec 004 AC70)."""


def test_the_proximal_halo_takes_the_halo_density_and_is_not_reported_as_assumed() -> None:
    from dataclasses import replace

    from porphyry_geomodel.application.estimation_models import ResourceParams
    from porphyry_geomodel.domain.density import summarise_densities
    from porphyry_geomodel.infrastructure.estimation.writers import _density_section

    samples = [("HALO_HYP", 2.7 + 0.01 * (i % 3)) for i in range(40)]
    params = ResourceParams()
    measured = summarise_densities(samples, 30)
    params = replace(params, density=replace(params.density, measured=measured))
    text = "\n".join(_density_section(params))
    assert "| HALO_PROX |" not in text
    assert "HALO_PROX takes the density of HALO_HYP" in text
    assumed_note = next(line for line in text.splitlines() if line.startswith("Fewer than"))
    assert "HALO_PROX" not in assumed_note
