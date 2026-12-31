import logging
import shutil
from math import ceil
from operator import attrgetter

from adrf import mixins
from adrf.mixins import get_data
from asgiref.sync import sync_to_async
from django.contrib.auth import get_user_model
from django.http import FileResponse, Http404
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from flytower.interface.job.common.input import ExecutionMode
from flytower.interface.job.process.description import ProcessDescriptions
from rest_framework import filters, renderers, status
from rest_framework.decorators import action
from rest_framework.exceptions import (
    MethodNotAllowed,
    NotAcceptable,
    NotFound,
    PermissionDenied,
)
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from xsdata.formats.dataclass.serializers import DictEncoder

from georama.core.common.api import (
    GeoramaManagerViewSet,
    GeoramaManagerWithPermissionsViewSet,
    GeoramaModelPermissions,
    GeoramaObjPermViewSetReadOnly,
)
from georama.core.common.menu import ActionType, Breadcrumb, BreadcrumbAction
from georama.core.common.request import GeoramaDrfRequest
from georama.integration.models import Datasource
from georama.processes.adapter import flytower
from georama.processes.api.exceptions import OgcApiException
from georama.processes.api.serializers import (
    JobSerializer,
    NonPublishedProcessSerializer,
    ProcessInputObjectPermissionSerializer,
    ProcessInputPermissionActionSerializer,
    ProcessInputSerializer,
    ProcessObjectPermissionSerializer,
    ProcessPermissionActionSerializer,
    ProcessSerializer,
    PublishFromDatasourceInput,
)
from georama.processes.api.throttling import ExecuteRateThrottle
from georama.processes.interface.ogc_api.processes.part1.v_100.main import (
    Conformance,
    ExceptionDocument,
    ExceptionType,
    Jobs,
    Landing,
    Link,
    Processes,
    StatusCode,
)
from georama.processes.interface.ogc_api.processes.part1.v_100.serializers import (
    ConformanceSerializer,
    ExceptionDocumentSerializer,
    ExecuteSerializer,
    JobsSerializer,
    LandingSerializer,
    ProcessDetailSerializer,
    ProcessesSerializer,
    ResultsSerializer,
    StatusInfoSerializer,
)
from georama.processes.mappers.execute import ExecuteMapper
from georama.processes.mappers.job import JobMapper
from georama.processes.mappers.process_description import ProcessDescriptionMapper
from georama.processes.models.job import Job
from georama.processes.models.process import Process
from georama.processes.models.process_input import ProcessInput
from georama.processes.processes_config import Config

log = logging.getLogger(__name__)

User = get_user_model()


class LandingView(APIView):
    """The landing page of OGC API - Processes."""

    permission_classes = [AllowAny]
    renderer_classes = [renderers.JSONRenderer, renderers.TemplateHTMLRenderer]
    template_name = "processes/drf/landing.html"

    @extend_schema(
        description="The landing page with the links to the API definition, the "
        "conformance and the processes.",
        responses=LandingSerializer,
    )
    def get(self, request, *args, **kwargs):
        context = {
            "view": self,
            "breadcrumbs": [
                Breadcrumb("Processes"),
            ],
            "object": Landing(
                title="Georama OGC API Processes",
                description=Config().landing_description,
                links=[
                    Link(
                        type="application/json",
                        rel="self",
                        href=f"{request.build_absolute_uri(reverse('processes:api-landing'))}?f=json",
                        href_lang="en",
                        title=_("This document as JSON"),
                    ),
                    Link(
                        type="text/html",
                        rel="self",
                        href=f"{request.build_absolute_uri(reverse('processes:api-landing'))}?f=html",
                        href_lang="en",
                        title=_("This document as HTML"),
                    ),
                    Link(
                        type="application/vnd.oai.openapi+json;version=3.0",
                        rel="service-desc",
                        href=f"{request.build_absolute_uri(reverse('processes:schema'))}?f=json",
                        href_lang="en",
                        title=_("The API definition as OpenAPI"),
                    ),
                    Link(
                        type="text/html",
                        rel="service-doc",
                        href=request.build_absolute_uri(reverse("processes:swagger")),
                        href_lang="en",
                        title=_("The API documentation (Swagger)"),
                    ),
                    Link(
                        type="text/html",
                        rel="service-doc",
                        href=request.build_absolute_uri(reverse("processes:redoc")),
                        href_lang="en",
                        title=_("The API documentation (Redoc)"),
                    ),
                    Link(
                        type="application/json",
                        rel="conformance",
                        href=request.build_absolute_uri(reverse("processes:api-conformance")),
                        href_lang="en",
                        title=_("Conformance"),
                    ),
                    Link(
                        type="application/json",
                        rel="http://www.opengis.net/def/rel/ogc/1.0/processes",
                        href=request.build_absolute_uri(reverse("processes:process-list")),
                        href_lang="en",
                        title=_("Process list"),
                    ),
                    Link(
                        type="application/json",
                        rel="http://www.opengis.net/def/rel/ogc/1.0/job-list",
                        href=request.build_absolute_uri(reverse("processes:job-list")),
                        href_lang="en",
                        title=_("Jobs list"),
                    ),
                ],
            ),
        }
        if request.accepted_renderer.format == "html":
            return Response(context, template_name=self.template_name)

        return Response(LandingSerializer(context["object"]).data)


class ConformanceView(APIView):
    """The conformance classes of OGC API - Processes this API implements."""

    permission_classes = [AllowAny]
    renderer_classes = [renderers.JSONRenderer, renderers.TemplateHTMLRenderer]
    template_name = "processes/drf/conformance.html"

    @extend_schema(
        description="The conformance classes of OGC API - Processes this API implements.",
        responses=ConformanceSerializer,
    )
    def get(self, request, *args, **kwargs):
        context = {
            "view": self,
            "breadcrumbs": [
                Breadcrumb("Processes", reverse("processes:api-landing")),
                Breadcrumb("Conformance"),
            ],
            "object": Conformance(
                conforms_to=[
                    "http://www.opengis.net/spec/ogcapi-processes-1/1.0/conf/core",
                    "http://www.opengis.net/spec/ogcapi-processes-1/1.0/conf/ogc-process-description",
                    "http://www.opengis.net/spec/ogcapi-processes-1/1.0/conf/json",
                    "http://www.opengis.net/spec/ogcapi-processes-1/1.0/conf/job-list",
                    "http://www.opengis.net/spec/ogcapi-processes-1/1.0/conf/dismiss",
                    "http://www.opengis.net/spec/ogcapi-processes-1/1.0/conf/oas30",
                ]
            ),
        }
        if request.accepted_renderer.format == "html":
            return Response(context, template_name=self.template_name)

        return Response(ConformanceSerializer(context["object"]).data)


class ProcessDescriptionMixin:
    """Attaches the description Flytower serves to the processes of a page and to a single
    process, which gets the description the client sees too.
    """

    async def aprepare_page(self, page) -> list[Process]:
        return await page.adescribed()

    async def aget_object(self):
        process = await super().aget_object()
        process.process_description = await flytower.process_description(process.algorithm_id)
        if process.served:
            process_description_mapper = ProcessDescriptionMapper(
                self.request.build_absolute_uri, await self.aprocess_inputs()
            )
            process.process_detail = process_description_mapper.map_process_detail(process)
        return process

    async def aprocess_inputs(self) -> list[ProcessInput]:
        # managing doesn't execute, so layer inputs offer no process inputs there
        return []


class ProcessWarningMixin(ProcessDescriptionMixin):
    """Only for managing, the public OGC API doesn't tell about the deployment."""

    async def aprepare_page(self, page) -> list[Process]:
        processes = await super().aprepare_page(page)
        process_warnings = await flytower.process_warnings_by_algorithm_id(
            process.algorithm_id for process in processes
        )
        for process in processes:
            process.process_warning = process_warnings.get(process.algorithm_id)
        return processes

    async def aget_object(self):
        process = await super().aget_object()
        process.process_warning = await flytower.process_warning(process.algorithm_id)
        return process


class ProcessInputDescriptionMixin(ProcessDescriptionMixin):
    """Offers the process inputs the user may use to the layer inputs, for executing."""

    process_input_perms = ["processes.use_as_process_input"]

    async def aprocess_inputs(self) -> list[ProcessInput]:
        queryset = await sync_to_async(ProcessInput.objects.accessible_objects)(
            self.request.georama_organisation,
            self.request.user,
            self.process_input_perms,
            include_public=True,
        )
        return [process_input async for process_input in queryset]


class ManageProcessViewSet(ProcessWarningMixin, GeoramaManagerWithPermissionsViewSet):
    """Publishes the processes the process-workers serve and manages who may execute
    them.
    """

    queryset = Process.objects.all()
    serializer_class = ProcessSerializer
    filter_backends = [
        filters.SearchFilter,
        filters.OrderingFilter,
        DjangoFilterBackend,
    ]
    search_fields = ["algorithm_id"]
    ordering_fields = ["algorithm_id"]
    filterset_fields = []
    algorithm_attribute_by_ordering_field = {"algorithm_id": "id"}

    permissions_serializer_class = ProcessObjectPermissionSerializer
    permissions_action_serializer_class = ProcessPermissionActionSerializer
    non_published_serializer_class = NonPublishedProcessSerializer

    list_body_partial_template_name: str = "processes/drf/process/partials/list_body.html"
    list_body_unpublished_partial_template_name: str = (
        "processes/drf/process/partials/list_body_unpublished.html"
    )
    show_template_name = "processes/drf/process/detail.html"
    process_descriptions: ProcessDescriptions | None = None

    async def get_breadcrumbs(self):
        breadcrumbs = await super().get_breadcrumbs()
        breadcrumbs[0].view_name = reverse("processes:api-landing")
        return breadcrumbs

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["process_descriptions"] = self.process_descriptions
        return context

    async def acreate(self, request: GeoramaDrfRequest, *args, **kwargs):
        self.process_descriptions = await flytower.process_descriptions()
        response = await super().acreate(request, *args, **kwargs)
        if request.accepted_renderer.format == "html":
            return redirect(reverse(self.url_name_list))
        return response

    async def perform_acreate(self, serializer):
        # the answer shows the process with its title and warning like the list does
        await serializer.asave(organisation=self.request.georama_organisation)
        serializer.instance.process_description = await flytower.process_description(
            serializer.instance.algorithm_id
        )
        serializer.instance.process_warning = await flytower.process_warning(
            serializer.instance.algorithm_id
        )

    @property
    async def bread_crumb_action_context(self):
        """Prepares the breadcrumb action to add a project.

        Returns:
            The context with an action to add a new project in case the user has either
            add, delete or change permission or is admin user.
        """
        context = {}
        model_perms = await self._get_model_permissions()
        url_action_target = reverse(self.non_published_url_name)
        if (
            any(model_perms.values()) or self.request.user.is_superuser
        ) and self.request.path != url_action_target:
            context["breadcrumb_action"] = BreadcrumbAction(
                url=url_action_target,
                tooltip=_("Publish processes from QGIS"),
                hint=_("Select a process to publish"),
                title=_("Process"),
                type=ActionType.LINKED,
                icon="fa fa-circle-plus",
            )
        return context

    @property
    def non_published_url_name(self):
        return self.url_name("non-published")

    @action(detail=False, methods=["get"], url_path="non_published")
    async def non_published(self, request: GeoramaDrfRequest, *args, **kwargs):
        published_algorithm_ids = set(
            await sync_to_async(list)(self.get_queryset().values_list("algorithm_id", flat=True))
        )

        search = request.query_params.get("search", "")
        process_descriptions = await flytower.process_descriptions()
        algorithms = flytower.non_published_process_descriptions(
            process_descriptions, published_algorithm_ids, search
        )
        ordering_filter = filters.OrderingFilter()
        ordering = ordering_filter.get_ordering(request, algorithms, self) or []
        for ordering_field in reversed(ordering):
            algorithms.sort(
                key=attrgetter(
                    self.algorithm_attribute_by_ordering_field[ordering_field.removeprefix("-")]
                ),
                reverse=ordering_field.startswith("-"),
            )
        # the page holds process descriptions and no processes, so it is not described
        pqs = await self.paginator.paginate_queryset(algorithms, request, view=self)

        if request.accepted_renderer.format == "html":
            context = await super()._prepare_many_context()
            context["breadcrumbs"][-1].view_name = self.reverse_action("list")
            context["breadcrumbs"].append(Breadcrumb(_("Non published processes")))
            # context["organisation"] = organisation_folder
            context["object_list"] = pqs
            context["process_registry_empty"] = not process_descriptions.processes
            context["process_warnings"] = process_descriptions.warnings
            context["limit"] = self.paginator.limit
            context["list_body_partial"] = self.list_body_unpublished_partial_template_name
            context["ordering_context"] = self.build_ordering_context(
                request=request,
                queryset=algorithms,
                ordering_filter=ordering_filter,
            )
            context.update(await self._get_model_permissions())
            context.update(self.paginator.get_html_context())
            if request.META.get("HTTP_HX_REQUEST") == "true":
                template_name = self.list_partial_template_name
            else:
                template_name = self.list_template_name
            return Response(context, template_name=template_name)

        serializer = self.non_published_serializer_class(
            pqs, many=True, context={"process_warnings": process_descriptions.warnings}
        )
        return await self.get_apaginated_response(await get_data(serializer))


class OgcApiExceptionMixin:
    """Answers the errors of the OGC API with its exception document. The HTML pages keep
    the error pages the rest of Georama shows.
    """

    no_such_object_type: ExceptionType
    no_such_object_title: str

    async def aget_object(self):
        try:
            return await super().aget_object()
        except Http404 as error:
            raise OgcApiException(
                ExceptionDocument(
                    type=self.no_such_object_type,
                    title=self.no_such_object_title,
                    status=status.HTTP_404_NOT_FOUND,
                    detail=str(error) or None,
                )
            ) from error

    def handle_exception(self, exc):
        if isinstance(exc, OgcApiException) and self.request.accepted_renderer.format != "html":
            exception_document = exc.exception_document
            return Response(
                ExceptionDocumentSerializer(exception_document).data,
                status=exception_document.status,
                headers={"Retry-After": str(ceil(exc.wait))} if exc.wait else None,
            )
        return super().handle_exception(exc)

    @staticmethod
    def job_results_failed(job: Job) -> OgcApiException:
        return OgcApiException(
            ExceptionDocument(
                type=ExceptionType.JOB_RESULTS_FAILED,
                title=_("The job did not succeed, it has no results."),
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=job.message,
            )
        )


class OgcApiListMixin:
    """Answers the list of the OGC API with the objects of the current page and the links
    to page through them. The HTML pages keep the list the rest of Georama shows.
    """

    list_title: str

    async def alist(self, request: GeoramaDrfRequest, *args, **kwargs):
        if request.accepted_renderer.format == "html":
            return await super().alist(request, *args, **kwargs)

        queryset = await self.afilter_queryset(self.get_queryset())
        page = await self.apaginate_queryset(queryset)
        objects = await self.aprepare_page(page if page is not None else queryset)
        return Response(self.list_data(objects, self.page_links(request, page)))

    def list_data(self, objects: list, links: list[Link]) -> dict:
        raise NotImplementedError

    def page_links(self, request: GeoramaDrfRequest, page) -> list[Link]:
        links = [
            Link(
                rel="self",
                title=f"{self.list_title} (current page)",
                href=request.build_absolute_uri(),
                type="application/json",
            )
        ]
        paginator = self.paginator
        if page is not None and paginator is not None:
            if next_link := paginator.get_next_link():
                links.append(
                    Link(
                        rel="next",
                        title=f"{self.list_title} (next page)",
                        href=next_link,
                        type="application/json",
                    )
                )
            if previous_link := paginator.get_previous_link():
                links.append(
                    Link(
                        rel="prev",
                        title=f"{self.list_title} (previous page)",
                        href=previous_link,
                        type="application/json",
                    )
                )
        return links


class ProcessViewSet(
    OgcApiExceptionMixin,
    OgcApiListMixin,
    ProcessInputDescriptionMixin,
    GeoramaObjPermViewSetReadOnly,
):
    """The processes the user may execute, their descriptions and their execution."""

    queryset = Process.objects.all()
    serializer_class = ProcessSerializer
    required_obj_perms = [
        "processes.execute_process",
    ]
    filter_backends = [
        filters.SearchFilter,
        filters.OrderingFilter,
        DjangoFilterBackend,
    ]
    search_fields = ["algorithm_id"]
    ordering_fields = ["algorithm_id"]
    filterset_fields = []
    # Part 1 addresses a process by its id, the algorithm id is unique in the organisation
    # the request is filtered for. It holds a colon (`native:buffer`), and may hold dots
    lookup_field = "algorithm_id"
    lookup_url_kwarg = "processID"
    lookup_value_regex = "[^/]+"

    list_body_partial_template_name: str = "processes/drf/process/partials/list_body.html"
    show_template_name = "processes/drf/process/detail.html"
    execute_template_name = "processes/drf/process/execution.html"
    no_such_object_type = ExceptionType.NO_SUCH_PROCESS
    list_title = "Processes"
    no_such_object_title = gettext_lazy("The process does not exist.")

    async def get_breadcrumbs(self):
        breadcrumbs = await super().get_breadcrumbs()
        breadcrumbs[0].view_name = reverse("processes:api-landing")
        return breadcrumbs

    async def afilter_queryset(self, queryset):
        queryset = await super().afilter_queryset(queryset)
        return queryset.filter(algorithm_id__in=await flytower.served_algorithm_ids())

    async def aexecutable_processes(self) -> list[Process]:
        """Collects the processes the user may execute, each with the description a
        client sees. The OpenAPI document needs them to describe the execution of each
        process, so it filters exactly like the list does.

        Returns:
            The processes with their `process_detail`.
        """
        processes = await (await self.afilter_queryset(self.get_queryset())).adescribed()
        process_description_mapper = ProcessDescriptionMapper(
            self.request.build_absolute_uri, await self.aprocess_inputs()
        )
        for process in processes:
            process.process_detail = process_description_mapper.map_process_detail(process)
        return processes

    # only to carry the schema, `extend_schema_view` doesn't know the `alist` of adrf
    @extend_schema(description="The processes the user may execute.", responses=ProcessesSerializer)
    async def alist(self, request: GeoramaDrfRequest, *args, **kwargs):
        return await super().alist(request, *args, **kwargs)

    def list_data(self, objects: list[Process], links: list[Link]) -> dict:
        # the list shows no inputs, so no process inputs are offered
        process_description_mapper = ProcessDescriptionMapper(self.request.build_absolute_uri, [])
        processes = [process_description_mapper.map_process(process) for process in objects]
        return ProcessesSerializer(Processes(processes=processes, links=links)).data

    @extend_schema(
        description="The description of the process with its inputs and outputs.",
        responses={200: ProcessDetailSerializer, 404: ExceptionDocumentSerializer},
    )
    async def aretrieve(self, request: GeoramaDrfRequest, *args, **kwargs):
        if request.accepted_renderer.format == "html":
            return await super().aretrieve(request, *args, **kwargs)

        process = await self.aget_object()
        return Response(ProcessDetailSerializer(process.process_detail).data)

    @extend_schema(
        methods=["GET"],
        description="The page to execute the process, only as HTML.",
        responses={(200, "text/html"): OpenApiTypes.STR},
    )
    @extend_schema(
        methods=["POST"],
        description="The inputs differ per process, each process has its own execution path "
        "with the execute request it accepts.",
        request=OpenApiTypes.OBJECT,
        responses={
            200: OpenApiResponse(
                OpenApiTypes.OBJECT,
                description="The results of the synchronous execution, by output id.",
            ),
            201: OpenApiResponse(
                StatusInfoSerializer,
                description="The status of the job, asked for with `Prefer: respond-async` "
                "or not finished in time.",
            ),
            400: ExceptionDocumentSerializer,
            404: ExceptionDocumentSerializer,
            429: OpenApiResponse(
                ExceptionDocumentSerializer,
                description="Too many executions or too many unfinished jobs, `Retry-After` "
                "tells when to try again.",
            ),
            500: ExceptionDocumentSerializer,
            503: OpenApiResponse(
                ExceptionDocumentSerializer,
                description="Not enough space left for the outputs of a job.",
            ),
        },
    )
    @action(detail=True, methods=["get", "post"], url_name="execution", url_path="execution")
    async def execution(self, request: GeoramaDrfRequest, *args, **kwargs):
        context = await self._prepare_single_context()
        process: Process = context["object"]
        serializer_context = {"process_detail": process.process_detail}
        is_html = request.accepted_renderer.format == "html"
        if request.method == "GET":
            if is_html:
                context["serializer"] = ExecuteSerializer(context=serializer_context)
                return Response(context, template_name=self.execute_template_name)
            else:
                raise NotAcceptable("This endpoint GET method only supports HTML.")

        serializer = ExecuteSerializer(data=request.data, context=serializer_context)
        if not serializer.is_valid():
            if is_html:
                context["serializer"] = serializer
                return Response(context, template_name=self.execute_template_name, status=400)
            raise OgcApiException(
                ExceptionDocument(
                    type=ExceptionType.ABOUT_BLANK,
                    title="Bad Request",
                    status=status.HTTP_400_BAD_REQUEST,
                    detail=_("The execute request is invalid."),
                    errors=serializer.errors,
                )
            )

        # an anonymous execution has no issuer, its job id is the only key to it
        issuer = request.user if request.user.is_authenticated else None
        await self.aensure_unfinished_jobs_below_limit(issuer)
        self.ensure_free_output_space()
        execute_mapper = ExecuteMapper(await self.aprocess_inputs())
        job_parameter = await execute_mapper.amap_execute(
            process.process_description, serializer.save()
        )
        created_at = timezone.now()
        # Georama runs in autocommit, the row is committed when `acreate` returns. So the
        # job is only submitted afterwards and a worker never sees a job without its row.
        job = await Job.objects.acreate(
            created_by=issuer,
            created_at=created_at,
            expires=created_at + Config().job_expire,
            process=process,
            job_parameters=serializer.data,
            flytower_job_parameters=DictEncoder().encode(execute_mapper.redacted(job_parameter)),
        )

        if is_html:
            await flytower.submit_job(str(job.id), job_parameter)
            return redirect(reverse("processes:job-detail", kwargs={"jobId": job.pk}))
        if self.prefers_async(request):
            await flytower.submit_job(str(job.id), job_parameter)
            return self.job_status_response(
                request, job, headers={"Preference-Applied": "respond-async"}
            )
        await flytower.submit_job(str(job.id), job_parameter, ExecutionMode.SYNC)
        job.apply_state(await flytower.wait_for_job(str(job.id)))
        await job.asave()
        job_mapper = JobMapper(request.build_absolute_uri)
        if job.status == StatusCode.SUCCESSFUL:
            return Response(
                ResultsSerializer(job_mapper.map_results(job)).data, status=status.HTTP_200_OK
            )
        if job.status == StatusCode.FAILED:
            raise self.job_results_failed(job)
        # the job did not finish in time, the client continues as if it asked for async
        return self.job_status_response(request, job)

    def get_throttles(self):
        # only executing counts, describing and the form of the HTML page are free
        if self.action == "execution" and self.request.method == "POST":
            return [ExecuteRateThrottle(self.request)]
        return super().get_throttles()

    def throttled(self, request: GeoramaDrfRequest, wait: float | None):
        # the REST framework would answer with its own `{"detail": ...}`, an OGC API
        # client expects an exception document, `wait` ends up as `Retry-After`
        raise OgcApiException(
            ExceptionDocument(
                type=ExceptionType.ABOUT_BLANK,
                title="Too Many Requests",
                status=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=_("Too many executions, please try again later."),
            ),
            wait=wait,
        )

    @staticmethod
    async def aensure_unfinished_jobs_below_limit(issuer: User | None):
        """Refuses an execution while the issuer has as many jobs queued or running as
        `PROCESSES_MAX_UNFINISHED_JOBS` allows, so nobody fills the queue or occupies every
        process-worker alone. All anonymous executions count as one issuer.

        Args:
            issuer: The user executing, `None` for an anonymous execution.

        Raises:
            OgcApiException: With 429 if the limit is reached.
        """
        unfinished_jobs = 0
        async for job in Job.objects.unfinished(issuer):
            # an asynchronous job nobody follows would count until it expires otherwise
            await JobViewSet.arefresh_state(job)
            unfinished_jobs += not job.is_finished
        if unfinished_jobs >= Config().max_unfinished_jobs:
            raise OgcApiException(
                ExceptionDocument(
                    type=ExceptionType.ABOUT_BLANK,
                    title="Too Many Requests",
                    status=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=_(
                        "Too many jobs are queued or running, please wait until one of "
                        "them finished."
                    ),
                ),
                wait=Config().job_poll_interval,
            )

    @staticmethod
    def ensure_free_output_space():
        """Refuses an execution while the output dir is running out of space, the outputs
        of every job land there until they expire.

        Raises:
            OgcApiException: With 503 if less than `PROCESSES_OUTPUT_MIN_FREE_SPACE` is free.
        """
        output_dir = Config().output_dir
        # the process-workers create the dir with the first output, until then nothing is
        # written there which could fill it
        if not output_dir.is_dir():
            return
        if shutil.disk_usage(output_dir).free < Config().output_min_free_space:
            # the operator has to act, the client can only wait for expired jobs to go
            log.warning("The output dir %s is running out of space.", output_dir)
            raise OgcApiException(
                ExceptionDocument(
                    type=ExceptionType.ABOUT_BLANK,
                    title="Service Unavailable",
                    status=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=_("There is not enough space left for the outputs of a job."),
                )
            )

    @staticmethod
    def prefers_async(request: GeoramaDrfRequest) -> bool:
        """Tells if the client asks for an asynchronous execution with
        `Prefer: respond-async`, the default is synchronous.
        """
        return "respond-async" in request.headers.get("Prefer", "")

    @staticmethod
    def job_status_response(
        request: GeoramaDrfRequest, job: Job, headers: dict | None = None
    ) -> Response:
        """Answers an execution with the status of its job, for an asynchronous one and
        for a synchronous one which didn't finish in time.

        Args:
            request: The request of the execution.
            job: The job of the execution.
            headers: Further headers, e.g. `Preference-Applied`.

        Returns:
            The status info with 201 and the job in `Location`.
        """
        return Response(
            StatusInfoSerializer(JobMapper(request.build_absolute_uri).map_status_info(job)).data,
            status=status.HTTP_201_CREATED,
            headers={
                "Location": request.build_absolute_uri(
                    reverse("processes:job-detail", kwargs={"jobId": job.pk})
                ),
                **(headers or {}),
            },
        )


class ManageProcessInputViewSet(GeoramaManagerWithPermissionsViewSet):
    """Publishes datasources as process inputs and manages who may use them."""

    queryset = ProcessInput.objects.all()
    serializer_class = ProcessInputSerializer
    filter_backends = [
        filters.SearchFilter,
        filters.OrderingFilter,
        DjangoFilterBackend,
    ]
    search_fields = ["datasource__name"]
    ordering_fields = ["datasource__name", "public"]
    filterset_fields = []
    list_body_partial_template_name = "processes/drf/process_input/partials/list_body.html"

    permissions_serializer_class = ProcessInputObjectPermissionSerializer
    permissions_action_serializer_class = ProcessInputPermissionActionSerializer

    async def get_breadcrumbs(self):
        breadcrumbs = await super().get_breadcrumbs()
        breadcrumbs[0].view_name = reverse("processes:api-landing")
        return breadcrumbs

    @property
    async def bread_crumb_action_context(self):
        """Prepares the breadcrumb action to publish a datasource as process input.

        Returns:
            The context with an action to publish a datasource in case the user has
            add-permission on the process input model and is permitted to view datasources.
        """
        context = {}

        perm_checker = GeoramaModelPermissions()
        # post is the DRF method which is used for add/create a new object
        local_perms = perm_checker.get_required_permissions("POST", self.queryset.model)
        # we also check if the remote data can be used (view)
        remote_perms = perm_checker.get_required_permissions("GET", Datasource)
        if all(
            [
                await self.request.user.ahas_perms(local_perms),
                await self.request.user.ahas_perms(remote_perms),
            ]
        ):
            context["breadcrumb_action"] = BreadcrumbAction(
                url=reverse("integration:manager-datasource-list"),
                tooltip=_("Publish a Datasource as process input"),
                hint=_("Select a Datasource to publish it as a new process input"),
                title=_("Process input"),
                type=ActionType.EMBEDDED,
                icon="fa fa-circle-plus",
            )
        return context

    @extend_schema(
        description="Publishes a datasource as process input, meaning, processes can be "
        "executed with it as layer input. Publishing a datasource twice keeps the existing "
        "process input.",
        request=PublishFromDatasourceInput,
    )
    @action(detail=False, methods=["post"], url_path="publish_from_datasource")
    async def publish_from_datasource(self, request: GeoramaDrfRequest, *args, **kwargs):
        perms = await self._get_model_permissions()
        if perms["can_add"]:
            pfdi = PublishFromDatasourceInput(data=request.data)
            pfdi.is_valid(raise_exception=True)
            qs = Datasource.objects.organisation_objects(request.georama_organisation)
            datasource: Datasource = await qs.aget(id=pfdi.validated_data["pk"])
            await ProcessInput.objects.aget_or_create(datasource=datasource)
            return redirect(reverse(self.url_name_list))
        else:
            raise PermissionDenied()


class ProcessInputViewSet(GeoramaObjPermViewSetReadOnly):
    """The process inputs the user may use as layer input of processes."""

    queryset = ProcessInput.objects.all()
    serializer_class = ProcessInputSerializer
    required_obj_perms = [
        "processes.use_as_process_input",
    ]
    filter_backends = [
        filters.SearchFilter,
        filters.OrderingFilter,
        DjangoFilterBackend,
    ]
    search_fields = ["datasource__name"]
    ordering_fields = ["datasource__name", "public"]
    filterset_fields = []
    list_body_partial_template_name = "processes/drf/process_input/partials/list_body.html"

    async def get_breadcrumbs(self):
        breadcrumbs = await super().get_breadcrumbs()
        breadcrumbs[0].view_name = reverse("processes:api-landing")
        return breadcrumbs


class ManageJobViewSet(GeoramaManagerViewSet):
    """The jobs of the organisation."""

    queryset = Job.objects.all()
    serializer_class = JobSerializer
    required_obj_perms = []
    filter_backends = [
        filters.SearchFilter,
        filters.OrderingFilter,
        DjangoFilterBackend,
    ]
    search_fields = []
    ordering_fields = []
    filterset_fields = []
    # an executed job is a record of what happened, like in Django admin it is looked at
    # and deleted here, but never created or changed: no PUT / PATCH and no form routes
    http_method_names = ["get", "post", "delete", "head", "options"]
    aadd = None
    aform_update = None

    list_body_partial_template_name: str = "processes/drf/job/partials/list_body.html"

    async def acreate(self, request: GeoramaDrfRequest, *args, **kwargs):
        # POST stays allowed for the bulk actions, so the create on the list is refused
        # here, a job only comes from an execution
        raise MethodNotAllowed(request.method)

    async def _get_model_permissions(self) -> dict[str, bool]:
        # the pages offer no add or edit, their routes are gone
        return {**await super()._get_model_permissions(), "can_add": False, "can_change": False}

    async def get_breadcrumbs(self):
        breadcrumbs = await super().get_breadcrumbs()
        breadcrumbs[0].view_name = reverse("processes:api-landing")
        return breadcrumbs


class JobViewSet(
    OgcApiExceptionMixin,
    OgcApiListMixin,
    mixins.DestroyModelMixin,
    GeoramaObjPermViewSetReadOnly,
):
    """The jobs the user executed, with their status and results. Whoever may look at a
    job may dismiss it too: its issuer, a superuser and, for a job without issuer, anyone
    who knows its id.
    """

    queryset = Job.objects.all()
    serializer_class = JobSerializer
    required_obj_perms = []
    filter_backends = [
        filters.SearchFilter,
        filters.OrderingFilter,
        DjangoFilterBackend,
    ]
    search_fields = []
    ordering_fields = []
    filterset_fields = []
    # named as in the paths of Part 1
    lookup_url_kwarg = "jobId"

    list_body_partial_template_name: str = "processes/drf/job/partials/list_body.html"
    show_template_name: str = "processes/drf/job/detail.html"
    no_such_object_type = ExceptionType.NO_SUCH_JOB
    list_title = "Jobs"
    no_such_object_title = gettext_lazy("The job does not exist.")

    async def get_breadcrumbs(self):
        breadcrumbs = await super().get_breadcrumbs()
        breadcrumbs[0].view_name = reverse("processes:api-landing")
        return breadcrumbs

    async def _prepare_many_context(self) -> dict:
        context = await super()._prepare_many_context()
        context["poll_interval"] = Config().job_poll_interval
        return context

    async def _prepare_single_context(self):
        context = await super()._prepare_single_context()
        context["poll_interval"] = Config().job_poll_interval
        return context

    async def public_or_object_permission(self, queryset):
        # jobs are neither public nor have object permissions, they belong to their issuer
        if self.request.user.is_superuser:
            return queryset
        if self.request.user.is_authenticated:
            issued = queryset.filter(created_by=self.request.user)
        else:
            issued = queryset.none()
        if self.detail:
            # a job of an anonymous execution has no issuer, its id is the key: whoever
            # knows it may follow the job, but it never shows up in a list
            return issued | queryset.filter(created_by__isnull=True)
        return issued

    async def aprepare_page(self, page) -> list[Job]:
        jobs = [job async for job in page]
        for job in jobs:
            await self.arefresh_state(job)
        return jobs

    async def aget_object(self):
        job = await super().aget_object()
        await self.arefresh_state(job)
        return job

    @staticmethod
    async def arefresh_state(job: Job):
        """Asks Flytower for the state of an unfinished job and saves it on the record.

        Args:
            job: The job to refresh.
        """
        # lazy sync, finished jobs don't change anymore
        if job.is_finished:
            return
        job.apply_state(await flytower.job_state(str(job.id)))
        await job.asave()

    # only to carry the schema, `extend_schema_view` doesn't know the `alist` of adrf
    @extend_schema(description="The jobs the user executed.", responses=JobsSerializer)
    async def alist(self, request: GeoramaDrfRequest, *args, **kwargs):
        return await super().alist(request, *args, **kwargs)

    def list_data(self, objects: list[Job], links: list[Link]) -> dict:
        job_mapper = JobMapper(self.request.build_absolute_uri)
        jobs = [job_mapper.map_status_info(job) for job in objects]
        return JobsSerializer(Jobs(jobs=jobs, links=links)).data

    @extend_schema(
        description="The status of the job.",
        responses={200: StatusInfoSerializer, 404: ExceptionDocumentSerializer},
    )
    async def aretrieve(self, request: GeoramaDrfRequest, *args, **kwargs):
        if request.accepted_renderer.format == "html":
            return await super().aretrieve(request, *args, **kwargs)

        job = await self.aget_object()
        return Response(
            StatusInfoSerializer(JobMapper(request.build_absolute_uri).map_status_info(job)).data
        )

    @extend_schema(
        description="Dismisses the job: a queued job never starts, a running one is "
        "stopped, the results and files of the job are removed.",
        responses={200: StatusInfoSerializer, 404: ExceptionDocumentSerializer},
    )
    async def adestroy(self, request: GeoramaDrfRequest, *args, **kwargs):
        """Dismisses the job instead of deleting it, the record stays until it expires so
        the client still finds out what became of its job. Dismissing twice does no harm,
        a finished job is never sent to Flytower.
        """
        job = await self.aget_object()
        if job.is_finished:
            # `on_commit` inside is only allowed in a sync context
            await sync_to_async(job.remove_outputs)()
        else:
            # the worker still writes into the job dir, it removes the dir itself once it
            # canceled the job. The record doesn't wait for it, a job which succeeded just
            # before the cancel keeps its files until the expiry.
            await flytower.dismiss_job(str(job.id))
        job.dismiss()
        await job.asave()
        if request.accepted_renderer.format == "html":
            # the job page swaps its state with the one of the dismissed job
            return await self.aretrieve(request, *args, **kwargs)
        return Response(
            StatusInfoSerializer(JobMapper(request.build_absolute_uri).map_status_info(job)).data
        )

    @extend_schema(
        description="The results, once the job finished successfully.",
        responses={
            200: OpenApiResponse(
                OpenApiTypes.OBJECT,
                description="The results by output id, a literal value or the link to a file.",
            ),
            404: ExceptionDocumentSerializer,
            500: ExceptionDocumentSerializer,
        },
    )
    @action(detail=True, methods=["get"], url_name="results")
    async def results(self, request: GeoramaDrfRequest, *args, **kwargs):
        if request.accepted_renderer.format == "html":
            # the job page shows the results next to the status
            return await self.aretrieve(request, *args, **kwargs)

        job = await self.aget_object()
        if job.status == StatusCode.SUCCESSFUL:
            return Response(
                ResultsSerializer(JobMapper(request.build_absolute_uri).map_results(job)).data
            )
        if job.status == StatusCode.FAILED:
            raise self.job_results_failed(job)
        if job.status == StatusCode.DISMISSED:
            # nothing failed, the results are gone on purpose, OGC API - Processes treats
            # them as if the job never existed
            raise OgcApiException(
                ExceptionDocument(
                    type=ExceptionType.NO_SUCH_JOB,
                    title=self.no_such_object_title,
                    status=status.HTTP_404_NOT_FOUND,
                    detail=job.message,
                )
            )
        raise OgcApiException(
            ExceptionDocument(
                type=ExceptionType.RESULT_NOT_READY,
                title=_("The job is not finished yet."),
                status=status.HTTP_404_NOT_FOUND,
                detail=job.message,
            )
        )

    # drf-spectacular names by the path without its parameters, that is the one of `results`
    @extend_schema(
        operation_id="jobs_results_output_retrieve",
        description="The file of one output of the job.",
        responses={
            (200, "application/octet-stream"): OpenApiResponse(
                OpenApiTypes.BINARY, description="The file of the output."
            ),
            404: ExceptionDocumentSerializer,
        },
    )
    @action(
        detail=True,
        methods=["get"],
        url_name="output",
        url_path=r"results/(?P<output_id>[^/]+)",
    )
    async def output(self, request: GeoramaDrfRequest, output_id: str, *args, **kwargs):
        job = await self.aget_object()
        reference = job.reference(output_id)
        if reference is None:
            raise NotFound(_("The job has no file output %s.") % output_id)
        path = job.reference_path(reference)
        if path is None or not path.is_file():
            raise NotFound(_("The file of output %s is not available.") % output_id)
        return FileResponse(
            path.open("rb"),
            as_attachment=True,
            filename=path.name,
            content_type=reference.type,
        )
