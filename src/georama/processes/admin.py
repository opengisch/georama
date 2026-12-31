from django.contrib import admin

from georama.core.common.admin import OrganisationalModelAdmin
from georama.processes.models.job import Job


@admin.register(Job)
class JobAdmin(OrganisationalModelAdmin):
    readonly_fields = ["job_parameters", "flytower_job_parameters", "job_result"]

    def has_change_permission(self, request, obj=None):
        # an executed job is a record of what happened, the admin only looks at it
        if obj is not None:
            return False
        return super().has_change_permission(request, obj)

    def get_fields(self, request, obj=None):
        # Django puts read-only fields last, but who executed the job is the first thing
        # to look at
        fields = super().get_fields(request, obj)
        return ["created_by", *(field for field in fields if field != "created_by")]
