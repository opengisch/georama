from dataclasses import dataclass


@dataclass
class ProjectFile:
    """A QGIS project of georama_qgis_projects and what georama should make of it.

    Attributes:
        path: The path of the project file in georama_qgis_projects.
        datasource_count: How many datasources the integration is supposed to create
        = the number of layers in the project
    """

    path: str
    datasource_count: int


PROJECTS = [
    # 3 gpkg layers (points, lines, polygons) and an OSM background (xyz tiles)
    ProjectFile("Project_Simple/project_simple_3.40.15.qgz", datasource_count=4),
    ProjectFile("Project_Simple/project_simple_3.44.7.qgz", datasource_count=4),
    ProjectFile("Project_Simple/project_simple_4.2.2.qgz", datasource_count=4),
]
