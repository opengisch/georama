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


# the same pattern as georama's QgisProjectCollection
PROJECTS = [
    ProjectFile(path.relative_to(PROJECTS_FOLDER).as_posix())
    for path in sorted(PROJECTS_FOLDER.rglob("*.qg[sz]", case_sensitive=False))
]
if not PROJECTS:
    # without projects pytest would skip every test silently
    raise RuntimeError(f"No QGIS project in {PROJECTS_FOLDER}, run the tests with e2e/run.sh")
