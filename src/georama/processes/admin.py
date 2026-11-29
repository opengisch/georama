from django.contrib import admin

from georama.core.common.admin import OrganisationalModelAdmin
from georama.processes.models.job import Job


@admin.register(Job)
class JobAdmin(OrganisationalModelAdmin):
    readonly_fields = ["job_parameters", "qsl_job_parameters", "job_result"]
