from collections.abc import Coroutine
from typing import TYPE_CHECKING, Any

from adrf import mixins, viewsets
from adrf.mixins import get_data
from asgiref.sync import sync_to_async
from django.apps import apps
from django.conf import settings
from django.contrib import messages
from django.contrib.admin.utils import NestedObjects
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import FieldDoesNotExist
from django.db import router as djdb_router
from django.db.models import Exists, F, JSONField, Min, Model, OuterRef, Q, QuerySet, Value
from django.db.models.constants import LOOKUP_SEP
from django.db.models.functions import JSONObject
from django.forms import ModelForm
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext as _
from drf_spectacular.plumbing import build_mock_request as original_build_mock_request
from guardian.shortcuts import assign_perm, remove_perm
from httpx import RequestError
from rest_framework import filters, renderers, status
from rest_framework.decorators import action
from rest_framework.exceptions import NotAcceptable
from rest_framework.permissions import (
    AllowAny,
    BasePermission,
    DjangoModelPermissions,
    IsAuthenticated,
)
from rest_framework.response import Response

from georama.core.common.bulk_actions import BulkAction, DeleteBulkAction
from georama.core.common.menu import ActionType, Breadcrumb, BreadcrumbAction
from georama.core.common.permissions import get_objects_for_user
from georama.core.common.remote_actions import RemoteAction, get_remote_action
from georama.core.common.request import GeoramaDrfRequest
from georama.core.common.serializers import (
    BulkActionSerializer,
    ObjectPermissionSerializer,
    PermissionActionSerializer,
)
from georama.core.patches.adrf import pagination

if TYPE_CHECKING:
    from django.http.request import QueryDict

User = get_user_model()


class IsSuperuser(BasePermission):
    """Allows access only to super users."""

    def has_permission(self, request, view):
        return bool(request.user and request.user.is_superuser)


class GeoramaModelPermissions(DjangoModelPermissions):
    """A permission which also checks view permission on read endpoints."""

    perms_map = {
        "GET": ["%(app_label)s.view_%(model_name)s"],
        "OPTIONS": ["%(app_label)s.view_%(model_name)s"],
        "HEAD": ["%(app_label)s.view_%(model_name)s"],
        "POST": ["%(app_label)s.add_%(model_name)s"],
        "PUT": ["%(app_label)s.change_%(model_name)s"],
        "PATCH": ["%(app_label)s.change_%(model_name)s"],
        "DELETE": ["%(app_label)s.delete_%(model_name)s"],
    }


def build_mock_request(method, path, view, original_request, **kwargs):
    """We need to hook in here since the generator for schemas seem to not
    transport all attributes (DRF SPectacular), this method is configured in the
    settings py then!
    """
    request = original_build_mock_request(method, path, view, original_request, **kwargs)
    if original_request:
        request.georama_organisation = original_request.georama_organisation
    return request


class GeoramaOrganisationalMixin:
    """Mixin class to add organisational filtering to viewsets."""

    request: GeoramaDrfRequest

    def get_queryset(self):
        """The queryset is automatically filtered by the organisation.

        Returns:
            The filtered queryset.
        """
        qs = super().get_queryset()
        return qs.organisation_objects(self.request.georama_organisation)


class GeoramaTemplateViewSetReadOnly(
    viewsets.ReadOnlyModelViewSet,
):
    pagination_class = pagination.LimitOffsetPagination
    renderer_classes = [
        renderers.TemplateHTMLRenderer,
        renderers.JSONRenderer,
        renderers.BrowsableAPIRenderer,
    ]
    list_template_name: str = "core/drf/default/list.html"
    list_partial_template_name: str = "core/drf/default/partials/list.html"
    list_body_partial_template_name: str = "core/drf/default/partials/list_body.html"
    show_template_name: str = "core/drf/default/detail.html"

    def url_name(self, action_name: str, manager: bool = False) -> str:
        """Creates a qualified view name of an action. Qualified means,
        it contains the app name too.

        We are aware that DRF offers a mechanism to
        [reverse actions](https://www.django-rest-framework.org/api-guide/viewsets/#reversing-action-urls).
        However, this does not include our manager pattern, and it does not work reliably.

        Args:
            action_name: The name of the action the string should be constructed for. For
                information about actions see the
                [restframework docs](https://www.django-rest-framework.org/api-guide/routers/#simplerouter)
            manager: Switch to create the manager version of the action instead.

        Returns:
            The constructed view name.
        """
        name_parts = [self.basename]
        if manager:
            name_parts.append("manager")
        name_parts.append(action_name)
        view_name = "-".join(name_parts)
        view_name_qualified = f"{self.queryset.model._meta.app_label}:{view_name}"
        return view_name_qualified

    async def _prepare_many_context(self) -> dict:
        search_fields = getattr(self, "search_fields", [])
        search_fields_hint = f"{_('searchable fields')}: {
            ', '.join(self._translated_field_label(field_name) for field_name in search_fields)
        }"

        context = {
            "per_page_options": settings.LIST_PAGE_SIZES,
            # this is how the filters.SearchFilter does it too
            "search_fields": search_fields,
            "search_param": filters.SearchFilter.search_param,
            "search_term": self.request.query_params.get(filters.SearchFilter.search_param, ""),
            "search_fields_hint": search_fields_hint,
            "ordering_param": filters.OrderingFilter.ordering_param,
            "breadcrumbs": await self.get_breadcrumbs(),
            "view": self,
            "model_name_verbose": self.queryset.model._meta.verbose_name,
            "list_partial": self.list_partial_template_name,
            "list_body_partial": self.list_body_partial_template_name,
            "is_modal": self.request.query_params.get("is_modal"),
        }
        context.update(await self.bread_crumb_action_context)
        return context

    @property
    async def bread_crumb_action_context(self):
        """We leve it to the baseclass here to point to a specific action if needed.

        Returns:
            Empty action context. So no button will be shown by default.
        """
        return {}

    async def _prepare_single_context(self):
        instance = await self.aget_object()
        breadcrumbs = await self.get_breadcrumbs()
        breadcrumbs[-1].view_name = self.reverse_action("list")
        breadcrumbs += [Breadcrumb(str(instance))]
        context = {
            "object": instance,
            "view": self,
            "breadcrumbs": breadcrumbs,
        }
        context.update(await self._get_model_permissions())
        return context

    async def _get_model_permissions(self) -> dict[str, bool]:
        """Since this is readonly, no permissions for editing
        is granted at all.

        Returns:
            The permission dict, granting no editing at all.
        """
        return {
            "can_add": False,
            "can_change": False,
            "can_delete": False,
            "can_manage_permissions": False,
        }

    @property
    def url_name_list(self):
        return self.url_name("list")

    def _translated_field_label(self, field_path: str) -> str:
        model = self.queryset.model
        try:
            for part in field_path.split(LOOKUP_SEP):
                field = model._meta.get_field(part)
                model = field.related_model
            return str(field.verbose_name)
        except (FieldDoesNotExist, AttributeError):
            return field_path.split("_")[-1]

    @staticmethod
    def _toggle_ordering(current_ordering: list[str], field: str) -> list[str]:
        ordering = current_ordering.copy()
        if field in ordering:
            ordering.remove(field)
            ordering.insert(0, f"-{field}")
        elif f"-{field}" in ordering:
            ordering.remove(f"-{field}")
        else:
            ordering.insert(0, field)
        return ordering

    def build_ordering_context(self, request, queryset, ordering_filter: filters.OrderingFilter):
        """Builds the template context for rendering ordering buttons."""
        current_ordering = ordering_filter.get_ordering(request, queryset, self) or []
        query_params = request.GET.copy()
        ordering_fields = getattr(self, "ordering_fields", [])
        ordering_fields.sort()
        ordering_context = []

        for ordering_field in ordering_fields:
            if ordering_field in current_ordering:
                direction = "ascending"
            elif f"-{ordering_field}" in current_ordering:
                direction = "descending"
            else:
                direction = None

            params: QueryDict = query_params.copy()
            next_ordering = self._toggle_ordering(current_ordering, ordering_field)

            if next_ordering:
                params[ordering_filter.ordering_param] = ",".join(next_ordering)
            else:
                params.pop(ordering_filter.ordering_param, None)

            ordering_context.append(
                {
                    "name": ordering_field,
                    "label": self._translated_field_label(ordering_field),
                    "direction": direction,
                    "url": f"{request.path}?{params.urlencode()}",
                }
            )
        return ordering_context

    async def aprepare_page(self, page):
        """A hook to enrich the objects of a page before they are rendered, e.g. with what
        a remote service knows about them. It is called for the HTML list and the JSON list.

        Args:
            page: The objects of the current page, or all if the list is not paginated.

        Returns:
            The objects to render.
        """
        return page

    async def alist(self, request, *args, **kwargs):
        if request.accepted_renderer.format in ["html"]:
            qs = await self.afilter_queryset(self.get_queryset())
            context = await self._prepare_many_context()
            pqs = await self.apaginate_queryset(qs)
            context["object_list"] = await self.aprepare_page(pqs)
            context["limit"] = self.paginator.limit
            context["ordering_context"] = self.build_ordering_context(
                request=request,
                queryset=qs,
                ordering_filter=filters.OrderingFilter(),
            )
            context.update(await self._get_model_permissions())
            context.update(self.paginator.get_html_context())

            if request.META.get("HTTP_HX_REQUEST") == "true":
                template = self.list_partial_template_name
            else:
                template = self.list_template_name
            return Response(context, template_name=template)
        else:
            queryset = await self.afilter_queryset(self.get_queryset())
            page = await self.apaginate_queryset(queryset)
            if page is not None:
                serializer = self.get_serializer(await self.aprepare_page(page), many=True)
                data = await get_data(serializer)
                return await self.get_apaginated_response(data)
            serializer = self.get_serializer(await self.aprepare_page(queryset), many=True)
            data = await get_data(serializer)
            return Response(data, status=status.HTTP_200_OK)

    @property
    def url_name_show(self):
        return self.url_name("detail")

    async def aretrieve(self, request: GeoramaDrfRequest, *args, **kwargs):
        # no docstring, drf-spectacular would show it on every retrieve of every API
        if request.accepted_renderer.format == "html":
            # HTML gets the read-only show page, editing has its own `aform_update`
            context = await self._prepare_single_context()
            return Response(context, template_name=self.show_template_name)
        return await super().aretrieve(request, *args, **kwargs)

    async def get_breadcrumbs(self):
        app_menu = apps.get_app_config(self.queryset.model._meta.app_label).app_menu()
        return [
            Breadcrumb(app_menu.title),
            Breadcrumb(self.queryset.model._meta.verbose_name_plural),
        ]


class GeoramaTemplateViewSet(
    GeoramaTemplateViewSetReadOnly,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
):
    """A viewset which offers writable actions in addition to the read-only variant it
    inherits from.

    Attributes:
        form_template_name: The path of the template which is used to render the form for
            update, create actions.
        form: The form which is used to be rendered in the `form_template_name`. This
            has no default and must be set.
        delete_template_name: The path of the template which use used to render the delete
            preview. This is an intermediate step to let the user confirm the delete action.
        bulk_confirm_template_name: The template used to confirm a bulk action.
        bulk_actions: The bulk actions this viewset offers on its list.

    """

    form_template_name: str = "core/drf/default/form.html"
    form: ModelForm
    delete_template_name: str = "core/drf/default/delete_preview.html"
    bulk_confirm_template_name: str = "core/drf/default/bulk_action_preview.html"
    bulk_actions: list[BulkAction] = [DeleteBulkAction()]

    async def _available_bulk_actions(self) -> list[BulkAction]:
        """Filters the bulk actions of this viewset to those the requesting user may run
        on at least one object of the list. An action which would only end in a refusal
        has no business in the dropdown.

        Returns:
            The bulk actions which are offered in the list.
        """
        queryset = await self.afilter_queryset(self.get_queryset())
        return [
            bulk_action
            for bulk_action in self.bulk_actions
            if await bulk_action.is_available(
                self.request.user, self.request.georama_organisation, queryset
            )
        ]

    def bound_remote_actions(self) -> list[RemoteAction]:
        """Gets the registered remote actions for the model of this viewset.

        In addition,
        it checks if it was a remote request (a request which came from another app via
        HTMX) and filters to have the remote actions for this app only.

        In addition, it filters the actions to the ones the requesting user has access
        to.

        Returns:
             The remote actions filtered by the before mentioned criteria.
        """
        remote_actions = get_remote_action(self.queryset.model)
        source_app_label = self.request.headers.get("GR-Src")
        if source_app_label:
            # call came from another app, we filter for only the ones it registered:
            remote_actions = [
                ra
                for ra in remote_actions
                if apps.get_containing_app_config(ra.origin).label == source_app_label
            ]
        remote_actions = [
            ra
            for ra in remote_actions
            if any(self.request.user.has_perm(perm) for perm in ra.permissions)
        ]
        return remote_actions

    async def _prepare_many_context(self) -> dict:
        context = await super()._prepare_many_context()
        context.update(
            {
                "remote_actions": self.bound_remote_actions(),
                "bulk_actions": await self._available_bulk_actions(),
            }
        )
        return context

    async def _prepare_single_context(self):
        context = await super()._prepare_single_context()
        context.update(
            {
                "remote_actions": self.bound_remote_actions(),
            }
        )
        return context

    async def _get_model_permissions(self) -> dict[str, bool]:
        """We are calculating the permissions based on the DRF permission class.

        Returns:
            The permission dict, containing the information about the users edit
            permissions on the model of this viewset.
        """
        perm_checker = GeoramaModelPermissions()
        return {
            "can_add": await self.request.user.ahas_perms(
                perm_checker.get_required_permissions("POST", self.queryset.model)
            ),
            "can_change": await self.request.user.ahas_perms(
                perm_checker.get_required_permissions("PATCH", self.queryset.model)
            ),
            "can_delete": await self.request.user.ahas_perms(
                perm_checker.get_required_permissions("DELETE", self.queryset.model)
            ),
            "can_manage_permissions": False,
        }

    @property
    def url_name_retrieve(self):
        return self.url_name("detail")

    @property
    def url_name_update(self):
        return self.url_name("aform-update")

    @action(
        detail=True,
        methods=["get", "post"],
        url_path="update",
        name="Update instance",
        renderer_classes=[renderers.TemplateHTMLRenderer],
    )
    async def aform_update(self, request, *args, **kwargs):
        # GET shows the form, POST saves it and goes back to the read-only show page
        if request.method == "GET":
            if request.accepted_renderer.format == "html":
                context = await self._prepare_single_context()
                context["serializer"] = self.get_serializer(context["object"])
                return Response(context, template_name=self.form_template_name)
            else:
                raise NotAcceptable("This endpoint GET method only supports HTML.")
        await self.aupdate(request, *args, **kwargs)
        instance = await self.aget_object()
        return redirect(reverse(self.url_name_retrieve, kwargs={"pk": instance.pk}))

    @action(
        detail=False,
        methods=["get"],
        name="Add new instance",
        renderer_classes=[renderers.TemplateHTMLRenderer],
    )
    async def aadd(self, request, *args, **kwargs):
        """Shows an empty form to create a new item or the default list."""
        context = {
            "view": self,
            "breadcrumbs": await self.get_breadcrumbs(),
        }
        context.update(await self._get_model_permissions())
        context["form"] = self.form()
        return Response(context, template_name=self.form_template_name)

    @property
    def url_name_add(self):
        return self.url_name("aadd")

    @action(
        detail=True,
        methods=["get", "post"],
        name="Delete an instance",
        renderer_classes=[renderers.TemplateHTMLRenderer],
    )
    async def adelete_confirm(self, request, *args, **kwargs):
        """Shows a confirmation dialog before data is actually deleted."""
        context = await self._prepare_single_context()
        using = djdb_router.db_for_write(self.queryset.model)
        collector = NestedObjects(using=using)
        await sync_to_async(collector.collect)([context["object"]])
        context["expected_status"] = status.HTTP_204_NO_CONTENT
        context["related_objects"] = collector.nested()
        context["protected"] = collector.protected
        return Response(context, template_name=self.delete_template_name)

    @property
    def url_name_delete_confirm(self):
        return self.url_name("adelete-confirm")

    @property
    def url_name_bulk(self):
        return self.url_name("bulk-action")

    @property
    def url_name_bulk_confirm(self):
        return self.url_name("bulk-confirm")

    @property
    def url_name_destroy(self):
        return self.url_name("detail")

    async def adestroy(self, request, *args, **kwargs):
        response = await super().adestroy(request, *args, **kwargs)
        if request.accepted_renderer.format == "html":
            if response.status_code == status.HTTP_204_NO_CONTENT:
                response = redirect(self.url_name_list)
            else:
                response = redirect(self.url_name_delete_confirm, self.get_object().pk)
            # we set this, so the browser can change http method to get
            # (https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Redirections#temporary_redirections)
            response.status_code = status.HTTP_303_SEE_OTHER
            return response
        else:
            return response

    def _bulk_action_serializer(self, request) -> BulkActionSerializer:
        """Creates the serializer which knows the bulk actions of this viewset. So a
        model only accepts the actions it was configured with and no serializer has
        to be overwritten for that.

        Args:
            request: The request carrying the action name and the selected ids.

        Returns:
            The serializer bound to the request data.
        """
        return BulkActionSerializer(data=request.data, context={"bulk_actions": self.bulk_actions})

    async def _resolve_bulk_action(self, validated_data) -> tuple[BulkAction, QuerySet]:
        """Resolves the selected objects and checks the permissions of the action on them.

        Both steps are left to the action itself, since not every action works on the
        rows of this viewset in the same way.

        Args:
            validated_data: The validated data of the bulk action serializer.

        Returns:
            The bulk action and the queryset of the selected objects it may run on.
        """
        bulk_action: BulkAction = validated_data["action"]
        queryset = await bulk_action.resolve(self, validated_data["ids"])
        await bulk_action.check_permissions(
            user=self.request.user,
            organisation=self.request.georama_organisation,
            queryset=queryset,
        )
        return bulk_action, queryset

    @action(
        detail=False,
        methods=["post"],
        name="Confirm bulk actions",
        permission_classes=[IsAuthenticated],
        renderer_classes=[renderers.TemplateHTMLRenderer],
    )
    async def bulk_confirm(self, request, *args, **kwargs):
        """Previews a bulk action without modifying the selected objects.

        This is the intermediate step which lets the user see what the action will
        touch before it happens, it carries the selection on to `bulk_action`.
        """
        serializer = self._bulk_action_serializer(request)
        if not serializer.is_valid():
            messages.error(request, serializer.errors)
            return redirect(self.url_name_list)

        bulk_action, queryset = await self._resolve_bulk_action(serializer.validated_data)
        context = await self._prepare_many_context()
        context["bulk_action"] = bulk_action
        context["ids"] = serializer.validated_data["ids"]
        context["related_objects"], context["protected"] = await bulk_action.preview(queryset)
        context["breadcrumbs"][-1].view_name = reverse(self.url_name_list)
        context["breadcrumbs"].append(Breadcrumb(bulk_action.confirmation_title))
        return Response(context, template_name=self.bulk_confirm_template_name)

    @action(
        detail=False,
        methods=["post"],
        name="Bulk actions",
        url_path="bulk",
        permission_classes=[IsAuthenticated],
        renderer_classes=[renderers.TemplateHTMLRenderer],
    )
    async def bulk_action(self, request, *args, **kwargs):
        """Executes the selected bulk action on the selected objects.

        The viewset doesn't know what the action does, it only makes sure the action is
        offered here and allowed on every selected object before it hands over.
        """
        serializer = self._bulk_action_serializer(request)
        if not serializer.is_valid():
            if request.accepted_renderer.format == "html":
                messages.error(request, serializer.errors)
            else:
                return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        else:
            bulk_action, queryset = await self._resolve_bulk_action(serializer.validated_data)
            await bulk_action.execute(request, queryset)

        if request.accepted_renderer.format == "html":
            return redirect(self.url_name_list)

        return Response({"status": "success"}, status=status.HTTP_200_OK)


class GeoramaManageableMixin:
    """This mixin adds a dedicated breadcrumb action to viewsets which should offer
    a manager sidecar api.

    Convention of the basename of the manager is:
        `manager-<model_name>`
    So for the model Theme it would be:
    `manager-theme`
    """

    @property
    async def bread_crumb_action_context(self):
        """This adds an action button to the breadcrumbs to link to the management view,
        if the user has the permissions to look at it.

        We check if the user has the permission to see actually the button.

        Returns:
            The context with the button settings.
        """
        context = {}
        perm_checker = GeoramaModelPermissions()
        if await sync_to_async(perm_checker.has_permission)(self.request, self):
            context["breadcrumb_action"] = BreadcrumbAction(
                url=reverse(self.url_name("list", manager=True)),
                tooltip=_("Switch to the management GUI of {model}.").format(
                    model=self.queryset.model._meta.verbose_name
                ),
                hint=_("Manage items on this list."),
                title=_("Manage"),
                type=ActionType.LINKED,
                icon="fa fa-wrench",
            )
        return context


class GeoramaObjPermMixin:
    """This mixin ensures filtering for object permissions. The permissions
    have to be configured.

    Attributes:
        required_obj_perms: The list of permission codenames which should be checked. This
            permissions must be different from the standard model permissions
            (view, add, change, delete) of Django. Because there is a fundamental
            difference if a user can add/delete/change/view e.g a FeatureLayer-Object and
            if a user can add/delete/change/view elements on a FeatureLayer-Object.
            The first are the permissions necessary for handling things on the Georama
            internal DB and the others are the permissions to handle things in the configured
            underlying datasource.
    """

    required_obj_perms: list[str]

    async def public_or_object_permission(self, queryset):
        if self.request.user.is_superuser:
            return queryset
        if self.request.user.is_authenticated:
            permitted = await sync_to_async(get_objects_for_user, thread_sensitive=True)(
                self.request.user,
                self.required_obj_perms,
                queryset,
                organisation=self.request.georama_organisation,
                any_perm=True,
            )
            return permitted | queryset.filter(public=True)
        return queryset.filter(public=True)

    async def afilter_queryset(self, queryset):
        """Additionally to the filters applied we always filter for the
        object permissions configured on the class level.

        Returns:
            The queryset filtered for all objects by object permission the requesting user
            has combined by those which are public.
        """
        queryset = await super().afilter_queryset(queryset)
        return await self.public_or_object_permission(queryset)


class GeoramaPreviewMixin:
    """This mixin is for viewsets of entities which get a preview rendered through Flytower.

    A preview is a nice to have, so a failing rendering must never break the action
    which asked for it. The user is told about it instead.
    """

    @staticmethod
    async def preview_or_warning(
        request: GeoramaDrfRequest, entity: Model, preview: Coroutine[Any, Any, bytes | None]
    ) -> bytes | None:
        """Waits for the preview and turns a failed rendering into a warning for the user.

        Args:
            request: The request the warning is attached to.
            entity: The entity the preview is rendered for, its string representation
                names it in the warning.
            preview: The not yet awaited rendering of the preview.

        Returns:
            The png or `None` if Flytower could not render it.
        """
        try:
            return await preview
        except RequestError:
            messages.warning(
                request,
                _("The preview of '{name}' could not be generated.").format(
                    name=await sync_to_async(str)(entity)
                ),
            )
            return None


class OrganisationalModelViewSet(GeoramaOrganisationalMixin, viewsets.ModelViewSet):
    """A DRF ViewSet which uses organisational bound tables to filter automatically for
    only organisations defined by the request.

    Attributes:
        request: The normal rest_framework.request.Request which is extended by the
            georama.core.middleware.organisation.OrganisationMiddleware with the
            georama_organisation attribute.
    """

    pass


class GeoramaObjPermViewSetReadOnly(
    GeoramaObjPermMixin,
    GeoramaManageableMixin,
    GeoramaOrganisationalMixin,
    GeoramaTemplateViewSetReadOnly,
):
    """This viewset offers a read-only variant which is filtered for object
    permissions on the configured permissions. The content is filtered based on objects
    only! Since we have objects which can be `public` we generally allow anyone to access
    the endpoints.

    Attributes:
        permission_classes: The only allowed permission class here is `AllowAny` to allow
            access to anyone.
    """

    permission_classes = [AllowAny]


class GeoramaObjPermViewSet(
    GeoramaObjPermMixin, GeoramaManageableMixin, GeoramaOrganisationalMixin, GeoramaTemplateViewSet
):
    """This viewset offers a full CRUD variant which is filtered for object
    permissions on the configured permissions. The content is filtered based on objects
    only! Since we have objects which can be `public` we generally allow anyone to access
    the endpoints. All sensible not-safe endpoints (CRUD) are checked specifically.

    Attributes:
        permission_classes: The only allowed permission class here is `AllowAny` to allow
            readonly access to anyone.
    """

    permission_classes = [AllowAny]


class GeoramaManagerViewSet(GeoramaOrganisationalMixin, GeoramaTemplateViewSet):
    """This viewset is meant to be used when permissions are based on the model itself.
    meaning the normal behaviour Django and DRF offer. It is explicitly not ment to be used
    for object permissions. It is prepared to be used as a management GUI/API for a model.

    Attributes:
        permission_classes: The default permission class is `GeoramaModelPermissions`.
            Bulk endpoints require authentication and leave the rest to the permissions of
            the bulk action, which accepts model as well as object permissions.
    """

    permission_classes = [GeoramaModelPermissions]

    async def get_breadcrumbs(self):
        app_menu = apps.get_app_config(self.queryset.model._meta.app_label).app_menu()
        return [
            Breadcrumb(app_menu.title),
            Breadcrumb(
                self.queryset.model._meta.verbose_name_plural,
                reverse(self.url_name_list.replace("manager-", "")),
            ),
            Breadcrumb(_("Manage")),
        ]


class GeoramaManagerWithPermissionsViewSet(GeoramaManagerViewSet):
    """This viewset is meant to be used when permissions are based on the model itself.
    meaning the normal behaviour Django and DRF offer. It is explicitly not ment to be used
    for object permissions. It is prepared to be used as a management GUI/API for a model.

    Attributes:
        permission_classes: This view should only have one
            permission class - `GeoramaModelPermissions` this permission class is used
            to check for permissions on different places of the viewset.
    """

    permissions_template_name: str = "core/drf/default/permissions.html"
    permissions_list_template_name: str = "core/drf/default/includes/permissions_list_htmx.html"
    permissions_inherited_template_name: str = (
        "core/drf/default/includes/permissions_inherited_htmx.html"
    )

    permissions_serializer_class = ObjectPermissionSerializer
    permissions_action_serializer_class = PermissionActionSerializer

    async def _get_model_permissions(self) -> dict[str, bool]:
        """We are calculating the permissions based on the DRF permission class.

        Returns:
            The permission dict, containing the information about the users edit
            permissions on the model of this viewset.
        """
        return {
            **(await super()._get_model_permissions()),
            "can_manage_permissions": await self.request.user.ahas_perms(
                [f"{self.queryset.model._meta.app_label}.manage_object_permissions"]
            ),
        }

    @property
    def url_name_permissions(self):
        return self.url_name("permissions")

    def _redirect(self, request, pk):
        target_url = reverse(self.url_name_permissions, kwargs={"pk": pk})
        query_string = request.GET.urlencode()
        if query_string:
            target_url = f"{target_url}?{query_string}"
        return redirect(target_url)

    @staticmethod
    def _permission_exist(perm_model, entity_id, codename, pk):
        return Exists(
            perm_model.objects.filter(
                **{entity_id: OuterRef("pk")},
                content_object_id=pk,
                permission__codename=codename,
            )
        )

    def _permission_time_created(self, perm_model, pk):
        perm_model_name = perm_model._meta.model_name
        return Min(
            f"{perm_model_name}__time_created",
            filter=Q(
                **{
                    f"{perm_model_name}__content_object_id": pk,
                    f"{perm_model_name}__permission__codename__in": list(
                        self.queryset.model.PERMISSIONS.values()
                    ),
                },
            ),
        )

    async def _get_object_organisation_id(self, pk: str):
        """The organisation of the object, the users offered for permissions are members of it."""
        field = self.queryset.model.ORGANISATION_FIELD_NAME
        return await self.queryset.model.objects.filter(pk=pk).values_list(field, flat=True).aget()

    @staticmethod
    def _get_users_queryset(organisation_id):
        return User.objects.filter(
            ~Q(username="AnonymousUser"),
            is_superuser=False,
            memberships__organisation_id=organisation_id,
        )

    def _build_users_permissions_qs(
        self,
        pk: str,
        organisation_id,
        sort_by_latest: bool,
        permission_filters: dict,
        filter_name: str,
    ):
        group_perm_model = self.queryset.model.group_object_permissions.rel.related_model
        user_perm_model = self.queryset.model.user_object_permissions.rel.related_model

        qs = self._get_users_queryset(organisation_id).annotate(
            entity_id=F("pk"),
            entity_name=F("username"),
            entity_permissions=JSONObject(
                **{
                    permission: self._permission_exist(user_perm_model, "user_id", codename, pk)
                    for permission, codename in self.queryset.model.PERMISSIONS.items()
                }
            ),
            inherited_permissions=JSONObject(
                **{
                    permission: self._permission_exist(
                        group_perm_model, "group__user", codename, pk
                    )
                    for permission, codename in self.queryset.model.PERMISSIONS.items()
                }
            ),
            permission_time_created=self._permission_time_created(user_perm_model, pk),
        )

        qs = (
            qs.order_by("permission_time_created", "username")
            if sort_by_latest
            else qs.order_by("username")
        )
        qs = qs.filter(
            *(
                self._permission_exist(user_perm_model, "user_id", codename, pk)
                for permission, codename in self.queryset.model.PERMISSIONS.items()
                if permission_filters[permission]
            )
        )
        if filter_name:
            qs = qs.filter(entity_name__icontains=filter_name)

        return qs

    def _build_groups_permissions_qs(
        self,
        pk: str,
        sort_by_latest: bool,
        permission_filters: dict,
        filter_name: str,
        filter_user: str,
    ):
        group_perm_model = self.queryset.model.group_object_permissions.rel.related_model

        qs = Group.objects.annotate(
            entity_id=F("pk"),
            entity_name=F("name"),
            entity_permissions=JSONObject(
                **{
                    permission: self._permission_exist(group_perm_model, "group_id", codename, pk)
                    for permission, codename in self.queryset.model.PERMISSIONS.items()
                }
            ),
            inherited_permissions=Value(None, output_field=JSONField()),
            permission_time_created=self._permission_time_created(group_perm_model, pk),
        )

        qs = (
            qs.order_by("permission_time_created", "name")
            if sort_by_latest
            else qs.order_by("name")
        )
        qs = qs.filter(
            *(
                self._permission_exist(group_perm_model, "group_id", codename, pk)
                for permission, codename in self.queryset.model.PERMISSIONS.items()
                if permission_filters[permission]
            )
        )
        if filter_name:
            qs = qs.filter(entity_name__icontains=filter_name)
        if filter_user:
            qs = qs.filter(user__pk=filter_user)
        return qs

    async def _build_permissions_html_context(
        self,
        context: dict,
        pk: str,
        data,
        sort_by_latest: bool,
        permission_filters: dict,
        filter_name: str,
        entity_field: str,
        search_fields_hint: str,
    ) -> dict:
        context.update(await self._get_model_permissions())
        context["permissions_url_name"] = self.url_name_permissions
        context["permissions_entity_field"] = entity_field
        context["available_permissions"] = self.queryset.model.PERMISSIONS.keys()
        context["search_fields_hint"] = search_fields_hint
        context["search_param"] = "filter_name"
        context["search_term"] = filter_name
        context["permission_filters"] = permission_filters
        context["sort_by_latest"] = sort_by_latest
        context["object_list"] = data
        context["limit"] = self.paginator.limit
        context.update(self.paginator.get_html_context())
        context["per_page_options"] = settings.LIST_PAGE_SIZES
        context["breadcrumbs"][-1].view_name = self.reverse_action("detail", [pk])
        context["breadcrumbs"].append(Breadcrumb(_("Permissions")))
        context["permissions_list"] = self.permissions_list_template_name
        context["is_modal"] = self.request.query_params.get("is_modal")

        context["action_choices"] = list(
            self.permissions_action_serializer_class().fields["action"].choices.items()
        )
        return context

    @action(detail=True, methods=["get", "post"], url_path="permissions")
    async def permissions(self, request: GeoramaDrfRequest, pk: str):
        context = await self._prepare_single_context()

        if request.method == "POST":
            action_map = self.queryset.model.ACTION_MAP

            payload_serializer = self.permissions_action_serializer_class(data=request.data)
            if not payload_serializer.is_valid():
                messages.error(request, payload_serializer.errors)
                return self._redirect(request, pk)

            action_name = payload_serializer.validated_data["action"]
            users = payload_serializer.validated_data["users"]
            groups = payload_serializer.validated_data["groups"]

            add, permission_names, _action_label = action_map[action_name]
            permission_action = sync_to_async(assign_perm) if add else sync_to_async(remove_perm)
            found_users = []
            found_groups = []

            # Should we do some validation here (or in the serializers) ?
            organisation_id = await self._get_object_organisation_id(pk)
            async for user in self._get_users_queryset(organisation_id).filter(id__in=users):
                found_users.append(str(user.id))
                for permission_name in permission_names:
                    full_permission = f"{self.queryset.model._meta.app_label}.{permission_name}"
                    await permission_action(full_permission, user, context["object"])

            # Should we do some validation here (or in the serializers) ?
            async for group in Group.objects.filter(id__in=groups):
                found_groups.append(str(group.id))
                for permission_name in permission_names:
                    full_permission = f"{self.queryset.model._meta.app_label}.{permission_name}"
                    await permission_action(full_permission, group, context["object"])

            if request.accepted_renderer.format == "html":
                return self._redirect(request, pk)

            return Response(
                {
                    "detail": "Permissions assigned.",
                    "action": action_name,
                    "users": found_users,
                    "groups": found_groups,
                },
                status=status.HTTP_200_OK,
            )

        permission_filters = {
            permission: f"filter_{permission}" in request.query_params
            for permission in self.queryset.model.PERMISSIONS
        }
        sort_by_latest = "sort_by_latest" in request.query_params
        filter_name = request.query_params.get("filter_name", "")
        filter_user = request.query_params.get("filter_user", "")

        entity = request.query_params.get("entity", "groups")

        if entity == "users":
            organisation_id = await self._get_object_organisation_id(pk)
            qs = self._build_users_permissions_qs(
                pk, organisation_id, sort_by_latest, permission_filters, filter_name
            )
            entity_field = "users"
            search_fields_hint = _("searchable fields: user name")
        elif entity == "groups":
            qs = self._build_groups_permissions_qs(
                pk, sort_by_latest, permission_filters, filter_name, filter_user
            )
            entity_field = "groups"
            search_fields_hint = _("searchable fields: group name")
        else:
            raise Exception("Must provide valid entity (users or groups)")

        pqs = await self.apaginate_queryset(qs)
        serializer = self.permissions_serializer_class(pqs, many=True)
        data = await get_data(serializer)

        if request.accepted_renderer.format == "html":
            context = await self._build_permissions_html_context(
                context,
                pk,
                data,
                sort_by_latest,
                permission_filters,
                filter_name,
                entity_field,
                search_fields_hint,
            )

            if request.META.get("HTTP_HX_REQUEST") == "true":
                if request.META.get("HTTP_HX_TARGET", "").startswith("inherited-permissions-"):
                    template = self.permissions_inherited_template_name
                else:
                    template = self.permissions_list_template_name
            else:
                template = self.permissions_template_name

            return Response(context, template_name=template)

        return await self.get_apaginated_response(data)
