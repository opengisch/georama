from django.contrib.auth.base_user import AbstractBaseUser
from django.db import models
from django.utils import timezone

from georama.core.common.managers import OrganisationalManager
from georama.processes.interface.ogc_api.processes.part1.v_100.main import StatusCode


class JobManager(OrganisationalManager):
    """Manager of the jobs, a job belongs to the organisation of its process."""

    def get_queryset(self) -> models.QuerySet:
        """Always prefetch bound fields to reduce queries.

        Returns:
            the filtered QuerySet
        """
        return super().get_queryset().select_related("process", "created_by")

    def expired(self) -> models.QuerySet:
        """Jobs which outlived their `expires`.

        Returns:
            the filtered QuerySet
        """
        return self.get_queryset().filter(expires__lte=timezone.now())

    def unfinished(self, issuer: AbstractBaseUser | None) -> models.QuerySet:
        """Jobs of an issuer which are queued or running as far as their record knows. The
        record is only refreshed when someone looks at the job, so some of them may be
        finished already.

        Args:
            issuer: The user who executed the jobs, `None` for the anonymous executions.

        Returns:
            the filtered QuerySet
        """
        return self.get_queryset().filter(
            created_by=issuer,
            status__in=[StatusCode.ACCEPTED, StatusCode.RUNNING],
            expires__gt=timezone.now(),
        )
