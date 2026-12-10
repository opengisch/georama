from dataclasses import dataclass

import httpx

from e2e.declarations import ProjectFile


@dataclass
class PublishedProject:
    """What the publication of a QGIS project created in georama, as its API lists it."""

    project_file: ProjectFile
    project: dict
    datasources: list[dict]
    vector_datasources: list[dict]
    raster_datasources: list[dict]
    custom_datasources: list[dict]
    theme: dict
    map_layers: list[dict]
    feature_layers: list[dict]


def list_objects(client: httpx.Client, url: str) -> list[dict]:
    """Lists all objects of a georama list endpoint, on one page."""
    response = client.get(url, params={"limit": 10000})
    response.raise_for_status()
    return response.json()["results"]


def objects_of_project(client: httpx.Client, url: str, project: dict) -> list[dict]:
    """Lists the objects of a georama list endpoint that belong to the project."""
    return [o for o in list_objects(client, url) if o["project_id"] == project["id"]]


def post_publication(client: httpx.Client, url: str, data: dict):
    """Posts to a publication endpoint of georama, which redirects when it is done."""
    response = client.post(url, json=data)
    assert response.status_code == 302, (
        f"{url} {data} answered {response.status_code}: {response.text}"
    )


def publish_project(client: httpx.Client, project_file: ProjectFile) -> PublishedProject:
    """Publishes a QGIS project like an administrator does it in georama: integrates it,
    publishes it as theme and each of its datasources as WMS layer and, for the vectors,
    as feature layer.
    """
    path = project_file.path
    post_publication(client, "/integration/manage/projects/non_integrated", {"path": path})
    project = next(
        p for p in list_objects(client, "/integration/manage/projects") if p["path"] == path
    )

    datasources = objects_of_project(client, "/integration/manage/datasources", project)
    vector_datasources = objects_of_project(
        client, "/integration/manage/vector_datasources", project
    )
    raster_datasources = objects_of_project(
        client, "/integration/manage/raster_datasources", project
    )
    custom_datasources = objects_of_project(
        client, "/integration/manage/custom_datasources", project
    )

    post_publication(client, "/webgis/manage/themes/publish_from_project", {"pk": project["id"]})
    theme = next(
        t for t in list_objects(client, "/webgis/manage/themes") if t["project_id"] == project["id"]
    )

    for datasource in datasources:
        post_publication(
            client, "/maps/manage/map_layers/publish_from_datasource", {"pk": datasource["id"]}
        )
    for datasource in vector_datasources:
        post_publication(
            client, "/features/manage/feature_layers/publish_from_vector", {"pk": datasource["id"]}
        )
    datasource_ids = {d["id"] for d in datasources}
    map_layers = [
        layer
        for layer in list_objects(client, "/maps/manage/map_layers")
        if layer["datasource"] in datasource_ids
    ]
    feature_layers = [
        layer
        for layer in list_objects(client, "/features/manage/feature_layers")
        if layer["datasource"] in datasource_ids
    ]

    return PublishedProject(
        project_file=project_file,
        project=project,
        datasources=datasources,
        vector_datasources=vector_datasources,
        raster_datasources=raster_datasources,
        custom_datasources=custom_datasources,
        theme=theme,
        map_layers=map_layers,
        feature_layers=feature_layers,
    )
