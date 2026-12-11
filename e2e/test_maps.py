from uuid import uuid4
from xml.etree import ElementTree

from osgeo import gdal
from xsdata.formats.dataclass.parsers import XmlParser

from e2e.declarations import LAYERS_INVISIBLE_ON_THEIR_EXTENT, LAYERS_WITHOUT_FEATURES
from georama.maps.interfaces.ogc.wms_1_3_0.capabilities import WmsCapabilities
from georama.maps.services.wfs_2_0_0 import WfsOperation

gdal.UseExceptions()


def get_map_params(layers: str, bbox_wgs84: list[float]) -> dict:
    """The parameters of a WMS 1.3.0 GetMap of the layers on their extent.

    Args:
        layers: The layer names, comma separated.
        bbox_wgs84: The extent as x_min, y_min, x_max, y_max in lon/lat.
    """
    x_min, y_min, x_max, y_max = bbox_wgs84
    return {
        "SERVICE": "WMS",
        "VERSION": "1.3.0",
        "REQUEST": "GetMap",
        "LAYERS": layers,
        "STYLES": "",
        # WMS 1.3.0 takes EPSG:4326 in lat/lon order
        "CRS": "EPSG:4326",
        "BBOX": f"{y_min},{x_min},{y_max},{x_max}",
        "WIDTH": 256,
        "HEIGHT": 256,
        "FORMAT": "image/png",
        "TRANSPARENT": "TRUE",
    }


def bbox_wgs84_of(extent_wgs84: str) -> list[float]:
    """Reads an extent of georama (x_min, y_min, z_min, x_max, y_max, z_max)."""
    x_min, y_min, _, x_max, y_max, _ = (float(value) for value in extent_wgs84.split(","))
    return [x_min, y_min, x_max, y_max]


def png_has_content(png: bytes) -> bool:
    """Whether a transparent PNG shows anything, i.e. one pixel is not transparent."""
    path = f"/vsimem/{uuid4()}.png"
    gdal.FileFromMemBuffer(path, png)
    try:
        image = gdal.Open(path)
        alpha = image.GetRasterBand(image.RasterCount).ReadAsArray()
    finally:
        gdal.Unlink(path)
    return bool(alpha.max() > 0)


def wfs_type_name(map_layer: dict) -> str:
    """The WFS feature type name of a WMS layer of georama."""
    return f"{WfsOperation.own_namespace}:{WfsOperation.encode_layer_name(str(map_layer['id']))}"


def number_returned(feature_collection: bytes) -> int:
    """The number of features of a WFS 2.0.0 GetFeature answer."""
    return int(ElementTree.fromstring(feature_collection).attrib["numberReturned"])


FEATURE_LIMIT = 10


def is_declared_in(layers: dict, published_project, map_layer: dict) -> bool:
    """Whether the map layer is one of the layers declared by project folder and layer name."""
    folder = published_project.project_file.path.split("/")[0]
    return (folder, map_layer["metadata"]["title"]) in layers


def test_wms_capabilities_list_every_map_layer(client, published_project):
    response = client.get(
        "/maps/ows", params={"SERVICE": "WMS", "REQUEST": "GetCapabilities", "VERSION": "1.3.0"}
    )
    assert response.status_code == 200
    capabilities = XmlParser().from_bytes(response.content, WmsCapabilities)
    listed = {layer.name.value for layer in capabilities.capability.layer.layer}
    assert {str(layer["id"]) for layer in published_project.map_layers} <= listed


def test_wms_get_map_renders_every_map_layer(client, published_project):
    empty_layers = LAYERS_WITHOUT_FEATURES | LAYERS_INVISIBLE_ON_THEIR_EXTENT
    failures = []
    for layer in published_project.map_layers:
        params = get_map_params(str(layer["id"]), bbox_wgs84_of(layer["extent_wgs84"]))
        response = client.get("/maps/ows", params=params)
        if response.headers.get("content-type") != "image/png":
            failures.append(f"{layer['metadata']['title']}: {response.status_code} {response.text}")
        elif not png_has_content(response.content) and not is_declared_in(
            empty_layers, published_project, layer
        ):
            failures.append(f"{layer['metadata']['title']}: empty image")
    assert failures == []


def test_wfs_get_feature_returns_features_of_every_vector(client, published_project):
    vector_ids = {d["id"] for d in published_project.vector_datasources}
    failures = []
    for layer in published_project.map_layers:
        if layer["datasource"] not in vector_ids:
            continue
        response = client.get(
            "/maps/ows",
            params={
                "SERVICE": "WFS",
                "VERSION": "2.0.0",
                "REQUEST": "GetFeature",
                "TYPENAMES": wfs_type_name(layer),
                "COUNT": FEATURE_LIMIT,
            },
        )
        if response.status_code != 200:
            failures.append(f"{layer['metadata']['title']}: {response.status_code} {response.text}")
        elif number_returned(response.content) == 0 and not is_declared_in(
            LAYERS_WITHOUT_FEATURES, published_project, layer
        ):
            failures.append(f"{layer['metadata']['title']}: no feature")
    assert failures == []
