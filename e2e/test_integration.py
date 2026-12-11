def test_integration_creates_a_datasource_per_layer(published_project):
    integrated = {d["qgis_layer_id"] for d in published_project.datasources}
    assert integrated == published_project.project_file.layer_ids


def test_every_spatial_datasource_is_published_as_map_layer(published_project):
    published = {layer["datasource"] for layer in published_project.map_layers}
    spatial_layer_ids = published_project.project_file.spatial_layer_ids
    assert published == {
        d["id"] for d in published_project.datasources if d["qgis_layer_id"] in spatial_layer_ids
    }


def test_every_vector_datasource_is_published_as_feature_layer(published_project):
    published = {layer["datasource"] for layer in published_project.feature_layers}
    assert published == {d["id"] for d in published_project.vector_datasources}


def test_each_layer_is_integrated_as_datasource_of_its_type(published_project):
    integrated = (
        {d["qgis_layer_id"]: "vector" for d in published_project.vector_datasources}
        | {d["qgis_layer_id"]: "raster" for d in published_project.raster_datasources}
        | {d["qgis_layer_id"]: "custom" for d in published_project.custom_datasources}
    )
    assert integrated == published_project.project_file.datasource_types
