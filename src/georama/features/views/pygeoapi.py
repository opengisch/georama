import json
import logging
import os.path
from collections import defaultdict
from functools import partial
from http import HTTPStatus
from typing import TYPE_CHECKING
from uuid import UUID

import pygeoapi.api as core_api
import pygeoapi.api.itemtypes as itemtypes_api
from django.conf import settings
from django.core.exceptions import BadRequest, PermissionDenied, ValidationError
from django.db.models import QuerySet
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from guardian.core import ObjectPermissionChecker
from pygeoapi import l10n
from pygeoapi.api import API, APIRequest, apply_gzip
from pygeoapi.openapi import get_oas
from pygeoapi.util import to_json
from qgis_server_light.interface.exporter.extract import Range, Relation, ValueMap

from georama.features.apps import FeaturesConfig
from georama.features.config_server import ServerConfig
from georama.features.features_config import Config
from georama.features.geometry_type import UnsupportedGeometryTypeError, geojson_geometry_type
from georama.features.models import FeatureLayer, Field
from georama.features.references import ReferenceResolver, ReferenceTarget
from georama.integration.models import Vector

if TYPE_CHECKING:
    from georama.integration.models import VectorField as DatasourceField

api = None


# THIS IS A HACK, WE CREATE DICT WHICH BASICALLY NEVER STORES ANYTHING ON SET
# SO ITS THREAD SAFE
class _NoCache(dict):
    def __setitem__(self, key, value):
        pass


l10n._cfg_cache = _NoCache()


def get_collection_schema_with_geometry_format(
    api: API, request: APIRequest, dataset: str, geometry_type_wkb: str
) -> tuple[dict, int, str]:
    """THIS IS A TEMPORARY FIX TO ALLOW PYGEOAPI EXPOSE CORRECT GEOMETRY TYPES IN SCHEMA.

    Wraps the pygeoapi collection schema to expose the actual geometry type.

    pygeoapi always exposes the primary geometry as `geometry` with
    `geometry-any`. It can't be passed through the provider fields: pygeoapi 0.21
    requires a `type` for each field, and clients like QGIS treat every property
    with a `type` as attribute.

    We let pygeoapi generate the schema (result is a JSON string). After that we
    dict encode it again to change the "format" of geometry if exists to the correct
    type.

    The geometry type of QSL is mapped to its GeoJSON type.
    """
    geometry_format = None
    if geometry_type_wkb is not None:
        try:
            geometry_format = f"geometry-{geojson_geometry_type(geometry_type_wkb).lower()}"
        except UnsupportedGeometryTypeError as e:
            return api.get_exception(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                request.get_response_headers(**api.api_headers),
                request.format,
                "NoApplicableCode",
                str(e),
            )

    headers, status, content = core_api.get_collection_schema(api, request, dataset)
    if status != HTTPStatus.OK or headers.get("Content-Type") != "application/schema+json":
        return headers, status, content

    schema = json.loads(content)
    schema["required"] = []
    geometry = schema["properties"].get("geometry")
    if geometry is not None and geometry_format is None:
        # geometryless datasources have no geometry property at all
        del schema["properties"]["geometry"]
    elif geometry is not None:
        geometry["format"] = geometry_format
    for key in schema["properties"]:
        v = schema["properties"][key]
        if v.get("required"):
            schema["required"].append(key)

    return headers, status, to_json(schema, api.pretty_print)


@method_decorator(csrf_exempt, name="dispatch")
class PygeoapiServer(View):
    action = None
    model = FeatureLayer
    landing_url_name = "features:landing"
    perm_view = "view_objects_on_published_layer"
    perm_create = "create_objects_on_published_layer"
    perm_update = "update_objects_on_published_layer"
    perm_delete = "delete_objects_on_published_layer"
    # we want to make this configurable soon (orga level?)
    WORLD_BBOX = [-180.0, -90.0, 180.0, 90.0]
    CRS84_URI = "http://www.opengis.net/def/crs/OGC/1.3/CRS84"

    _cache_layers_per_project: dict[UUID, list]

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._cache_layers_per_project = {}

    @classmethod
    def urls(cls):
        """Prepares a tuple of 2 elements which can be used directly with django.urls.include."""
        patterns = []
        return (patterns, FeaturesConfig.label)

    def dispatch(self, request, *args, **kwargs):
        handler = getattr(self, f"{self.action}", None)

        if callable(handler):
            return handler(request, *args, **kwargs)

        raise Http404(f"Unknown action: {self.action!r}")

    def execute_from_django(
        self,
        api_function,
        request: HttpRequest,
        *args,
        skip_valid_check=False,
        collection_id: str | None = None,
        with_openapi=False,
    ) -> HttpResponse:
        server_config, openapi_config = self.handle_runtime_config(
            request, collection_id, with_openapi
        )
        api = API(server_config, openapi_config)

        api_request = APIRequest.from_django(request, api.locales)
        content: str | bytes
        if not skip_valid_check and not api_request.is_valid():
            headers, status, content = api.get_format_exception(api_request)
        else:
            headers, status, content = api_function(api, api_request, *args)
            content = apply_gzip(headers, content)

        # Convert API payload to a django response
        response = HttpResponse(content, status=status)

        for key, value in headers.items():
            response[key] = value
        return response

    def get_collection_or_404_or_403(
        self, collection_id: str, perm: str, include_public: bool = False
    ):
        try:
            return self.model.objects.accessible_objects(
                self.request.georama_organisation,
                self.request.user,
                [perm],
                [self.collection_identifier(collection_id)],
                include_public,
            )
        except self.model.DoesNotExist as e:
            raise Http404(e) from e
        except PermissionError as e:
            raise PermissionDenied(e) from e

    def landing(self, request: HttpRequest) -> HttpResponse:
        """OGC API landing page endpoint.

        :request Django HTTP Request

        :returns: Django HTTP Response
        """
        return self.execute_from_django(core_api.landing_page, request)

    def openapi(self, request: HttpRequest) -> HttpResponse:
        """OpenAPI endpoint.

        :request Django HTTP Request

        :returns: Django HTTP Response
        """
        return self.execute_from_django(core_api.openapi_, request, with_openapi=True)

    def conformance(self, request: HttpRequest) -> HttpResponse:
        """OGC API conformance endpoint.

        :request Django HTTP Request

        :returns: Django HTTP Response
        """
        return self.execute_from_django(core_api.conformance, request)

    def collections(self, request: HttpRequest, collection_id: str | None = None) -> HttpResponse:
        """OGC API collections endpoint.

        :request Django HTTP Request
        :param collection_id: collection identifier

        :returns: Django HTTP Response
        """
        return self.execute_from_django(
            core_api.describe_collections, request, collection_id, collection_id=collection_id
        )

    def collection_schema(
        self, request: HttpRequest, collection_id: str | None = None
    ) -> HttpResponse:
        """OGC API collections schema endpoint.

        :request Django HTTP Request
        :param collection_id: collection identifier

        :returns: Django HTTP Response
        """
        feature_layer = self.get_collection_or_404_or_403(
            collection_id, self.perm_view, include_public=True
        ).get()
        vector = self.get_vector(feature_layer)
        geom_type = vector.geometry_type_wkb if vector.is_spatial else None
        return self.execute_from_django(
            # a bit hacky, but we use
            # https://docs.python.org/3/library/functools.html#functools.partial
            # to force wat we want
            partial(get_collection_schema_with_geometry_format, geometry_type_wkb=geom_type),
            request,
            collection_id,
            collection_id=collection_id,
        )

    def collection_queryables(
        self, request: HttpRequest, collection_id: str | None = None
    ) -> HttpResponse:
        """OGC API collections queryables endpoint.

        :request Django HTTP Request
        :param collection_id: collection identifier

        :returns: Django HTTP Response
        """
        _ = self.get_collection_or_404_or_403(collection_id, self.perm_view, include_public=True)
        return self.execute_from_django(
            itemtypes_api.get_collection_queryables,
            request,
            collection_id,
            collection_id=collection_id,
        )

    def collection_items(self, request: HttpRequest, collection_id: str) -> HttpResponse:
        """OGC API collections items endpoint.

        :request Django HTTP Request
        :param collection_id: collection identifier

        :returns: Django HTTP response
        """
        if request.method == "GET":
            _ = self.get_collection_or_404_or_403(
                collection_id, self.perm_view, include_public=True
            )
            response_ = self.execute_from_django(
                itemtypes_api.get_collection_items,
                request,
                collection_id,
                skip_valid_check=True,
                collection_id=collection_id,
            )
        elif request.method == "POST":
            _ = self.get_collection_or_404_or_403(collection_id, self.perm_create)
            violation = self.get_value_violation(request, collection_id)
            if violation is not None:
                return violation
            if request.content_type is not None:
                if request.content_type == "application/geo+json":
                    response_ = self.execute_from_django(
                        itemtypes_api.manage_collection_item,
                        request,
                        "create",
                        collection_id,
                        skip_valid_check=True,
                        collection_id=collection_id,
                    )
                else:
                    response_ = self.execute_from_django(
                        itemtypes_api.manage_collection_item,
                        request,
                        "create",
                        collection_id,
                        skip_valid_check=True,
                        collection_id=collection_id,
                    )
            else:
                raise BadRequest()
        elif request.method == "OPTIONS":
            feature_layer = self.get_collection_or_404_or_403(
                collection_id, self.perm_view, include_public=True
            ).get()
            response_ = self.execute_from_django(
                itemtypes_api.manage_collection_item,
                request,
                "options",
                collection_id,
                skip_valid_check=True,
                collection_id=collection_id,
            )
            self.overwrite_allow(response_, feature_layer, "/items")
        else:
            raise BadRequest()

        return response_

    def collection_item(
        self, request: HttpRequest, collection_id: str, item_id: str
    ) -> HttpResponse:
        """OGC API collections items endpoint.

        :request Django HTTP Request
        :param collection_id: collection identifier
        :param item_id: item identifier

        :returns: Django HTTP response
        """
        if request.method == "GET":
            _ = self.get_collection_or_404_or_403(
                collection_id, self.perm_view, include_public=True
            )
            response_ = self.execute_from_django(
                itemtypes_api.get_collection_item,
                request,
                collection_id,
                item_id,
                collection_id=collection_id,
            )
        elif request.method == "PUT":
            _ = self.get_collection_or_404_or_403(collection_id, self.perm_update)
            violation = self.get_value_violation(request, collection_id)
            if violation is not None:
                return violation
            response_ = self.execute_from_django(
                itemtypes_api.manage_collection_item,
                request,
                "update",
                collection_id,
                item_id,
                skip_valid_check=True,
                collection_id=collection_id,
            )
        elif request.method == "DELETE":
            _ = self.get_collection_or_404_or_403(collection_id, self.perm_delete)
            response_ = self.execute_from_django(
                itemtypes_api.manage_collection_item,
                request,
                "delete",
                collection_id,
                item_id,
                skip_valid_check=True,
                collection_id=collection_id,
            )
        elif request.method == "OPTIONS":
            feature_layer = self.get_collection_or_404_or_403(
                collection_id, self.perm_view, include_public=True
            ).get()
            response_ = self.execute_from_django(
                itemtypes_api.manage_collection_item,
                request,
                "options",
                collection_id,
                item_id,
                skip_valid_check=True,
                collection_id=collection_id,
            )
            self.overwrite_allow(response_, feature_layer, "/items/{featureId}")
        else:
            raise BadRequest()

        return response_

    def get_value_violation(self, request: HttpRequest, collection_id: str) -> HttpResponse | None:
        """Answers 400 if a property of the written item is not in the `oneOf` / `enum`
        list of its field. The database does not check value lists, so this is the check.

        :returns: Django HTTP Response on violation, None otherwise
        """
        try:
            payload = json.loads(request.body)
        except (json.JSONDecodeError, UnicodeDecodeError):
            # malformed bodies are answered by pygeoapi
            return None
        feature_layers = self.accessible_feature_layers(request, collection_id)
        if not feature_layers or not isinstance(payload, dict):
            return None

        feature_layer = feature_layers[0]
        constraints = self.get_field_constraints(
            feature_layer, self.get_visible_fields(feature_layer)
        )
        properties = payload.get("properties") or {}
        for name, schema in constraints.items():
            value = properties.get(name)
            if value is None:
                continue
            if "oneOf" in schema:
                allowed = [option["const"] for option in schema["oneOf"]]
            else:
                allowed = schema.get("enum")
            if allowed is not None and value not in allowed:
                return JsonResponse(
                    {
                        "code": "InvalidParameterValue",
                        "description": f"Value {value!r} is not allowed for {name}",
                    },
                    status=HTTPStatus.BAD_REQUEST,
                )
        return None

    def handle_runtime_config(
        self, request: HttpRequest, collection_id: str | None = None, with_openapi=False
    ) -> tuple[dict, dict]:
        """Builds the pygeoapi config for the accessible feature layers of the request.


        Args:
            request: Django HTTP Request
            collection_id: restricts the config to this collection if set
            with_openapi: builds the OpenAPI document, it is only read by the openapi
                endpoint and loads every provider

        Returns:
            pygeoapi server config and OpenAPI document
        """
        server_config = ServerConfig().get()
        server_config["server"]["url"] = (
            f"{request.scheme}://{request.get_host()}{reverse(self.landing_url_name)}"
        )
        feature_layers = self.accessible_feature_layers(request, collection_id)

        # FIXME: the ObjectPermissionChecker does not take the organisation Membership into account.
        # It is only used to populate the "editable" flag in the provider metadata; the actual
        # editing requests are validated independently by "get_collection_or_404_or_403".
        # For a public FeatureLayer on which the User holds permissions but has no active
        # Membership, the feature may therefore wrongly be reported as "editable".
        permission_checker = ObjectPermissionChecker(request.user)

        permission_objects = self.permission_objects(feature_layers)
        if permission_objects:
            permission_checker.prefetch_perms(permission_objects)
        for feature_layer in feature_layers:
            server_config["resources"][self.collection_key(feature_layer)] = self.create_resource(
                feature_layer, permission_checker
            )
        openapi_config = {}
        if with_openapi:
            openapi_config = get_oas(server_config)
            for feature_layer in feature_layers:
                self.restrict_openapi_paths(
                    openapi_config,
                    self.collection_key(feature_layer),
                    self.granted_write_perms(feature_layer, permission_checker),
                )
        return server_config, openapi_config

    def _accessible_layers_queryset(self, request: HttpRequest) -> QuerySet:
        return self.refine_accessible_layers(
            self.model.objects.accessible_objects(
                request.georama_organisation,
                request.user,
                [self.perm_view],
                include_public=True,
            )
        )

    def _get_accessible_layers_cached(
        self, request: HttpRequest, project=None
    ) -> list[FeatureLayer]:
        if project is not None:
            if project.id not in self._cache_layers_per_project:
                self._cache_layers_per_project[project.id] = list(
                    self._accessible_layers_queryset(request).filter(datasource__project=project)
                )
            return self._cache_layers_per_project[project.id]

        layers = list(self._accessible_layers_queryset(request))
        by_project: dict[UUID, list] = defaultdict(list)
        for layer in layers:
            by_project[layer.datasource.project_id].append(layer)
        self._cache_layers_per_project.update(by_project)
        return layers

    def accessible_feature_layers(
        self, request: HttpRequest, collection_id: str | None = None
    ) -> list[FeatureLayer]:
        if collection_id is None:
            return self._get_accessible_layers_cached(request)
        try:
            return list(
                self._accessible_layers_queryset(request).filter(
                    id=self.collection_identifier(collection_id)
                )
            )
        except ValidationError:
            # not a valid identifier, pygeoapi answers with 404
            return []

    def refine_accessible_layers(self, feature_layers: QuerySet) -> QuerySet:
        """Narrows the accessible layers down to the ones the mount serves as collections.

        The permission check is done already, this is only about what a mount is able to
        serve and what it reads later on, so it prefetches that in one go. Other mounts
        override it, e.g. the webgis one keeps only the layers on a vector datasource.

        Args:
            feature_layers: the layers the user may view

        Returns:
            the layers served as collections, with their fields prefetched
        """
        return feature_layers.prefetch_related("fields__datasource_field")

    @staticmethod
    def handle_crs_setting(crs: str):
        import pygeoapi.api as runtime_api

        if crs not in runtime_api.DEFAULT_CRS_LIST:
            runtime_api.DEFAULT_CRS_LIST.append(crs)

    def create_ogr_provider(
        self,
        feature_layer: FeatureLayer,
        editable: bool,
        features_properties: list[Field],
    ) -> dict:
        vector = self.get_vector(feature_layer)
        source = vector.source_to_qsl

        crs = vector.crs_to_qsl
        available_crs_list = self.get_available_crs_list(crs)

        # TODO: make this configurable
        driver_lookup = {"SHP": "ESRI Shapefile", "GPKG": "GPKG", "GDB": "OpenFileGDB"}

        # The geometry column name may differ, setting it to None works for all cases
        geom_field = None
        geom_type = vector.geometry_type_wkb

        field_constraints = self.get_field_constraints(feature_layer, features_properties)

        provider_definition = {
            "type": "feature",
            "name": "OG_OGR",
            "data": {
                "source_type": driver_lookup[source.ogr.path.split(".")[-1].upper()],
                "source": os.path.join(
                    Config().path,
                    vector.project.organisation_folder,
                    os.path.dirname(vector.project.path),
                    source.ogr.path,
                ),
                "source_capabilities": {"paging": True},
            },
            "editable": editable,
            "crs": available_crs_list,
            "storage_crs": crs.ogc_uri if crs is not None else self.CRS84_URI,
            # OGR sources have no key in the QSL export, the OGR provider needs the name of
            # the identifier column anyway
            "id_field": vector.primary_key_field_name or "fid",
            "layer": (
                source.ogr.layer_name
                if source.ogr.layer_name is not None
                else os.path.basename(source.ogr.path).split(".")[0]
            ),
            "geom_field": geom_field,
            "geom_type": geom_type,
            "properties": [f.name for f in features_properties],
            "field_constraints": field_constraints,
        }

        return provider_definition

    def create_postgres_provider(
        self,
        feature_layer: FeatureLayer,
        editable: bool,
        features_properties: list[Field],
    ) -> dict:
        vector = self.get_vector(feature_layer)
        source = vector.source_to_qsl

        crs = vector.crs_to_qsl
        available_crs_list = self.get_available_crs_list(crs)

        geom_field = source.postgres.geometry_column if vector.is_spatial else None
        geom_type = vector.geometry_type_wkb

        field_constraints = self.get_field_constraints(feature_layer, features_properties)

        # Layers using a pg_service only carry the service name: QSL does not resolve it
        # at export so that no credentials end up stored in the database. The connection
        # info is therefore resolved by libpq at connection time.
        # None values are dropped by SQLAlchemy/psycopg2, so libpq falls back to the
        # pg_service (PGSERVICEFILE) for everything not set explicitly in the project
        data = {
            "host": source.postgres.host,
            "dbname": source.postgres.dbname,
            "user": source.postgres.username,
            "password": source.postgres.password,
            "search_path": [source.postgres.schema],
        }
        if source.postgres.port is not None:
            data["port"] = source.postgres.port

        # pygeoapi passes "options" as psycopg2 connect args
        options = {}
        if source.postgres.ssl_mode_text:
            options["sslmode"] = source.postgres.ssl_mode_text
        if source.postgres.service is not None:
            options["service"] = source.postgres.service
            if source.postgres.port is None:
                # pygeoapi defaults a missing port to 5432 which would override the one
                # of the service, SQLAlchemy omits a port 0 from the connection args
                data["port"] = 0

        provider_definition = {
            "type": "feature",
            "name": "OG_SQL",
            "data": data,
            "options": options,
            "editable": editable,
            "crs": available_crs_list,
            "storage_crs": crs.ogc_uri if crs is not None else self.CRS84_URI,
            "id_field": source.postgres.key,
            "table": source.postgres.table,
            "geom_field": geom_field,
            "geom_type": geom_type,
            "properties": [f.name for f in features_properties],
            "field_constraints": field_constraints,
            "field_representations": self.get_field_representations(features_properties),
        }

        return provider_definition

    @staticmethod
    def get_field_representations(features_properties: list) -> dict:
        """The labels stored values are delivered with on read, as QGIS Server does for
        ValueMap widgets. Empty when switched off by setting.
        """
        if not settings.FEATURES_REPRESENT_VALUES:
            return {}
        representations = {}
        for properties in features_properties:
            field: DatasourceField = properties.datasource_field
            if not field.definition or field.field_definition_qsl.editor_widget is None:
                continue
            value_map = field.field_definition_qsl.editor_widget.value_map
            if value_map is not None:
                representations[str(properties.name)] = {
                    entry.key: entry.description for entry in value_map.entries
                }
        return representations

    def create_resource(
        self, feature_layer: FeatureLayer, permission_checker: ObjectPermissionChecker
    ) -> dict:
        editable = self.is_editable(feature_layer, permission_checker)

        features_properties = self.get_visible_fields(feature_layer)

        vector = self.get_vector(feature_layer)
        if vector.driver.upper() == "POSTGRES":
            provider = self.create_postgres_provider(feature_layer, editable, features_properties)
        elif vector.driver.upper() == "OGR":
            provider = self.create_ogr_provider(feature_layer, editable, features_properties)
        else:
            raise NotImplementedError

        return {
            "type": "collection",
            "title": feature_layer.metadata.title,
            "description": feature_layer.metadata.description,
            # TODO: add keywords into models
            "keywords": [],
            "linked-data": {
                "context": [
                    {"datetime": "https://schema.org/DateTime"},
                    {
                        "vocab": "https://example.com/vocab#",
                        "stn_id": "vocab:stn_id",
                        "value": "vocab:value",
                    },
                ]
            },
            "links": [],
            "extents": {
                "spatial": {
                    # geometryless datasources have no bbox, pygeoapi needs an extent anyway
                    "bbox": vector.bbox_to_list or self.WORLD_BBOX,
                    "crs": self.CRS84_URI,
                }
            },
            "providers": [provider],
            "limits": self.get_limits(feature_layer),
        }

    def collection_identifier(self, collection_id: str) -> str:
        """The identifier of the layer behind a collection id, the same by default."""
        return collection_id

    def collection_key(self, feature_layer) -> str:
        """The collection id a layer is served with."""
        return str(feature_layer.identifier)

    def is_editable(self, feature_layer, permission_checker: ObjectPermissionChecker) -> bool:
        """Sets the one `editable` flag pygeoapi knows per provider, as soon as any write is
        granted. Which write exactly is sorted out in the headers and the spec.

        Args:
            feature_layer: the layer behind the collection
            permission_checker: the prefetched permissions of the requesting user

        Returns:
            True if the user may write to the collection in any way
        """
        return bool(self.granted_write_perms(feature_layer, permission_checker))

    def granted_write_perms(
        self, feature_layer, permission_checker: ObjectPermissionChecker
    ) -> set[str]:
        """The write permissions the user holds on a collection, the single source the
        provider flag, the `Allow` header and the OpenAPI document all read from.

        Args:
            feature_layer: the layer behind the collection
            permission_checker: the permissions of the requesting user

        Returns:
            the granted ones of create, update and delete, empty if the datasource can't
            be written by pygeoapi anyway
        """
        if self.get_vector(feature_layer).driver.upper() != "POSTGRES":
            # the OGR provider of pygeoapi which is patched by us
            # does not implement create / update / delete
            logging.debug(
                f"The layer {feature_layer} was configured in Georama as editable but "
                f"thats currently not supported due to restrictions"
            )
            return set()
        return {
            perm
            for perm in (self.perm_create, self.perm_update, self.perm_delete)
            if self.has_write_perm(feature_layer, perm, permission_checker)
        }

    def permission_objects(self, feature_layers: list) -> list:
        """The objects permissions are prefetched for. Mounts which grant writing on
        something else override it, e.g. the webgis one prefetches on themes.
        """
        return feature_layers

    def has_write_perm(
        self, feature_layer, perm: str, permission_checker: ObjectPermissionChecker
    ) -> bool:
        """Looks up a single write permission on the layer itself. Mounts which grant
        writing on something else override it, e.g. the webgis one asks the theme.

        Args:
            feature_layer: the layer behind the collection
            perm: the write permission in question
            permission_checker: the permissions of the requesting user

        Returns:
            True if the user holds the permission
        """
        return perm in permission_checker.get_perms(feature_layer)

    def write_perms_by_path(self) -> dict[str, dict[str, str]]:
        """Which write method lives on which path below a collection and which permission
        grants it. The paths are the ones pygeoapi uses in its OpenAPI document, so the
        `Allow` header and the spec read from the very same lookup.

        Returns:
            path suffix below the collection to HTTP method to permission
        """
        return {
            "/items": {"POST": self.perm_create},
            "/items/{featureId}": {"PUT": self.perm_update, "DELETE": self.perm_delete},
        }

    def overwrite_allow(self, response: HttpResponse, feature_layer, path: str):
        """Puts only the granted write methods into the `Allow` header, pygeoapi announces
        all of them once a provider is editable. Clients like GeoGirafe read it to
        decide which edit tools they offer.

        Args:
            response: the OPTIONS answer of pygeoapi
            feature_layer: the layer behind the collection
            path: the key of `write_perms_by_path` the request went to
        """
        if not response.has_header("Allow"):
            # pygeoapi sets it on a successful answer only, errors stay as they are
            return
        granted_perms = self.granted_write_perms(
            feature_layer, ObjectPermissionChecker(self.request.user)
        )
        write_methods = [
            method
            for method, perm in self.write_perms_by_path()[path].items()
            if perm in granted_perms
        ]
        response["Allow"] = ", ".join(["HEAD", "GET", *write_methods])

    def restrict_openapi_paths(
        self, openapi_config: dict, collection_key: str, granted_perms: set[str]
    ):
        """Drops the write operations of a collection the user isn't granted from the
        OpenAPI document, it is built per request anyway.

        Args:
            openapi_config: the OpenAPI document as pygeoapi built it
            collection_key: the collection id the layer is served with
            granted_perms: the write permissions the user holds on the layer
        """
        for path, perms_by_method in self.write_perms_by_path().items():
            operations = openapi_config["paths"].get(f"/collections/{collection_key}{path}", {})
            for method, perm in perms_by_method.items():
                if perm not in granted_perms:
                    # pygeoapi keys the operations lowercase, a missing one is fine since
                    # it only adds writes to editable providers
                    operations.pop(method.lower(), None)

    def get_vector(self, feature_layer) -> Vector:
        """The vector datasource the collection is served from."""
        return feature_layer.datasource

    def get_field_constraints(self, feature_layer: FeatureLayer, features_properties: list) -> dict:
        vector = self.get_vector(feature_layer)
        reference_resolver = ReferenceResolver(
            layer_id=vector.qgis_layer_id,
            relations=self.get_relations(vector.project),
            targets=self.get_reference_targets(vector.project),
        )
        return DatasetFieldConstraints.create(
            features_properties, vector.geometry_type_wkb, reference_resolver
        )

    @staticmethod
    def get_relations(project) -> list[Relation]:
        if not project.config:
            # a project without export has no relations
            return []
        return project.config_as_dataclass.relations

    def get_reference_targets(self, project) -> dict[str, ReferenceTarget]:
        """The layers of the project published on this mount, keyed by QGIS layer id.
        Only layers with a primary key field can be referenced.
        """
        targets: dict[str, ReferenceTarget] = {}
        for layer in self.get_reference_target_layers(project):
            vector = self.get_vector(layer)
            key_field = vector.primary_key_field_name
            if key_field is not None:
                targets[vector.qgis_layer_id] = ReferenceTarget(
                    self.collection_key(layer), key_field
                )
        return targets

    def get_reference_target_layers(self, project) -> list[FeatureLayer]:
        """The layers of the project which are served on this mount."""
        return self._get_accessible_layers_cached(self.request, project=project)

    def get_visible_fields(self, feature_layer: FeatureLayer) -> list[Field]:
        return [p for p in feature_layer.fields.all() if p.visible]

    def get_limits(self, feature_layer: FeatureLayer) -> dict:
        return {
            "on_exceed": feature_layer.on_exceed,
            "max_items": feature_layer.max_items,
            "default_items": feature_layer.default_items,
        }

    def get_available_crs_list(self, crs):
        if crs is None:
            available_crs_list = []
        else:
            self.handle_crs_setting(crs.ogc_uri)
            available_crs_list = [crs.ogc_uri]
        available_crs_list += [
            "http://www.opengis.net/def/crs/OGC/0/CRS84",
            "https://www.opengis.net/def/crs/OGC/0/CRS84",
        ]

        if Config().default_crs not in available_crs_list:
            available_crs_list.append(Config().default_crs)

        return available_crs_list


class DatasetFieldConstraints:
    VALUE_MAP_CASTS = {"integer": int, "number": float}

    @staticmethod
    def create(
        field_properties: list[Field],
        geom_type: str,
        reference_resolver: ReferenceResolver,
    ) -> dict:
        field_constraints: dict[str, dict] = {}

        for properties in field_properties:
            field_constraints[str(properties.name)] = DatasetFieldConstraints.create_schema(
                properties, reference_resolver
            )

        return field_constraints

    @staticmethod
    def create_schema(properties: Field, reference_resolver: ReferenceResolver) -> dict:
        field: DatasourceField = properties.datasource_field

        schema: dict[str, str | int | float | bool] = {
            "title": field.alias or properties.name,
            "type": field.type_oapif,
        }

        if field.type_oapif_format:
            schema["format"] = field.type_oapif_format

        if field.comment:
            schema["description"] = field.comment

        if not field.nullable:
            schema["required"] = True

        if field.precision and field.precision > 0 and field.type_oapif == "number":
            # Specify how many decimal places are allowed
            try:  # noqa: SIM105
                schema["multipleOf"] = 1 / 10**field.precision
            except ValueError:
                pass

        if field.length and field.type_oapif == "string":
            schema["maxLength"] = field.length

        if field.length and (field.type_oapif in ["number", "integer"]):
            try:
                # Set max digits, e.g. 9999 for length=4
                schema["maximum"] = 10**field.length - 1
                if schema["multipleOf"]:
                    # Add decimal places, e.g. 9999.99
                    schema["maximum"] += 1 - schema["multipleOf"]
            except ValueError:
                pass
            except KeyError:
                pass

        if field.definition:
            qsl_field = field.field_definition_qsl
            if qsl_field.is_primary_key and qsl_field.is_generated:
                # generated identifier, the client must not send it
                schema.pop("required", None)
                schema["readOnly"] = True
            widget = qsl_field.editor_widget
            if widget is not None and widget.value_map is not None:
                schema.update(
                    DatasetFieldConstraints.value_map_constraints(
                        widget.value_map, field.type_oapif
                    )
                )
            if widget is not None and widget.range is not None:
                schema.update(DatasetFieldConstraints.range_constraints(widget.range))
            schema.update(reference_resolver.keywords(str(properties.name), widget))

        return schema

    @staticmethod
    def value_map_constraints(value_map: ValueMap, type_oapif: str) -> dict:
        """Maps a QGIS ValueMap to `oneOf`, `enum` only where key and description are equal.

        Keys are cast to the schema type, a key which does not fit is left out of the list.
        """
        cast = DatasetFieldConstraints.VALUE_MAP_CASTS.get(type_oapif, str)
        entries = []
        for entry in value_map.entries:
            try:
                entries.append((cast(entry.key), entry))
            except ValueError:
                continue

        constraints: dict = {
            "oneOf": [{"const": key, "title": entry.description} for key, entry in entries],
        }
        if entries and all(entry.key == entry.description for _, entry in entries):
            constraints["enum"] = [key for key, _ in entries]
        return constraints

    @staticmethod
    def range_constraints(widget_range: Range) -> dict:
        constraints = {}
        if widget_range.minimum is not None:
            constraints["minimum"] = widget_range.minimum
        if widget_range.maximum is not None:
            constraints["maximum"] = widget_range.maximum
        return constraints
