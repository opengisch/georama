import uuid
from datetime import UTC, datetime

from georama.processes.interface.ogc_api.processes.part1.v_100.main import (
    Link,
    Results,
    StatusCode,
    StatusInfo,
)
from georama.processes.mappers.job import JobMapper
from georama.processes.models import Job, Process


class TestJobMapper:
    def test_file_is_a_download_link(self):
        # a buffer job which went well, the worker reported a file and a plain number
        # as its outputs
        job = Job(
            id=uuid.UUID("6f1c0f3e-0000-4000-8000-000000000001"),
            process=Process(algorithm_id="native:buffer"),
            status=StatusCode.SUCCESSFUL.value,
            job_result={
                "outputs": [
                    {
                        "id": "OUTPUT",
                        # the worker tells the file relative to the output dir
                        "value": {
                            "href": "6f1c0f3e-0000-4000-8000-000000000001/OUTPUT.geojson",
                            "type": "application/geo+json",
                        },
                    },
                    {"id": "FEATURE_COUNT", "value": 3},
                ],
                "log": "",
            },
        )

        # the mapper gets a way to make absolute URLs, just like a view would hand over
        # the one of its request
        results = JobMapper(lambda path: f"http://testserver{path}").map_results(job)

        # the client gets the download URL instead, the dir of the worker stays hidden,
        # the number on the other hand is handed over as it is
        assert results == Results(
            outputs={
                "OUTPUT": Link(
                    href="http://testserver/processes/jobs/"
                    "6f1c0f3e-0000-4000-8000-000000000001/results/OUTPUT/",
                    type="application/geo+json",
                ),
                "FEATURE_COUNT": 3,
            }
        )

    def test_successful_job_links_its_results_and_files(self):
        # the buffer job took a minute, wrote one file and has nothing left to do
        created_at = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
        finished = datetime(2026, 11, 29, 12, 1, tzinfo=UTC)
        job = Job(
            id=uuid.UUID("6f1c0f3e-0000-4000-8000-000000000001"),
            process=Process(algorithm_id="native:buffer"),
            status=StatusCode.SUCCESSFUL.value,
            progress=100,
            created_at=created_at,
            finished=finished,
            updated=finished,
            job_result={
                "outputs": [
                    {
                        "id": "OUTPUT",
                        "value": {
                            "href": "6f1c0f3e-0000-4000-8000-000000000001/OUTPUT.geojson",
                            "type": "application/geo+json",
                        },
                    }
                ],
                "log": "",
            },
        )

        status_info = JobMapper(lambda path: f"http://testserver{path}").map_status_info(job)

        # all links of the job hang below its URL
        job_url = "http://testserver/processes/jobs/6f1c0f3e-0000-4000-8000-000000000001"
        # the times and the progress are passed through, the links are where the
        # mapper does its real work
        assert status_info == StatusInfo(
            type="process",
            job_id="6f1c0f3e-0000-4000-8000-000000000001",
            process_id="native:buffer",
            status=StatusCode.SUCCESSFUL,
            progress=100,
            created=created_at,
            finished=finished,
            updated=finished,
            links=[
                # the job points to itself, so the client can keep asking about it
                Link(rel="self", href=f"{job_url}/", type="application/json", title="Job status"),
                # and since it is done, to its results as well
                Link(
                    rel="http://www.opengis.net/def/rel/ogc/1.0/results",
                    href=f"{job_url}/results/",
                    type="application/json",
                    title="Job results",
                ),
                # the file can be downloaded right from the status
                Link(
                    rel="enclosure",
                    href=f"{job_url}/results/OUTPUT/",
                    type="application/geo+json",
                    title="OUTPUT",
                ),
            ],
        )

    def test_running_job_only_links_itself(self):
        # the buffer job is still busy, not quite halfway through
        job = Job(
            id=uuid.UUID("6f1c0f3e-0000-4000-8000-000000000001"),
            process=Process(algorithm_id="native:buffer"),
            status=StatusCode.RUNNING.value,
            progress=42,
        )

        status_info = JobMapper(lambda path: f"http://testserver{path}").map_status_info(job)

        # there are no results yet, the client polls the status with its progress
        assert status_info.status == StatusCode.RUNNING
        assert status_info.progress == 42
        assert [link.rel for link in status_info.links] == ["self"]
