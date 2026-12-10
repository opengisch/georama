import zipfile
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

# run.sh clones georama_qgis_projects into the folder of the global organisation
PROJECTS_FOLDER = Path(__file__).parent / "projects" / "global"


@dataclass
class ProjectFile:
    """A QGIS project of georama_qgis_projects.

    Attributes:
        path: The path of the project file, relative to the folder of the organisation.
    """

    path: str

    @property
    def layer_ids(self) -> set[str]:
        """The ids of the layers of the project, read from its .qgs XML. The integration
        is supposed to create a datasource for each of them.
        """
        project_path = PROJECTS_FOLDER / self.path
        if project_path.suffix.lower() == ".qgz":
            with zipfile.ZipFile(project_path) as archive:
                qgs = next(n for n in archive.namelist() if n.lower().endswith(".qgs"))
                xml = archive.read(qgs)
        else:
            xml = project_path.read_bytes()
        root = ElementTree.fromstring(xml)
        return {layer_id.text for layer_id in root.iterfind("projectlayers/maplayer/id")}


# Projects whose path starts with one of these prefixes are not tested: QSL refuses to
# export them ("Layer ... is not valid"). To fix later.
EXCLUDED_PROJECTS = {
    "Project_PostGIS/project_postgis_pg_service_file": "no pg_service.conf in the stack",
    "Project_OAPIF_Editing/": "remote OAPIF server",
    "QField_Project_Rapidmapping/": "remote database",
    "zzz_Old/": "old projects on remote databases",
    "Project_GeoParquet/": "layer invalid, maybe no Parquet driver in the GDAL of QSL",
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
