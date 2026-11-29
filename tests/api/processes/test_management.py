from datetime import timedelta

import pytest
from django.utils import timezone
from qgis_server_light.interface.job.process.description import (
    ProcessDescription,
    ProcessDescriptions,
)
from rest_framework.test import APIClient

from georama.processes.models import Job, Process, ProcessInput


@pytest.fixture
def admin_client(admin_user, admin_user_name, admin_password):
    client = APIClient()
    client.login(username=admin_user_name, password=admin_password)
    yield client


@pytest.mark.django_db
class TestPublishProcess:
    def test_served_algorithm_is_published(
        self, admin_client, state_queue, buffer_process_description
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )

        response = admin_client.post(
            "/processes/manage/processes/?f=json", {"algorithm_id": "native:buffer"}, format="json"
        )

        assert response.status_code == 201
        assert response.json()["title"] == "Buffer"
        process = Process.objects.get()
        assert process.algorithm_id == "native:buffer"
        # a new process is not public before access is granted
        assert process.public is False

    @pytest.mark.parametrize(
        "process_descriptions",
        [
            # no process-worker is alive
            ProcessDescriptions(),
            # the process-workers serve it for Georama itself only
            ProcessDescriptions(
                processes=[ProcessDescription(id="native:buffer", title="Buffer", internal=True)]
            ),
        ],
    )
    def test_algorithm_which_is_not_served(self, admin_client, state_queue, process_descriptions):
        state_queue.process_descriptions = process_descriptions

        response = admin_client.post(
            "/processes/manage/processes/?f=json", {"algorithm_id": "native:buffer"}, format="json"
        )

        assert response.status_code == 400
        assert response.json() == {
            "algorithm_id": ["Algorithm is not served by any process-worker."]
        }
        assert not Process.objects.exists()

    def test_algorithm_is_published_once(
        self, admin_client, state_queue, buffer_process, buffer_process_description
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )

        response = admin_client.post(
            "/processes/manage/processes/?f=json", {"algorithm_id": "native:buffer"}, format="json"
        )

        assert response.status_code == 400
        assert response.json() == {
            "algorithm_id": ["Algorithm is already published in this organisation."]
        }


@pytest.mark.django_db
class TestNonPublishedProcesses:
    def test_published_and_internal_ones_are_left_out(
        self,
        admin_client,
        state_queue,
        buffer_process,
        buffer_process_description,
        merge_process_description,
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[
                buffer_process_description,
                merge_process_description,
                ProcessDescription(
                    id="native:filedownloader", title="Download file", internal=True
                ),
            ]
        )

        response = admin_client.get("/processes/manage/processes/non_published/?f=json")

        # buffer is published already, the file downloader is for Georama itself
        assert [process["id"] for process in response.json()["results"]] == [
            "native:mergevectorlayers"
        ]


@pytest.mark.django_db
class TestPublishProcessInput:
    def test_datasource_is_published_once(self, admin_client, rivers_process_input):
        datasource = rivers_process_input.datasource

        # publishing the datasource again keeps the existing process input
        response = admin_client.post(
            "/processes/manage/process_inputs/publish_from_datasource/?f=json",
            {"pk": str(datasource.pk)},
            format="json",
        )

        assert response.status_code == 302
        assert list(ProcessInput.objects.all()) == [rivers_process_input]


@pytest.mark.django_db
class TestManageJob:
    def test_request_on_the_wire_is_not_shown(
        self, admin_client, buffer_process, user_with_membership_global
    ):
        now = timezone.now()
        job = Job.objects.create(
            created_by=user_with_membership_global,
            created_at=now,
            expires=now + timedelta(days=1),
            process=buffer_process,
            job_parameters={"inputs": {"DISTANCE": 10.0}, "outputs": {}},
            qsl_job_parameters={"process_id": "native:buffer", "inputs": [], "outputs": []},
        )

        response = admin_client.get(f"/processes/manage/jobs/{job.pk}/?f=json")

        # the request on the wire is only for debugging in the database
        assert response.status_code == 200
        assert response.json()["job_parameters"] == {"inputs": {"DISTANCE": 10.0}, "outputs": {}}
        assert "qsl_job_parameters" not in response.json()
