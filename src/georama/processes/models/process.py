import uuid

from django.contrib.auth import get_user_model
from django.db import models
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from guardian.managers import GroupObjectPermissionManager, UserObjectPermissionManager
from guardian.models import GroupObjectPermissionBase, UserObjectPermissionBase
from qgis_server_light.interface.job.process.description import (
    ProcessDescription,
    ProcessWarning,
)

from georama.core.common.managers import OrganisationalManager
from georama.core.models.organisation import Organisation
from georama.processes.apps import central_app_label
from georama.processes.interface.ogc_api.processes.part1.v_100.main import ProcessDetail
from georama.processes.managers.process import ProcessManager

User = get_user_model()


class Process(models.Model):
    """A QGIS processing algorithm published as process of the OGC API. Only the
    algorithm id is stored, everything else is told by the process-workers serving it
    and attached at runtime.

    Attributes:
        process_description: The description QSL serves for the algorithm, `None` if no
            alive worker serves it. Set by `ProcessQuerySet.adescribed` or the viewsets.
        process_detail: The description the client sees, with the process inputs it may
            use. Set by the viewset.
        process_warning: The warning if the workers don't agree on the algorithm. Only
            seen on the management pages.
    """

    ORGANISATION_FIELD_NAME = "organisation"

    PERMISSIONS = {
        "can_view": "execute_process",
    }

    ACTION_MAP = {
        "grant": (True, [PERMISSIONS["can_view"]], "grant access"),
        "revoke": (False, list(PERMISSIONS.values()), "revoke access"),
    }

    class Meta:
        verbose_name = f"{_('Process')}"
        verbose_name_plural = f"{_('Processes')}"
        permissions = [
            ("manage_object_permissions", "Can manage object permissions"),
            ("execute_process", "Can execute process"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["algorithm_id", "organisation"],
                nulls_distinct=False,
                name="unique_process_algorithm_per_organisation",
            ),
        ]

    objects = ProcessManager()

    id = models.UUIDField(
        primary_key=True, default=uuid.uuid4, help_text=_("Identifier of the process.")
    )

    algorithm_id = models.CharField(
        help_text=_("Identifier of the QGIS processing algorithm this process publishes."),
    )

    public = models.BooleanField(default=False)

    organisation = models.ForeignKey(
        Organisation,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="processes",
        help_text=_("Organisation this process belongs to."),
    )

    process_description: ProcessDescription | None = None
    process_detail: ProcessDetail | None = None
    process_warning: ProcessWarning | None = None

    def __str__(self):
        return f"{self.title} ({self.algorithm_id})"

    def get_absolute_url(self):
        return reverse(
            f"{central_app_label}:process-detail", kwargs={"processID": self.algorithm_id}
        )

    @property
    def served(self) -> bool:
        return self.process_description is not None

    @property
    def title(self) -> str:
        if self.process_description is None:
            return self.algorithm_id
        return self.process_description.title

    @property
    def description(self) -> str | None:
        if self.process_description is None:
            return None
        return self.process_description.description


class UserManager(UserObjectPermissionManager, OrganisationalManager): ...


class GroupManager(GroupObjectPermissionManager, OrganisationalManager): ...


class ProcessUserObjectPermission(UserObjectPermissionBase):
    ORGANISATION_FIELD_NAME = "content_object__organisation"
    content_object = models.ForeignKey(
        Process, on_delete=models.CASCADE, related_name="user_object_permissions"
    )
    time_created = models.DateTimeField(auto_now_add=True)

    objects = UserManager()


class ProcessGroupObjectPermission(GroupObjectPermissionBase):
    ORGANISATION_FIELD_NAME = "content_object__organisation"
    content_object = models.ForeignKey(
        Process, on_delete=models.CASCADE, related_name="group_object_permissions"
    )
    time_created = models.DateTimeField(auto_now_add=True)

    objects = GroupManager()
