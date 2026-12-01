from adrf import routers
from django.urls import include, path
from django.utils.translation import gettext as _
from drf_spectacular import views

from georama.processes.api.viewsets import (
    ConformanceView,
    JobViewSet,
    LandingView,
    ManageJobViewSet,
    ManageProcessInputViewSet,
    ManageProcessViewSet,
    ProcessInputViewSet,
    ProcessViewSet,
)

app_name = "processes"

# like the OGC API below, so the whole app answers without trailing slash
management_router = routers.SimpleRouter(trailing_slash=False)
management_router.register(r"processes", ManageProcessViewSet, basename="process-manager")
management_router.register(r"jobs", ManageJobViewSet, basename="job-manager")
management_router.register(
    r"process_inputs", ManageProcessInputViewSet, basename="process-input-manager"
)

# the OGC API answers without trailing slash, as the paths of Part 1 are written
router = routers.SimpleRouter(trailing_slash=False)
router.register(r"processes", ProcessViewSet, basename="process")
router.register(r"jobs", JobViewSet, basename="job")
router.register(r"process_inputs", ProcessInputViewSet, basename="process-input")

# The OGC API itself, it is what the public schema describes. The app is included as
# `processes` without slash, which is the landing page, so everything below starts with
# a slash. Django only warns about that when `APPEND_SLASH` is on, Georama has it off
api_urlpatterns = [
    path("/", include(router.urls)),
    path("", LandingView.as_view(), name="api-landing"),
    path("/conformance", ConformanceView.as_view(), name="api-conformance"),
]

urlpatterns = [
    *api_urlpatterns,
    path(
        "/schema",
        views.SpectacularAPIView.as_view(
            # mounted as in the root urls, an inserted prefix would end the landing page
            # with a slash
            urlconf=[path("processes", include(api_urlpatterns))],
            custom_settings={
                "TITLE": _("OGC API Processes app of Georama."),
                # only cut off for the names of the operations and their tags
                "SCHEMA_PATH_PREFIX": "/processes",
                # the processes are only known at runtime, they are added per request
                "POSTPROCESSING_HOOKS": [
                    "drf_spectacular.hooks.postprocess_schema_enums",
                    "georama.processes.api.schema.postprocess_accessible_paths",
                ],
            },
        ),
        name="schema",
    ),
    path(
        "/schema/swagger",
        views.SpectacularSwaggerView.as_view(url_name="processes:schema"),
        name="swagger",
    ),
    path(
        "/schema/redoc",
        views.SpectacularRedocView.as_view(url_name="processes:schema"),
        name="redoc",
    ),
    path("/manage/", include(management_router.urls)),
    path(
        "/manage/schema",
        views.SpectacularAPIView.as_view(
            urlconf=management_router.urls,
            custom_settings={
                "TITLE": _("Management API of the Processes app."),
                "SCHEMA_PATH_PREFIX": "",
                "SCHEMA_PATH_PREFIX_INSERT": "processes/manage",
            },
        ),
        name="manage-schema",
    ),
    path(
        "/manage/schema/swagger",
        views.SpectacularSwaggerView.as_view(url_name="processes:manage-schema"),
        name="manage-swagger",
    ),
    path(
        "/manage/schema/redoc",
        views.SpectacularRedocView.as_view(url_name="processes:manage-schema"),
        name="manage-redoc",
    ),
]
