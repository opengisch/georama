from collections.abc import Callable

from django.urls import reverse
from qgis_server_light.interface.job.process.output import Reference

from georama.processes.interface.ogc_api.processes.part1.v_100.main import (
    Link,
    Results,
    StatusCode,
    StatusInfo,
)
from georama.processes.models.job import Job


class JobMapper:
    """Maps a job and the QSL result it holds to the status info and the results Georama
    shows its clients. A file of the result is relative to the job dir, the client gets
    the download URL instead.
    """

    def __init__(self, absolute_uri: Callable[[str], str]):
        self.absolute_uri = absolute_uri

    def map_status_info(self, job: Job) -> StatusInfo:
        links = [
            Link(
                rel="self",
                href=self.absolute_uri(reverse("processes:job-detail", kwargs={"jobId": job.pk})),
                type="application/json",
                title="Job status",
            )
        ]
        if job.status == StatusCode.SUCCESSFUL:
            links.append(
                Link(
                    rel="http://www.opengis.net/def/rel/ogc/1.0/results",
                    href=self.absolute_uri(job.results_url),
                    type="application/json",
                    title="Job results",
                )
            )
            # the files can be downloaded right from the status, without the results first
            links.extend(
                Link(
                    rel="enclosure",
                    href=self.absolute_uri(job.output_url(output.id)),
                    type=output.value.type,
                    title=output.id,
                )
                for output in job.process_result.outputs
                if isinstance(output.value, Reference)
            )
        return StatusInfo(
            type="process",
            job_id=str(job.pk),
            process_id=job.process.algorithm_id,
            status=StatusCode(job.status),
            message=job.message,
            progress=job.progress,
            created=job.created_at,
            finished=job.finished,
            updated=job.updated,
            links=links,
        )

    def map_results(self, job: Job) -> Results:
        return Results(
            outputs={
                output.id: self.map_output_value(job, output.id, output.value)
                for output in job.process_result.outputs
            }
        )

    def map_output_value(self, job: Job, output_id: str, value):
        if isinstance(value, Reference):
            return Link(href=self.absolute_uri(job.output_url(output_id)), type=value.type)
        return value
