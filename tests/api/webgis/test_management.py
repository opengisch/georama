import pytest
from qgis_server_light.interface.exporter import extract
from rest_framework import status
from rest_framework.test import APIClient
from xsdata.formats.dataclass.serializers import DictEncoder

from georama.integration.factories import ProjectFactory, RasterFactory, VectorFactory
from georama.maps.services.wfs_2_0_0 import WfsOperation
from georama.webgis.models import Theme


@pytest.fixture
def organisation_admin_client(admin_user, admin_user_name, admin_password):
    client = APIClient()
    client.login(username=admin_user_name, password=admin_password)
    yield client


@pytest.mark.django_db
def test_publish_from_project_sets_queryable_on_layers_and_theme(
    organisation,
    organisation_admin_client,
):
    def make_dataset(cls, id_, driver, **kwargs):
        return cls(
            id=id_,
            name=id_,
            title=id_,
            is_checked=True,
            source=extract.DataSource(),
            driver=driver,
            **kwargs,
        )

    project_config = extract.Config(
        project=extract.Project(version="3.44", name="Queryable project"),
        exporter=extract.Exporter(qgis_version="3.44"),
        meta_data=extract.MetaData(
            service=extract.Service(contact_organization=None, contact_mail=None)
        ),
        tree=extract.Tree(
            members=[
                extract.TreeGroup(
                    id="root",
                    name="",
                    is_checked=True,
                    children=["identifiable", "non_identifiable", "raster"],
                    is_expanded=True,
                )
            ]
        ),
        datasets=extract.Datasets(
            vector=[
                make_dataset(extract.Vector, "identifiable", "ogr", is_identifiable=True),
                make_dataset(extract.Vector, "non_identifiable", "ogr", is_identifiable=False),
            ],
            raster=[make_dataset(extract.Raster, "raster", "gdal", is_identifiable=True)],
        ),
    )
    project = ProjectFactory.create(
        organisation=organisation,
        config=DictEncoder().encode(project_config),
    )
    VectorFactory.create(project=project, qgis_layer_id="identifiable", fields=[])
    VectorFactory.create(project=project, qgis_layer_id="non_identifiable", fields=[])
    RasterFactory.create(project=project, qgis_layer_id="raster")

    response = organisation_admin_client.post(
        "/webgis/manage/themes/publish_from_project",
        {"pk": project.pk},
        format="json",
        SERVER_NAME=f"{organisation.domain}.localhost",
    )

    assert response.status_code == status.HTTP_302_FOUND
    theme = Theme.objects.get(project=project)
    published = {layer.datasource.qgis_layer_id: layer for layer in theme.wms_layers.all()}
    theme_layers = {layer["id"]: layer for layer in theme.theme_json["children"]}

    # Stored queryability mirrors QGIS "Identifiable" (including identifiable rasters).
    assert {name: layer.queryable for name, layer in published.items()} == {
        "identifiable": True,
        "non_identifiable": False,
        "raster": True,
    }
    # The Theme only exposes feature querying for identifiable vectors.
    assert {
        name: theme_layers[WfsOperation.encode_layer_name(layer.pk)]["childLayers"][0]["queryable"]
        for name, layer in published.items()
    } == {
        "identifiable": True,
        "non_identifiable": False,
        "raster": False,
    }
