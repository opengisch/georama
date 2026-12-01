import logging
import shutil
from collections import namedtuple
from datetime import timedelta

import pytest
from django.utils import timezone
from qgis_server_light.interface.dispatcher.common import JobState, Status
from qgis_server_light.interface.job.process.description import ProcessDescriptions

from georama.processes.models import Job


@pytest.mark.django_db
class TestExecuteRate:
    def test_anonymous_clients_share_one_counter(
        self,
        client,
        settings,
        state_queue,
        buffer_process,
        buffer_process_description,
        rivers_process_input,
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )
        state_queue.job_state = JobState(id="job", status=Status.QUEUED)
        # all anonymous clients together may execute twice an hour
        settings.PROCESSES_ANONYMOUS_EXECUTE_RATE = "2/hour"

        # Georama knows no client apart, so two executions use the whole budget
        for _ in range(2):
            response = client.post(
                f"/processes/processes/{buffer_process.algorithm_id}/execution?f=json",
                {"inputs": {"INPUT": str(rivers_process_input.id), "DISTANCE": 10}},
                content_type="application/json",
                headers={"Prefer": "respond-async"},
            )
            assert response.status_code == 201

        # the third one is refused with the exception document of the OGC API
        response = client.post(
            f"/processes/processes/{buffer_process.algorithm_id}/execution?f=json",
            {"inputs": {"INPUT": str(rivers_process_input.id), "DISTANCE": 10}},
            content_type="application/json",
            headers={"Prefer": "respond-async"},
        )
        assert response.status_code == 429
        assert response.json()["title"] == "Too Many Requests"
        # the counter of the hour runs out in a bit less than an hour
        assert 3500 < int(response.headers["Retry-After"]) <= 3600
        assert Job.objects.count() == 2

        # looking at the form of the HTML page is no execution, it is still offered
        response = client.get(
            f"/processes/processes/{buffer_process.algorithm_id}/execution?f=html"
        )
        assert response.status_code == 200

    def test_user_has_an_own_counter(
        self,
        client,
        settings,
        state_queue,
        buffer_process,
        buffer_process_description,
        rivers_process_input,
        user_with_membership_global,
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )
        state_queue.job_state = JobState(id="job", status=Status.QUEUED)
        settings.PROCESSES_ANONYMOUS_EXECUTE_RATE = "1/hour"
        settings.PROCESSES_USER_EXECUTE_RATE = "1/minute"

        # an anonymous client used up the budget of all anonymous clients
        response = client.post(
            f"/processes/processes/{buffer_process.algorithm_id}/execution?f=json",
            {"inputs": {"INPUT": str(rivers_process_input.id), "DISTANCE": 10}},
            content_type="application/json",
            headers={"Prefer": "respond-async"},
        )
        assert response.status_code == 201

        # the user still has their own one execution a minute
        client.force_login(user_with_membership_global)
        response = client.post(
            f"/processes/processes/{buffer_process.algorithm_id}/execution?f=json",
            {"inputs": {"INPUT": str(rivers_process_input.id), "DISTANCE": 10}},
            content_type="application/json",
            headers={"Prefer": "respond-async"},
        )
        assert response.status_code == 201
        response = client.post(
            f"/processes/processes/{buffer_process.algorithm_id}/execution?f=json",
            {"inputs": {"INPUT": str(rivers_process_input.id), "DISTANCE": 10}},
            content_type="application/json",
            headers={"Prefer": "respond-async"},
        )
        assert response.status_code == 429

    def test_empty_rate_is_no_limit(
        self,
        client,
        settings,
        state_queue,
        buffer_process,
        buffer_process_description,
        rivers_process_input,
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )
        # the jobs finish right away, so the limit of unfinished jobs doesn't step in
        state_queue.job_state = JobState(id="job", status=Status.SUCCESS)
        settings.PROCESSES_ANONYMOUS_EXECUTE_RATE = ""

        for _ in range(10):
            response = client.post(
                f"/processes/processes/{buffer_process.algorithm_id}/execution?f=json",
                {"inputs": {"INPUT": str(rivers_process_input.id), "DISTANCE": 10}},
                content_type="application/json",
                headers={"Prefer": "respond-async"},
            )
            assert response.status_code == 201


@pytest.mark.django_db
class TestUnfinishedJobs:
    def test_issuer_with_too_many_unfinished_jobs_is_refused(
        self,
        client,
        settings,
        state_queue,
        buffer_process,
        buffer_process_description,
        rivers_process_input,
        user_with_membership_global,
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )
        # the workers report every job as still running
        state_queue.job_state = JobState(id="job", status=Status.RUNNING)
        settings.PROCESSES_MAX_UNFINISHED_JOBS = 2
        settings.PROCESSES_JOB_POLL_INTERVAL = 2
        # the user has two jobs running already
        now = timezone.now()
        for _ in range(2):
            Job.objects.create(
                created_by=user_with_membership_global,
                created_at=now,
                expires=now + timedelta(days=1),
                process=buffer_process,
                job_parameters={"inputs": {}, "outputs": {}},
                status="running",
            )
        client.force_login(user_with_membership_global)

        response = client.post(
            f"/processes/processes/{buffer_process.algorithm_id}/execution?f=json",
            {"inputs": {"INPUT": str(rivers_process_input.id), "DISTANCE": 10}},
            content_type="application/json",
            headers={"Prefer": "respond-async"},
        )

        assert response.status_code == 429
        assert response.json()["detail"] == (
            "Too many jobs are queued or running, please wait until one of them finished."
        )
        # the job page polls with the same interval, a job may be done by then
        assert response.headers["Retry-After"] == "2"
        # nothing went to the workers
        assert state_queue.submitted == []

    def test_jobs_finished_meanwhile_free_the_issuer(
        self,
        client,
        settings,
        state_queue,
        buffer_process,
        buffer_process_description,
        rivers_process_input,
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )
        settings.PROCESSES_MAX_UNFINISHED_JOBS = 2
        # two anonymous jobs were executed asynchronously and nobody looked at them since,
        # so their records still tell they are running
        now = timezone.now()
        for _ in range(2):
            Job.objects.create(
                created_by=None,
                created_at=now,
                expires=now + timedelta(days=1),
                process=buffer_process,
                job_parameters={"inputs": {}, "outputs": {}},
                status="running",
            )
        # but the workers are done with them
        state_queue.job_state = JobState(id="job", status=Status.SUCCESS)

        response = client.post(
            f"/processes/processes/{buffer_process.algorithm_id}/execution?f=json",
            {"inputs": {"INPUT": str(rivers_process_input.id), "DISTANCE": 10}},
            content_type="application/json",
            headers={"Prefer": "respond-async"},
        )

        assert response.status_code == 201
        # the records were refreshed on the way
        assert Job.objects.filter(status="successful").count() == 2

    def test_unfinished_jobs_of_others_do_not_count(
        self,
        client,
        settings,
        state_queue,
        buffer_process,
        buffer_process_description,
        rivers_process_input,
        user_with_membership_global,
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )
        state_queue.job_state = JobState(id="job", status=Status.RUNNING)
        settings.PROCESSES_MAX_UNFINISHED_JOBS = 1
        # anonymous clients keep their one job running
        now = timezone.now()
        Job.objects.create(
            created_by=None,
            created_at=now,
            expires=now + timedelta(days=1),
            process=buffer_process,
            job_parameters={"inputs": {}, "outputs": {}},
            status="running",
        )
        client.force_login(user_with_membership_global)

        response = client.post(
            f"/processes/processes/{buffer_process.algorithm_id}/execution?f=json",
            {"inputs": {"INPUT": str(rivers_process_input.id), "DISTANCE": 10}},
            content_type="application/json",
            headers={"Prefer": "respond-async"},
        )

        # the user is an issuer of their own
        assert response.status_code == 201


@pytest.mark.django_db
class TestOutputSpace:
    @pytest.mark.parametrize(
        "free_megabytes, status_code",
        [
            # just enough space left
            (1024, 201),
            # a megabyte too little
            (1023, 503),
        ],
    )
    def test_execution_needs_free_space_for_the_outputs(
        self,
        client,
        settings,
        state_queue,
        buffer_process,
        buffer_process_description,
        rivers_process_input,
        process_output_dir,
        monkeypatch,
        free_megabytes,
        status_code,
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )
        state_queue.job_state = JobState(id="job", status=Status.QUEUED)
        settings.PROCESSES_OUTPUT_MIN_FREE_SPACE = 1024
        # the volume of the outputs has this much space left
        usage = namedtuple("usage", "total used free")
        monkeypatch.setattr(
            shutil, "disk_usage", lambda path: usage(0, 0, free_megabytes * 1024 * 1024)
        )

        response = client.post(
            f"/processes/processes/{buffer_process.algorithm_id}/execution?f=json",
            {"inputs": {"INPUT": str(rivers_process_input.id), "DISTANCE": 10}},
            content_type="application/json",
            headers={"Prefer": "respond-async"},
        )

        assert response.status_code == status_code

    def test_running_out_of_space_is_told_to_the_operator(
        self,
        client,
        settings,
        state_queue,
        buffer_process,
        buffer_process_description,
        rivers_process_input,
        process_output_dir,
        monkeypatch,
        caplog,
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )
        settings.PROCESSES_OUTPUT_MIN_FREE_SPACE = 1024
        # the volume of the outputs is full
        usage = namedtuple("usage", "total used free")
        monkeypatch.setattr(shutil, "disk_usage", lambda path: usage(0, 0, 0))

        with caplog.at_level(logging.WARNING):
            response = client.post(
                f"/processes/processes/{buffer_process.algorithm_id}/execution?f=json",
                {"inputs": {"INPUT": str(rivers_process_input.id), "DISTANCE": 10}},
                content_type="application/json",
                headers={"Prefer": "respond-async"},
            )

        # the client learns that it is no fault of its request
        assert response.status_code == 503
        assert response.json()["detail"] == (
            "There is not enough space left for the outputs of a job."
        )
        # the operator has to act, the log tells
        assert f"The output dir {process_output_dir} is running out of space." in caplog.text
        assert Job.objects.count() == 0
        assert state_queue.submitted == []

    def test_output_dir_not_created_yet_is_no_reason_to_refuse(
        self,
        client,
        settings,
        state_queue,
        buffer_process,
        buffer_process_description,
        rivers_process_input,
        tmp_path,
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )
        state_queue.job_state = JobState(id="job", status=Status.QUEUED)
        # the process-workers create the dir with their first output
        settings.PROCESSES_OUTPUT_DIR = str(tmp_path / "process_output")

        response = client.post(
            f"/processes/processes/{buffer_process.algorithm_id}/execution?f=json",
            {"inputs": {"INPUT": str(rivers_process_input.id), "DISTANCE": 10}},
            content_type="application/json",
            headers={"Prefer": "respond-async"},
        )

        assert response.status_code == 201
