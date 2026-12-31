import pytest
from flytower.interface.job.process.description import LayerKind, LayerMarker
from pytest_lazy_fixtures import lf


@pytest.mark.django_db
class TestProcessInputFits:
    @pytest.mark.parametrize(
        "process_input, layer_marker, fits",
        [
            (
                lf("rivers_process_input"),
                LayerMarker(kinds=[LayerKind.VECTOR], geometry_types=["Line", "Polygon"]),
                True,
            ),
            # the rivers are lines, a parameter for polygons doesn't take them
            (
                lf("rivers_process_input"),
                LayerMarker(kinds=[LayerKind.VECTOR], geometry_types=["Polygon"]),
                False,
            ),
            (lf("rivers_process_input"), LayerMarker(kinds=[LayerKind.RASTER]), False),
            (lf("dem_process_input"), LayerMarker(kinds=[LayerKind.RASTER]), True),
            (
                lf("dem_process_input"),
                LayerMarker(kinds=[LayerKind.VECTOR], geometry_types=["Point", "Line"]),
                False,
            ),
            # a parameter of mixed kind offers vector and raster layers
            (
                lf("rivers_process_input"),
                LayerMarker(kinds=[LayerKind.VECTOR, LayerKind.RASTER], geometry_types=["Line"]),
                True,
            ),
            (
                lf("dem_process_input"),
                LayerMarker(kinds=[LayerKind.VECTOR, LayerKind.RASTER], geometry_types=["Line"]),
                True,
            ),
            # the geometry types of the mixed kind parameter still apply to the vectors
            (
                lf("places_process_input"),
                LayerMarker(kinds=[LayerKind.VECTOR, LayerKind.RASTER], geometry_types=["Line"]),
                False,
            ),
        ],
    )
    def test_fits(self, process_input, layer_marker, fits):
        assert process_input.fits(layer_marker) is fits


@pytest.mark.django_db
class TestProcessInputDescribesItself:
    @pytest.mark.parametrize(
        "process_input, description",
        [
            (lf("rivers_process_input"), "Vector layer, Line"),
            (lf("dem_process_input"), "Raster layer"),
        ],
    )
    def test_description(self, process_input, description):
        assert process_input.description == description

    def test_qualified_title(self, rivers_process_input, project_global_organisation):
        # layers of the same name from different projects are told apart by their project
        assert rivers_process_input.qualified_title == (
            f"rivers ({project_global_organisation.name})"
        )

    def test_job_layer_is_named_by_the_process_input(self, rivers_process_input):
        flytower_job_layer = rivers_process_input.to_flytower_job_layer()

        # the worker knows the layer by the process input, not by the datasource
        assert flytower_job_layer.id == str(rivers_process_input.id)
        assert flytower_job_layer.name == "rivers"
        assert flytower_job_layer.driver == "ogr"
