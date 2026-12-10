"""Configuration of the synthetic surface geochemistry and ground magnetic survey (fictional)."""

from pydantic import BaseModel, ConfigDict, Field


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class ElementResponse(_Model):
    """Median concentration model: background plus a radial anomaly in stock-radius units.

    ``radius`` is the normalised elliptical distance from the stock axis (1 = the reference
    ellipse of ``synth.grade``). A core anomaly is a Gaussian around r = 0; a halo anomaly is a
    Gaussian ring centred on ``halo_centre``. ``cap_depletion`` removes part of the core signal
    over the leached cap (soil copper is leached where the cap is thickest).
    """

    background: float
    amplitude: float
    width: float
    halo_centre: float = 0.0
    cap_depletion: float = 0.0
    cap_width: float = 0.55


class SoilSurveyConfig(_Model):
    """Regular soil grid in the mine grid."""

    spacing: float = Field(default=50.0, gt=0)
    half_width: float = 600.0
    noise_sigma: float = 0.25  # lognormal sigma of sampling plus laboratory noise


class RockChipConfig(_Model):
    """Random rock-chip samples."""

    n_samples: int = Field(default=90, ge=0)
    half_width: float = 600.0
    enrichment: float = 1.8  # rock is more contrasted than soil
    noise_sigma: float = 0.30


class MagneticSurveyConfig(_Model):
    """Ground magnetic survey (synthetic residual total field), N-S lines.

    The total field is forward-modelled for induced magnetisation at the configured field
    direction: at the low magnetic latitude of the site it is a dipole, not a symmetric bell.
    The three amplitudes are the peak values the same sources would give at the pole
    (``inclination_deg=90``); the anomaly at the site is smaller and displaced.
    """

    line_spacing: float = Field(default=50.0, gt=0)
    station_spacing: float = Field(default=10.0, gt=0)
    half_width: float = 600.0
    core_amplitude_nt: float = 420.0  # magnetite-bearing potassic core
    core_width: float = 0.70
    halo_amplitude_nt: float = -110.0  # magnetite-destructive phyllic ring
    halo_centre: float = 1.25
    halo_width: float = 0.40
    dyke_amplitude_nt: float = 45.0
    dyke_width_m: float = 25.0
    noise_sd_nt: float = 3.0
    line_level_sd_nt: float = 2.0
    grid_cell_m: float = Field(default=25.0, gt=0)
    inclination_deg: float = -26.0  # ILLUSTRATIVE field inclination (down positive): site is S
    declination_deg: float = 0.3  # field declination in the north-up model frame (grid north)
    source_depth_m: float = Field(default=60.0, gt=0)  # thin-layer source below the survey plane
    model_cell_m: float = Field(default=10.0, gt=0)  # cell of the forward-model grid


class SurfaceSurveyConfig(_Model):
    """All surface-survey parameters. Seeds derive from ``synth.seed`` plus a fixed offset."""

    seed_offset: int = 200
    survey_date: str = "2023-06-01"
    soil: SoilSurveyConfig = SoilSurveyConfig()
    rock: RockChipConfig = RockChipConfig()
    mag: MagneticSurveyConfig = MagneticSurveyConfig()
    cu: ElementResponse = ElementResponse(
        background=35.0, amplitude=180.0, width=1.4, cap_depletion=0.70
    )
    au: ElementResponse = ElementResponse(background=2.0, amplitude=70.0, width=1.0)
    mo: ElementResponse = ElementResponse(background=1.0, amplitude=14.0, width=0.85)
    arsenic: ElementResponse = ElementResponse(
        background=6.0, amplitude=70.0, width=0.7, halo_centre=2.0
    )
    lead: ElementResponse = ElementResponse(
        background=10.0, amplitude=90.0, width=0.8, halo_centre=2.2
    )
    zinc: ElementResponse = ElementResponse(
        background=45.0, amplitude=160.0, width=0.9, halo_centre=2.4
    )
