import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

# run.sh clones georama_qgis_projects into the folder of the global organisation
PROJECTS_FOLDER = Path(__file__).parent / "projects" / "global"

# Projects whose path starts with one of these prefixes are not tested: QSL refuses to
# export them ("Layer ... is not valid"). To fix later.
EXCLUDED_PROJECTS = {
    "Project_PostGIS/project_postgis_pg_service_file": "no pg_service.conf in the stack",
    "Project_OAPIF_Editing/": "remote OAPIF server",
    "QField_Project_Rapidmapping/": "remote database",
    "zzz_Old/": "old projects on remote databases",
    "Project_GeoParquet/": "layer invalid, maybe no Parquet driver in the GDAL of QSL",
}

# Layers without any feature, by project folder and layer name: their GetMap is empty and
# their GetFeature returns no feature.
LAYERS_WITHOUT_FEATURES = {
    ("Project_Nutzungsplanung_Gemeinde_Basel", "Überlagernde Festlegung"): (
        "filters on RekursHaengig = 'true', every row is 'false'"
    ),
    ("Project_Nutzungsplanung_Gemeinde_Basel", "Grundnutzung"): (
        "filters on RekursHaengig = 'true', every row is 'false'"
    ),
}

# Layers that have features but draw nothing at the scale of their whole extent, by project
# folder and layer name: their GetMap on their extent is empty.
LAYERS_INVISIBLE_ON_THEIR_EXTENT = {
    ("Project_Nutzungsplanung_Gemeinde_Basel", "Label (Fläche)"): "labels below 1:2100 only",
    ("Project_Nutzungsplanung_Gemeinde_Basel", "Label Grundnutzung"): "labels below 1:2100 only",
    ("Project_Nutzungsplanung_Gemeinde_Basel", "Label überlagernde Festlegung (Linie)"): (
        "labels only"
    ),
    ("Project_Nutzungsplanung_Gemeinde_Basel", "Label überlagernde Festlegung (Punkt)"): (
        "labels only"
    ),
    ("Project_Nutzungsplanung_Gemeinde_Basel", "Label überlagernde Festlegung (Fläche)"): (
        "labels only"
    ),
    ("QField_Project_Bees_Live", "buildings"): "visible between 1:1000 and 1:10001 only",
    ("Project_Crs2154", "Carte des pentes"): "remote WMTS of slopes, empty at this scale",
}


# The type of the datasource the integration creates for a layer, by the type QGIS writes
# in the project XML. QSL integrates vector tiles, meshes, point clouds and tiled scenes
# as custom datasources.
DATASOURCE_TYPES = {
    "vector": "vector",
    "raster": "raster",
    "vector-tile": "custom",
    "mesh": "custom",
    "point-cloud": "custom",
    "tiled-scene": "custom",
}

# the custom property QGIS writes for a layer checked as background layer in the
# WMS settings of its project
BACKGROUND_PROPERTY = 'customproperties/Option/Option[@name="WMSBackgroundLayer"][@value="true"]'


@dataclass
class ProjectFile:
    """A QGIS project of georama_qgis_projects.

    Attributes:
        path: The path of the project file, relative to the folder of the organisation.
    """

    path: str

    @property
    def map_layers(self) -> list[ElementTree.Element]:
        """The layers of the project, as its .qgs XML declares them."""
        project_path = PROJECTS_FOLDER / self.path
        if project_path.suffix.lower() == ".qgz":
            with zipfile.ZipFile(project_path) as archive:
                qgs = next(n for n in archive.namelist() if n.lower().endswith(".qgs"))
                xml = archive.read(qgs)
        else:
            xml = project_path.read_bytes()
        return ElementTree.fromstring(xml).findall("projectlayers/maplayer")

    @property
    def layer_ids(self) -> set[str]:
        """The ids of the layers of the project. The integration is supposed to create a
        datasource for each of them.
        """
        return {layer.findtext("id") for layer in self.map_layers}

    @property
    def spatial_layer_ids(self) -> set[str]:
        """The ids of the layers that have a geometry. Georama publishes a map layer for each
        of them, but not for geometryless layers.
        """
        return {
            layer.findtext("id")
            for layer in self.map_layers
            if layer.get("geometry") != "No geometry"
        }

    @property
    def datasource_types(self) -> dict[str, str]:
        """The type of the datasource the integration is supposed to create for each layer,
        by layer id.
        """
        return {
            layer.findtext("id"): DATASOURCE_TYPES[layer.get("type")] for layer in self.map_layers
        }

    @property
    def background_layer_ids(self) -> set[str]:
        """The ids of the layers that the project declares as WMS background layers."""
        return {
            layer.findtext("id")
            for layer in self.map_layers
            if layer.find(BACKGROUND_PROPERTY) is not None
        }


# the same pattern as georama's QgisProjectCollection
PROJECT_PATHS = sorted(
    path.relative_to(PROJECTS_FOLDER).as_posix()
    for path in PROJECTS_FOLDER.rglob("*.qg[sz]", case_sensitive=False)
)
PROJECTS = [
    ProjectFile(path) for path in PROJECT_PATHS if not path.startswith(tuple(EXCLUDED_PROJECTS))
]
if not PROJECTS:
    # without projects pytest would skip every test silently
    raise RuntimeError(f"No QGIS project in {PROJECTS_FOLDER}, run the tests with e2e/run.sh")
