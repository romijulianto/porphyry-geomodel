"""Use case: publish the drillhole, geochemistry and geophysics layers to the project store."""

from dataclasses import dataclass

from porphyry_geomodel.application.crs_report import CrsReport
from porphyry_geomodel.application.desurvey_holes import DesurveyHoles
from porphyry_geomodel.application.gis_layers import (
    core_table_layers,
    drillhole_layers,
    legacy_collar_layer,
    surface_layers,
)
from porphyry_geomodel.application.gis_model import LayerData
from porphyry_geomodel.application.gis_ports import (
    CompositeSource,
    LayerPublisher,
    SurfaceSurveySource,
)
from porphyry_geomodel.application.ports import DrillholeRepository
from porphyry_geomodel.domain.crs import MineGridTransform


@dataclass(frozen=True)
class PublishResult:
    """What was published: feature counts per layer and the holes left out for integrity."""

    counts: dict[str, int]
    rejected_holes: dict[str, str]


class BuildProjectLayers:
    """Assemble every Phase 4a layer of the curated database (shared by all stores)."""

    def __init__(
        self,
        repository: DrillholeRepository,
        composites: CompositeSource,
        surveys: SurfaceSurveySource,
        transform: MineGridTransform,
        utm_epsg: int,
        trace_step_m: float = 10.0,
    ) -> None:
        """Wire the sources and the CRS transform."""
        self._repository = repository
        self._composites = composites
        self._surveys = surveys
        self._transform = transform
        self._utm_epsg = utm_epsg
        self._trace_step_m = trace_step_m

    def execute(self, crs: CrsReport | None = None) -> tuple[list[LayerData], dict[str, str]]:
        """Return the layers and the rejected holes (integrity failures stay out of the stores)."""
        database = self._repository.load()
        holes, rejected = database.build_drillholes()
        traces = DesurveyHoles(self._repository).execute(database).traces
        layers = drillhole_layers(
            holes,
            traces,
            self._composites.load(),
            self._transform,
            self._utm_epsg,
            self._trace_step_m,
        )
        layers.extend(core_table_layers(database, [h.collar.hole_id for h in holes]))
        layers.extend(
            surface_layers(
                self._surveys.soil(),
                self._surveys.rockchip(),
                self._surveys.magnetics(),
                self._transform,
                self._utm_epsg,
            )
        )
        if crs is not None and crs.legacy_collars:
            layers.append(legacy_collar_layer(crs, self._utm_epsg))
        return layers, rejected


class PublishGis:
    """Build the layers and write them to a publisher (GeoPackage, PostGIS...)."""

    def __init__(self, builder: BuildProjectLayers, publisher: LayerPublisher) -> None:
        """Wire the layer builder and the target store."""
        self._builder = builder
        self._publisher = publisher

    def execute(self, crs: CrsReport | None = None) -> PublishResult:
        """Publish and report the feature counts."""
        layers, rejected = self._builder.execute(crs)
        self._publisher.publish(layers)
        return PublishResult({layer.name: layer.n_features for layer in layers}, rejected)
