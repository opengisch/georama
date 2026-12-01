from importlib import import_module
from typing import TYPE_CHECKING

import psycopg
import pytest
from django.conf import settings
from django.core.cache import cache
from faker import Faker
from faker.utils.loading import find_available_providers
from guardian.shortcuts import assign_perm
from qgis_server_light.interface.common import Crs
from qgis_server_light.interface.dispatcher.common import Status
from qgis_server_light.interface.job.common.input import QslJobLayer
from qgis_server_light.interface.job.common.output import JobResult
from qgis_server_light.interface.job.process.description import (
    QSL_LAYER_FORMAT,
    InputDescription,
    OutputDescription,
    ProcessDescription,
    ProcessDescriptions,
    QslLayerKind,
    QslLayerMarker,
    Schema,
)

from georama.core.factories import (
    AdminUserFactory,
    MembershipFactory,
    OrganisationFactory,
    UserFactory,
)
from georama.features.factories import FeatureLayerFactory
from georama.features.factories import MetadataFactory as FeatureLayerMetadataFactory
from georama.features.models.feature_layer import FeatureLayerUserObjectPermission
from georama.integration.factories import (
    FieldFactory,
    ProjectFactory,
    RasterFactory,
    VectorFactory,
)
from georama.maps.apps import qsl_redis_queue
from georama.maps.factories import MetadataFactory as MapsWmsLayerMetadataFactory
from georama.maps.factories import WmsLayerFactory
from georama.maps.maps_config import Config
from georama.maps.models.wms_layer import WmsLayerUserObjectPermission
from georama.processes.apps import qsl_redis_state_queue
from georama.processes.models import Process, ProcessInput
from georama.webgis.factories import MetadataFactory as WebGisMetadataFactory
from georama.webgis.factories import ThemeFactory
from georama.webgis.factories import WmsLayerFactory as WebGisWmsLayerFactory
from georama.webgis.models.theme import ThemeUserObjectPermission

if TYPE_CHECKING:
    from georama.core.common.faker.gis import Dataset


@pytest.fixture
def admin_user_name():
    yield "admin"


@pytest.fixture
def admin_password():
    yield "admin"


@pytest.fixture
def admin_email():
    yield "admin@example.org"


@pytest.fixture
def admin_user(admin_user_name, admin_password, admin_email):
    admin = AdminUserFactory.create(
        username=admin_user_name,
        email=admin_email,
        is_staff=True,
        is_superuser=True,
        password=admin_password,
    )
    yield admin
    admin.delete()


@pytest.fixture
def organisation():
    organisation = OrganisationFactory.create()
    yield organisation
    organisation.delete()


@pytest.fixture
def organisation_public_access():
    organisation = OrganisationFactory.create(public_access=True)
    yield organisation
    organisation.delete()


@pytest.fixture
def organisation_non_public_access():
    organisation = OrganisationFactory.create(public_access=False)
    yield organisation
    organisation.delete()


@pytest.fixture
def membership(organisation):
    membership = MembershipFactory.create(organisation=organisation)
    yield membership
    membership.delete()


@pytest.fixture
def membership_public_organisation(organisation_public_access):
    membership = MembershipFactory.create(organisation=organisation_public_access)
    yield membership
    membership.delete()


@pytest.fixture
def membership_global():
    membership = MembershipFactory.create(organisation=None)
    yield membership
    membership.delete()


@pytest.fixture
def membership_non_public_organisation(organisation_non_public_access):
    membership = MembershipFactory.create(organisation=organisation_non_public_access)
    yield membership
    membership.delete()


@pytest.fixture
def user_user_name():
    yield "limu"


@pytest.fixture
def user_first_name():
    yield "Lieschen"


@pytest.fixture
def user_last_name():
    yield "Müller"


@pytest.fixture
def user_password():
    yield "oh-my-secret"


@pytest.fixture
def user_email(user_user_name):
    yield f"{user_user_name}@example.org"


@pytest.fixture
def user(user_user_name, user_first_name, user_last_name, user_email, user_password):
    user = UserFactory.create(
        username=user_user_name,
        password=user_password,
        first_name=user_first_name,
        last_name=user_last_name,
        email=user_email,
        is_staff=False,
        is_superuser=False,
    )
    yield user
    user.delete()


@pytest.fixture
def user_with_membership_global(user, membership_global):
    user.memberships.add(membership_global)
    user.save()
    yield user


@pytest.fixture
def user_with_dedicated_membership_non_public(user, membership_non_public_organisation):
    user.memberships.add(membership_non_public_organisation)
    user.save()
    yield user


@pytest.fixture
def project_global_organisation():
    project = ProjectFactory.create(organisation=None)
    yield project
    project.delete()


@pytest.fixture
def schema_name():
    return "test_data"


@pytest.fixture
def db_connection():
    conn = psycopg.connect(
        dbname=settings.DB_NAME,
        user=settings.DB_USER,
        password=settings.DB_PW,
        host=settings.DB_HOST,
        port=settings.DB_PORT,
    )
    try:
        yield conn
    finally:
        conn.close()


@pytest.fixture
def db_schema(schema_name, db_connection):
    with db_connection.cursor() as cur:
        cur.execute(f"CREATE SCHEMA {schema_name};")
    db_connection.commit()
    yield
    with db_connection.cursor() as cur:
        cur.execute(f"DROP SCHEMA IF EXISTS {schema_name} CASCADE;")
    db_connection.commit()


@pytest.fixture
def global_vector_dataset(project_global_organisation, db_schema, schema_name, db_connection):
    meta_providers_modules = [
        "georama.core.common.faker",
    ]
    providers = find_available_providers([import_module(path) for path in meta_providers_modules])
    fake = Faker(locale="de_CH", providers=providers)
    dataset: Dataset = fake.vector_datasets(schema_name, amount=1)[0]
    with db_connection.cursor() as cur:
        cur.execute(dataset.create_table_sql)
        cur.execute(dataset.insert_values_sql)
    db_connection.commit()
    vector = VectorFactory.create(
        project=project_global_organisation,
        name=dataset.name,
        geometry_type_wkb=dataset.geometry_type_wkb,
        geometry_type_simple=dataset.geometry_type_simple,
        crs={
            "auth_id": f"EPSG:{dataset.epsg_id}",
            "ogc_uri": f"http://www.opengis.net/def/crs/EPSG/0/{dataset.epsg_id}",
            "ogc_urn": f"urn:ogc:def:crs:EPSG::{dataset.epsg_id}",
            "postgis_srid": dataset.epsg_id,
        },
        driver="postgres",
        source={
            "ogr": None,
            "wfs": None,
            "wms": None,
            "xyz": None,
            "gdal": None,
            "wmts": None,
            "postgres": {
                "key": "id",
                "sql": None,
                "host": settings.DB_HOST,
                "port": settings.DB_PORT,
                "srid": f"{dataset.epsg_id}",
                "type": None,
                "table": dataset.table_name.lower(),
                "dbname": settings.DB_NAME,
                "schema": schema_name,
                "service": None,
                "sslmode": 0,
                "password": settings.DB_PW,
                "username": settings.DB_USER,
                "ssl_mode_text": "prefer",
                "geometry_column": dataset.geometry_field_name,
                "check_primary_key_unicity": None,
            },
            "vector_tile": None,
        },
        bbox="{},{},{},{}".format(*fake.bounds()),
        bbox_wgs84="{},{},{},{}".format(*fake.bounds_wgs84()),
    )
    for field in dataset.selected_fields:
        FieldFactory.create(
            datasource=vector,
            name=field.name,
            type=field.type,
            alias=field.alias,
            nullable=field.nullable,
            type_oapif=field.type_oapif,
            is_primary_key=field.is_primary_key,
            length=field.length,
            precision=field.precision,
            type_oapif_format=field.type_oapif_format,
            type_wfs=field.type_wfs,
            comment=field.comment,
        )
    yield vector
    vector.delete()


@pytest.fixture
def global_geometryless_vector(project_global_organisation):
    # a lookup table, it has no geometry and so no crs and no bbox either
    vector = VectorFactory.create(
        project=project_global_organisation,
        name="land_use_types",
        fields=[],
        driver="ogr",
        is_spatial=False,
        crs=None,
        bbox=None,
        bbox_wgs84=None,
        geometry_type_simple=None,
        geometry_type_wkb=None,
        styles=[],
    )
    yield vector
    vector.delete()


@pytest.fixture
def global_wms_layer_public_queryable_geometryless(global_geometryless_vector):
    layer = WmsLayerFactory.create(
        public=True,
        queryable=True,
        datasource=global_geometryless_vector,
        metadata=MapsWmsLayerMetadataFactory.create(title="Global Public Queryable Geometryless"),
        extent=None,
        extent_wgs84=None,
    )
    yield layer
    layer.delete()


@pytest.fixture
def global_wms_layer_public_queryable(global_vector_dataset):
    layer = WmsLayerFactory.create(
        public=True,
        queryable=True,
        datasource=global_vector_dataset,
        metadata=MapsWmsLayerMetadataFactory.create(title="Global Public Queryable"),
    )
    yield layer
    layer.delete()


@pytest.fixture
def global_wms_layer_public_non_queryable(global_vector_dataset):
    layer = WmsLayerFactory.create(
        public=True,
        queryable=False,
        datasource=global_vector_dataset,
        metadata=MapsWmsLayerMetadataFactory.create(title="Global Public NonQueryable"),
    )
    yield layer
    layer.delete()


@pytest.fixture
def global_wms_layer_non_public_queryable(global_vector_dataset):
    layer = WmsLayerFactory.create(
        public=False,
        queryable=True,
        datasource=global_vector_dataset,
        metadata=MapsWmsLayerMetadataFactory.create(title="Global NonPublic Queryable"),
    )
    yield layer
    layer.delete()


@pytest.fixture
def user_with_membership_global_wms_layer_permission(
    user_with_membership_global, global_wms_layer_non_public_queryable
):
    assign_perm(
        "view_published_wms_layer",
        user_with_membership_global,
        global_wms_layer_non_public_queryable,
    )
    yield user_with_membership_global
    WmsLayerUserObjectPermission.objects.all().delete()


@pytest.fixture
def global_webgis_theme_public(project_global_organisation):
    theme = ThemeFactory.create(
        project=project_global_organisation,
        public=True,
        metadata=WebGisMetadataFactory.create(title="Global Public Theme"),
    )
    yield theme
    theme.delete()


@pytest.fixture
def global_webgis_theme_non_public(project_global_organisation):
    theme = ThemeFactory.create(
        project=project_global_organisation,
        public=False,
        metadata=WebGisMetadataFactory.create(title="Global NonPublic Theme"),
    )
    yield theme
    theme.delete()


@pytest.fixture
def global_webgis_wms_layer_public_theme(global_vector_dataset, global_webgis_theme_public):
    layer = WebGisWmsLayerFactory.create(
        queryable=True,
        datasource=global_vector_dataset,
        metadata=WebGisMetadataFactory.create(title="Global Public Theme Layer"),
        theme=global_webgis_theme_public,
    )
    yield layer
    layer.delete()


@pytest.fixture
def global_webgis_wms_layer_non_public_theme(global_vector_dataset, global_webgis_theme_non_public):
    layer = WebGisWmsLayerFactory.create(
        queryable=True,
        datasource=global_vector_dataset,
        metadata=WebGisMetadataFactory.create(title="Global NonPublic Theme Layer"),
        theme=global_webgis_theme_non_public,
    )
    yield layer
    layer.delete()


@pytest.fixture
def user_with_membership_global_webgis_theme_permission(
    user_with_membership_global, global_webgis_wms_layer_non_public_theme
):
    assign_perm(
        "view_published_theme",
        user_with_membership_global,
        global_webgis_wms_layer_non_public_theme.theme,
    )
    yield user_with_membership_global
    ThemeUserObjectPermission.objects.all().delete()


@pytest.fixture
def global_feature_layer_public(global_vector_dataset):
    layer = FeatureLayerFactory.create(
        public=True,
        datasource=global_vector_dataset,
        metadata=FeatureLayerMetadataFactory.create(title="Global Public"),
    )
    yield layer
    layer.delete()


@pytest.fixture
def global_feature_layer_nonpublic(global_vector_dataset):
    layer = FeatureLayerFactory.create(
        public=False,
        datasource=global_vector_dataset,
        metadata=FeatureLayerMetadataFactory.create(title="Global NonPublic"),
    )
    yield layer
    layer.delete()


@pytest.fixture
def user_with_membership_global_feature_layer_view_permission(
    user_with_membership_global, global_feature_layer_nonpublic
):
    assign_perm(
        "view_objects_on_published_layer",
        user_with_membership_global,
        global_feature_layer_nonpublic,
    )
    yield user_with_membership_global
    FeatureLayerUserObjectPermission.objects.all().delete()


@pytest.fixture
def user_with_membership_global_feature_layer_create_permission(
    user_with_membership_global,
    global_feature_layer_nonpublic,
    user_with_membership_global_feature_layer_view_permission,
):
    assign_perm(
        "create_objects_on_published_layer",
        user_with_membership_global,
        global_feature_layer_nonpublic,
    )
    yield user_with_membership_global
    FeatureLayerUserObjectPermission.objects.all().delete()


@pytest.fixture
def user_with_membership_global_feature_layer_delete_permission(
    user_with_membership_global,
    global_feature_layer_nonpublic,
    user_with_membership_global_feature_layer_view_permission,
):
    assign_perm(
        "delete_objects_on_published_layer",
        user_with_membership_global,
        global_feature_layer_nonpublic,
    )
    yield user_with_membership_global
    FeatureLayerUserObjectPermission.objects.all().delete()


@pytest.fixture
def user_with_membership_global_feature_layer_update_permission(
    user_with_membership_global,
    global_feature_layer_nonpublic,
    user_with_membership_global_feature_layer_view_permission,
):
    assign_perm(
        "update_objects_on_published_layer",
        user_with_membership_global,
        global_feature_layer_nonpublic,
    )
    yield user_with_membership_global
    FeatureLayerUserObjectPermission.objects.all().delete()


@pytest.fixture
def crs_factory():
    """Creates crs as QSL resolves them, `None` creates a crs without identifiers."""

    def create_crs(code: int | None, axis_inverted: bool = False) -> Crs:
        if code is None:
            return Crs()
        return Crs(
            auth_id=f"EPSG:{code}",
            postgis_srid=code,
            ogc_uri=f"http://www.opengis.net/def/crs/EPSG/0/{code}",
            ogc_urn=f"urn:ogc:def:crs:EPSG::{code}",
            axis_inverted=axis_inverted,
        )

    yield create_crs


@pytest.fixture(autouse=True)
def empty_cache():
    """The counters of failed logins and of executions live in the cache, every test
    starts without any.
    """
    cache.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def resolved_other_crs(crs_factory):
    """The other crs are resolved by QSL at runtime, which is not available in tests."""
    other_crs = [crs_factory(3857), crs_factory(4326, axis_inverted=True)]
    Config.resolved_other_crs.update({"maps": other_crs, "webgis": other_crs})
    yield Config.resolved_other_crs
    Config.resolved_other_crs.clear()


@pytest.fixture
def posted_jobs(monkeypatch):
    """Replaces the queue, the answer is set by the test via `posted_jobs.answer`."""

    class PostedJobs(list):
        answer: tuple[JobResult, str]

    jobs = PostedJobs()

    async def post(job_parameter, timeout):
        jobs.append(job_parameter)
        return jobs.answer

    monkeypatch.setattr(qsl_redis_queue, "post", post)
    yield jobs


@pytest.fixture
def render_job_result():
    """Answer of QSL for render jobs, see `posted_jobs`."""
    yield JobResult(id="job", data=b"png", content_type="image/png"), Status.SUCCESS.value


@pytest.fixture
def failed_render_job_result():
    """Answer of QSL for render jobs it could not render, see `posted_jobs`."""
    yield JobResult(id="job", data="error", content_type="text/plain"), Status.FAILURE.value


@pytest.fixture
def qsl_job_layer():
    yield QslJobLayer(
        id="layer", name="layer", source="{}", remote=True, folder_name="", driver="wms"
    )


@pytest.fixture
def state_queue(monkeypatch):
    """Replaces the state queue of the process-workers. The test sets what the workers
    serve via `state_queue.process_descriptions` and the state the job is read back with
    via `state_queue.job_state`, the submitted jobs are collected in `state_queue.submitted`
    and the dismissed ones in `state_queue.dismissed`.
    """

    class StateQueue:
        process_descriptions = ProcessDescriptions()
        job_state = None

        def __init__(self):
            # each as (job id, job parameter, execution mode)
            self.submitted = []
            # the job ids
            self.dismissed = []

    queue = StateQueue()

    async def process_descriptions():
        return queue.process_descriptions

    async def submit(job_id, job_parameter, execution_mode):
        queue.submitted.append((job_id, job_parameter, execution_mode))

    async def state(job_id):
        return queue.job_state

    async def wait(job_id, to):
        return queue.job_state

    async def dismiss(job_id):
        queue.dismissed.append(job_id)
        return queue.job_state

    monkeypatch.setattr(qsl_redis_state_queue, "process_descriptions", process_descriptions)
    monkeypatch.setattr(qsl_redis_state_queue, "submit", submit)
    monkeypatch.setattr(qsl_redis_state_queue, "state", state)
    monkeypatch.setattr(qsl_redis_state_queue, "wait", wait)
    monkeypatch.setattr(qsl_redis_state_queue, "dismiss", dismiss)
    yield queue


@pytest.fixture
def process_output_dir(settings, tmp_path):
    """The dir the process-workers write the files of the jobs to."""
    settings.PROCESSES_OUTPUT_DIR = str(tmp_path)
    yield tmp_path


@pytest.fixture
def buffer_process_description():
    """`native:buffer` as a process-worker describes it, with fewer inputs."""
    yield ProcessDescription(
        id="native:buffer",
        title="Buffer",
        inputs=[
            InputDescription(
                id="INPUT",
                title="Input layer",
                schema=Schema(
                    type="string",
                    format=QSL_LAYER_FORMAT,
                    x_qsl_layer=QslLayerMarker(
                        kinds=[QslLayerKind.VECTOR],
                        geometry_types=["Point", "Line", "Polygon"],
                        source="QgsProcessingParameterFeatureSource",
                    ),
                ),
            ),
            InputDescription(id="DISTANCE", title="Distance", schema=Schema(type="number")),
            InputDescription(
                id="SEGMENTS",
                title="Segments",
                schema=Schema(type="integer", minimum=1, default=5),
            ),
            InputDescription(
                id="END_CAP_STYLE",
                title="End cap style",
                schema=Schema(
                    type="integer",
                    default=0,
                    one_of=[
                        Schema(const=0, title="Round"),
                        Schema(const=1, title="Flat"),
                        Schema(const=2, title="Square"),
                    ],
                ),
            ),
            InputDescription(
                id="DISSOLVE", title="Dissolve result", schema=Schema(type="boolean", default=False)
            ),
        ],
        outputs=[
            OutputDescription(
                id="OUTPUT",
                title="Buffered",
                schema=Schema(
                    one_of=[
                        Schema(type="string", content_media_type="application/geo+json"),
                        Schema(type="string", content_media_type="application/geopackage+sqlite3"),
                    ]
                ),
            )
        ],
    )


@pytest.fixture
def merge_process_description():
    """`native:mergevectorlayers` as a process-worker describes it, a multiple layer input."""
    yield ProcessDescription(
        id="native:mergevectorlayers",
        title="Merge vector layers",
        inputs=[
            InputDescription(
                id="LAYERS",
                title="Input layers",
                schema=Schema(
                    type="string",
                    format=QSL_LAYER_FORMAT,
                    x_qsl_layer=QslLayerMarker(
                        kinds=[QslLayerKind.VECTOR],
                        geometry_types=["Point", "Line", "Polygon", "Null"],
                        source="QgsProcessingParameterMultipleLayers",
                    ),
                ),
                max_occurs="unbounded",
            ),
        ],
        outputs=[
            OutputDescription(
                id="OUTPUT",
                title="Merged",
                schema=Schema(
                    one_of=[Schema(type="string", content_media_type="application/geo+json")]
                ),
            )
        ],
    )


@pytest.fixture
def export_layers_information_process_description():
    """`native:exportlayersinformation` as a process-worker describes it, a multiple layer
    input of vector and raster layers.
    """
    yield ProcessDescription(
        id="native:exportlayersinformation",
        title="Export layer(s) information",
        inputs=[
            InputDescription(
                id="LAYERS",
                title="Input layer(s)",
                schema=Schema(
                    type="string",
                    format=QSL_LAYER_FORMAT,
                    x_qsl_layer=QslLayerMarker(
                        kinds=[QslLayerKind.VECTOR, QslLayerKind.RASTER],
                        geometry_types=["Point", "Line", "Polygon", "Null"],
                        source="QgsProcessingParameterMultipleLayers",
                    ),
                ),
                max_occurs="unbounded",
            ),
        ],
        outputs=[
            OutputDescription(
                id="OUTPUT",
                title="Output",
                schema=Schema(
                    one_of=[Schema(type="string", content_media_type="application/geo+json")]
                ),
            )
        ],
    )


@pytest.fixture
def buffer_process():
    process = Process.objects.create(algorithm_id="native:buffer", public=True)
    yield process
    process.delete()


@pytest.fixture
def rivers_process_input(project_global_organisation):
    datasource = VectorFactory.create(
        project=project_global_organisation,
        name="rivers",
        geometry_type_simple="Line",
        geometry_type_wkb="LineString",
        driver="ogr",
        source={"ogr": {"path": "rivers.gpkg"}},
        fields=[],
    )
    process_input = ProcessInput.objects.create(datasource=datasource, public=True)
    yield process_input
    process_input.delete()
    datasource.delete()


@pytest.fixture
def places_process_input(project_global_organisation):
    datasource = VectorFactory.create(
        project=project_global_organisation,
        name="places",
        geometry_type_simple="Point",
        geometry_type_wkb="Point",
        driver="ogr",
        source={"ogr": {"path": "places.gpkg"}},
        fields=[],
    )
    process_input = ProcessInput.objects.create(datasource=datasource, public=True)
    yield process_input
    process_input.delete()
    datasource.delete()


@pytest.fixture
def lakes_process_input_non_public(project_global_organisation):
    datasource = VectorFactory.create(
        project=project_global_organisation,
        name="lakes",
        geometry_type_simple="Polygon",
        geometry_type_wkb="Polygon",
        driver="ogr",
        source={"ogr": {"path": "lakes.gpkg"}},
        fields=[],
    )
    process_input = ProcessInput.objects.create(datasource=datasource, public=False)
    yield process_input
    process_input.delete()
    datasource.delete()


@pytest.fixture
def dem_process_input(project_global_organisation):
    datasource = RasterFactory.create(
        project=project_global_organisation,
        name="dem",
        driver="gdal",
        source={"gdal": {"path": "dem.tif"}},
    )
    process_input = ProcessInput.objects.create(datasource=datasource, public=True)
    yield process_input
    process_input.delete()
    datasource.delete()
