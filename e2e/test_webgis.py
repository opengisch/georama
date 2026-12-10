def wms_layer_names(node: dict) -> list[str]:
    """The WMS layer names of a node of the GeoGirafe theme json, its groups included."""
    if "children" in node:
        return [name for child in node["children"] for name in wms_layer_names(child)]
    return [node["layers"]] if node["type"] == "WMS" else []


def themes_json(client) -> dict:
    """The themes json GeoGirafe receives, with the themes of all published projects."""
    response = client.get("/webgis/themes/geogirafe")
    assert response.status_code == 200
    return response.json()


def theme_json(client, published_project) -> dict:
    """The theme of the project as GeoGirafe receives it."""
    themes = themes_json(client)["themes"]
    return next(t for t in themes if str(t["id"]) == str(published_project.theme["id"]))


def test_geogirafe_theme_holds_layers(client, published_project):
    assert wms_layer_names(theme_json(client, published_project)) != []


def test_geogirafe_offers_the_background_layers_of_the_project(client, published_project):
    background_layer_ids = published_project.project_file.background_layer_ids
    background_names = {
        d["name"]
        for d in published_project.datasources
        if d["qgis_layer_id"] in background_layer_ids
    }
    # the themes json lists the background layers of all themes together, by the name of
    # their datasource
    offered_names = {layer["name"] for layer in themes_json(client)["background_layers"]}
    assert background_names <= offered_names
