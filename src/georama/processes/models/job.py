import shutil
import uuid
from pathlib import Path

from django.contrib.auth import get_user_model
from django.db import models, transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from qgis_server_light.interface.dispatcher.common import JobState, Status
from qgis_server_light.interface.job.process.output import ProcessResult, Reference
from xsdata.formats.dataclass.parsers import JsonParser
from xsdata.formats.dataclass.serializers import DictEncoder

from georama.core.common.xsdata import get_dict_decoder
from georama.processes.interface.ogc_api.processes.part1.v_100.main import StatusCode
from georama.processes.managers.job import JobManager
from georama.processes.processes_config import Config

User = get_user_model()


class Job(models.Model):
    """The record of an execution. QSL only keeps the state of a job for a while, the
    job record keeps what Georama needs to answer for it afterwards: the execute request
    of the client, the last state and the result, until the job expires.
    """

    ORGANISATION_FIELD_NAME = "process__organisation"

    STATUS_CODE_BY_QSL_STATUS = {
        Status.QUEUED: StatusCode.ACCEPTED,
        Status.RUNNING: StatusCode.RUNNING,
        Status.SUCCESS: StatusCode.SUCCESSFUL,
        Status.FAILURE: StatusCode.FAILED,
        Status.DISMISSED: StatusCode.DISMISSED,
    }

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        help_text=_("Identifier of the job, also used as job id in QGIS-Server-Light."),
    )
    created_by = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        help_text=_(
            "The issuer of the job, empty for an anonymous execution of a public process. "
            "Such a job is reachable for everyone who knows its id."
        ),
    )
    created_at = models.DateTimeField(auto_created=True)
    process = models.ForeignKey("Process", on_delete=models.CASCADE)
    job_parameters = models.JSONField(
        help_text=_("The execute request of the client, what the job was executed with."),
    )
    qsl_job_parameters = models.JSONField(
        null=True,
        blank=True,
        help_text=_(
            "The execute request as sent to QGIS-Server-Light, with the layers resolved and "
            "their credentials redacted. Only for debugging."
        ),
    )
    job_result = models.JSONField(null=True)
    status = models.CharField(
        max_length=16,
        choices=[(status_code.value, status_code.value) for status_code in StatusCode],
        default=StatusCode.ACCEPTED.value,
    )
    message = models.TextField(null=True, blank=True)
    progress = models.PositiveSmallIntegerField(null=True, blank=True)
    finished = models.DateTimeField(null=True, blank=True)
    updated = models.DateTimeField(null=True, blank=True)
    expires = models.DateTimeField()

    objects = JobManager()

    class Meta:
        verbose_name = f"{_('Job')}"
        verbose_name_plural = f"{_('Jobs')}"

    def __str__(self):
        return str(self.id)

    @property
    def title(self):
        return self.process.title

    @property
    def is_finished(self) -> bool:
        return self.status in (StatusCode.SUCCESSFUL, StatusCode.FAILED, StatusCode.DISMISSED)

    def apply_state(self, job_state: JobState | None):
        """Takes over the state QSL reports for the job. The record is not saved, the
        caller decides when.

        Args:
            job_state: The state of the job in QSL, `None` if QSL doesn't know the job
                anymore, which is a failure from the client's point of view.
        """
        self.updated = timezone.now()
        if job_state is None:
            self.status = StatusCode.FAILED.value
            self.message = gettext("The job is not known to the process-workers anymore.")
        else:
            self.status = self.STATUS_CODE_BY_QSL_STATUS[job_state.status].value
            self.message = job_state.message
            self.progress = job_state.progress
            if job_state.result is not None:
                process_result = JsonParser().from_bytes(job_state.result.data, ProcessResult)
                self.job_result = DictEncoder().encode(process_result)
        if self.is_finished and self.finished is None:
            self.finished = self.updated

    def dismiss(self):
        """Marks the job as dismissed and drops its results, a dismissed job is not meant
        to be used anymore, whether it was still running or not. Stopping it in QSL and
        removing its outputs is up to the caller. The record is not saved, the caller
        decides when.
        """
        self.updated = timezone.now()
        self.status = StatusCode.DISMISSED.value
        self.message = gettext("The job was dismissed.")
        self.job_result = None
        if self.finished is None:
            self.finished = self.updated

    @property
    def process_result(self) -> ProcessResult | None:
        if self.job_result is None:
            return None
        return get_dict_decoder().decode(self.job_result, ProcessResult)

    @property
    def results_url(self) -> str:
        return reverse("processes:job-results", kwargs={"jobId": self.pk})

    def output_url(self, output_id: str) -> str:
        return reverse("processes:job-output", kwargs={"jobId": self.pk, "output_id": output_id})

    @property
    def input_values(self) -> dict[str, list]:
        """The input values of the execute request for the job page, a process input
        shown by its title instead of its id.

        Returns:
            The values by input id, always as list.
        """
        # a process input is shown by the title it had when the job was executed
        layer_titles = self.layer_titles
        return {
            input_id: [
                layer_titles.get(value, value)
                for value in (values if isinstance(values, list) else [values])
            ]
            for input_id, values in self.job_parameters["inputs"].items()
        }

    @property
    def layer_titles(self) -> dict[str, str]:
        """The titles of the process inputs as they were resolved for QSL.

        Returns:
            The title by process input id, empty if the request never reached QSL.
        """
        if self.qsl_job_parameters is None:
            return {}
        return {
            value["id"]: value["name"]
            for execute_input in self.qsl_job_parameters["inputs"]
            for value in execute_input["value"]
            if isinstance(value, dict)
        }

    def reference(self, output_id: str) -> Reference | None:
        """The file an output of a successful job points to.

        Args:
            output_id: The id of the output.

        Returns:
            The reference, `None` if the job isn't successful or the output is no file.
        """
        if self.status != StatusCode.SUCCESSFUL:
            return None
        for output in self.process_result.outputs:
            if output.id == output_id and isinstance(output.value, Reference):
                return output.value
        return None

    @property
    def output_dir(self) -> Path:
        # the process-workers write every job into its own dir named by the job id
        return Config().output_dir / str(self.id)

    def remove_outputs(self):
        """Removes the files the process-worker wrote for the job, once the transaction
        around it is committed. Deleting the job and dismissing a finished one both need
        it, so it lives here and not in the signal handler.
        """
        output_dir = self.output_dir
        # a rolled back transaction keeps the files
        transaction.on_commit(lambda: shutil.rmtree(output_dir, ignore_errors=True))

    @staticmethod
    def remove_output_dir(sender, instance: "Job", **kwargs):
        # connected to post_delete, so cascades and queryset deletes take the dir along too
        instance.remove_outputs()

    @staticmethod
    def reference_path(reference: Reference) -> Path | None:
        """Resolves the file of a reference below the output dir.

        Args:
            reference: The reference of an output, relative to the output dir.

        Returns:
            The absolute path, `None` if it points outside the output dir.
        """
        output_dir = Config().output_dir.resolve()
        path = (output_dir / reference.href).resolve()
        # the path comes from the worker, still a file outside the output dir is never served
        if not path.is_relative_to(output_dir):
            return None
        return path
