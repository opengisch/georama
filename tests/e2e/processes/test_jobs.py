from datetime import timedelta

import pytest
from django.utils import timezone
from qgis_server_light.interface.dispatcher.common import JobState, Status

from georama.core.factories import UserFactory
from georama.processes.models import Job


@pytest.fixture
def other_user(membership_global):
    other_user = UserFactory.create(username="hamu", is_staff=False, is_superuser=False)
    other_user.memberships.add(membership_global)
    yield other_user
    other_user.delete()


@pytest.fixture
def successful_buffer_job(buffer_process, user_with_membership_global, process_output_dir):
    """A buffer job of the user, the worker wrote its output as GeoJSON."""
    now = timezone.now()
    job = Job.objects.create(
        created_by=user_with_membership_global,
        created_at=now,
        expires=now + timedelta(days=1),
        process=buffer_process,
        job_parameters={"inputs": {"DISTANCE": 10.0}, "outputs": {}},
        status="successful",
        finished=now,
        job_result={
            "outputs": [
                {
                    "id": "OUTPUT",
                    "value": {"href": "job/OUTPUT.geojson", "type": "application/geo+json"},
                }
            ],
            "log": "",
        },
    )
    (process_output_dir / "job").mkdir()
    (process_output_dir / "job" / "OUTPUT.geojson").write_text('{"type": "FeatureCollection"}')
    yield job
    job.delete()


@pytest.fixture
def running_buffer_job(buffer_process, user_with_membership_global):
    """A buffer job of the user the worker is still running."""
    now = timezone.now()
    job = Job.objects.create(
        created_by=user_with_membership_global,
        created_at=now,
        expires=now + timedelta(days=1),
        process=buffer_process,
        job_parameters={"inputs": {"DISTANCE": 10.0}, "outputs": {}},
        status="running",
    )
    yield job
    job.delete()


@pytest.mark.django_db
class TestJobVisibility:
    def test_job_is_seen_by_its_issuer_and_the_superuser_only(
        self, client, successful_buffer_job, user_with_membership_global, other_user, admin_user
    ):
        # all looks happen on the very same job in one run, so no database reset
        # in between can make the users see different things

        # the issuer sees the job
        client.force_login(user_with_membership_global)
        response = client.get("/processes/jobs/?f=json")
        assert [job["jobID"] for job in response.json()["jobs"]] == [str(successful_buffer_job.pk)]

        # jobs are neither public nor have object permissions, they belong to their issuer,
        # so the other user neither finds it in the list nor by its id
        client.force_login(other_user)
        response = client.get("/processes/jobs/?f=json")
        assert response.json()["jobs"] == []
        response = client.get(f"/processes/jobs/{successful_buffer_job.pk}/?f=json")
        assert response.status_code == 404
        assert response.json()["type"] == (
            "http://www.opengis.net/def/exceptions/ogcapi-processes-1/1.0/no-such-job"
        )

        # the anonymous user doesn't see it either
        client.logout()
        response = client.get("/processes/jobs/?f=json")
        assert response.json()["jobs"] == []

        # the superuser sees everything
        client.force_login(admin_user)
        response = client.get("/processes/jobs/?f=json")
        assert [job["jobID"] for job in response.json()["jobs"]] == [str(successful_buffer_job.pk)]


@pytest.mark.django_db
class TestJobStatus:
    def test_running_job_is_refreshed_from_the_worker(
        self, client, state_queue, running_buffer_job, user_with_membership_global
    ):
        state_queue.job_state = JobState(id="job", status=Status.RUNNING, progress=60)
        client.force_login(user_with_membership_global)

        response = client.get(f"/processes/jobs/{running_buffer_job.pk}/?f=json")

        assert response.json()["status"] == "running"
        assert response.json()["progress"] == 60
        running_buffer_job.refresh_from_db()
        assert running_buffer_job.progress == 60

    def test_finished_job_is_not_asked_for_anymore(
        self, client, state_queue, successful_buffer_job, user_with_membership_global
    ):
        # the worker forgot the job long ago, the job stays as it finished
        state_queue.job_state = None
        client.force_login(user_with_membership_global)

        response = client.get(f"/processes/jobs/{successful_buffer_job.pk}/?f=json")

        assert response.json()["status"] == "successful"

    def test_status_does_not_tell_the_request_on_the_wire(
        self, client, successful_buffer_job, user_with_membership_global
    ):
        client.force_login(user_with_membership_global)

        response = client.get(f"/processes/jobs/{successful_buffer_job.pk}/?f=json")

        assert set(response.json()) == {
            "links",
            "type",
            "jobID",
            "processID",
            "status",
            "created",
            "finished",
        }


@pytest.mark.django_db
class TestJobResults:
    def test_results_of_a_successful_job(
        self, client, successful_buffer_job, user_with_membership_global
    ):
        client.force_login(user_with_membership_global)

        response = client.get(f"/processes/jobs/{successful_buffer_job.pk}/results/?f=json")

        assert response.json() == {
            "OUTPUT": {
                "href": f"http://testserver/processes/jobs/{successful_buffer_job.pk}"
                "/results/OUTPUT/",
                "type": "application/geo+json",
            }
        }

    def test_results_of_a_running_job_are_not_ready(
        self, client, state_queue, running_buffer_job, user_with_membership_global
    ):
        state_queue.job_state = JobState(id="job", status=Status.RUNNING, progress=60)
        client.force_login(user_with_membership_global)

        response = client.get(f"/processes/jobs/{running_buffer_job.pk}/results/?f=json")

        assert response.status_code == 404
        assert response.json()["type"] == (
            "http://www.opengis.net/def/exceptions/ogcapi-processes-1/1.0/result-not-ready"
        )

    def test_results_of_a_failed_job(
        self, client, state_queue, running_buffer_job, user_with_membership_global
    ):
        # the worker failed the job meanwhile
        state_queue.job_state = JobState(
            id="job", status=Status.FAILURE, message="Could not load source layer for INPUT"
        )
        client.force_login(user_with_membership_global)

        response = client.get(f"/processes/jobs/{running_buffer_job.pk}/results/?f=json")

        assert response.status_code == 500
        assert response.json()["type"] == (
            "http://www.opengis.net/def/exceptions/ogcapi-processes-1/1.0/job-results-failed"
        )
        assert response.json()["detail"] == "Could not load source layer for INPUT"


@pytest.mark.django_db
class TestJobOutputDownload:
    def test_issuer_downloads_the_file(
        self, client, successful_buffer_job, user_with_membership_global
    ):
        client.force_login(user_with_membership_global)

        response = client.get(f"/processes/jobs/{successful_buffer_job.pk}/results/OUTPUT/")

        assert response.status_code == 200
        assert response.headers["Content-Type"] == "application/geo+json"
        assert response.headers["Content-Disposition"] == ('attachment; filename="OUTPUT.geojson"')
        assert b"".join(response.streaming_content) == b'{"type": "FeatureCollection"}'

    def test_other_user_is_denied(self, client, successful_buffer_job, other_user):
        client.force_login(other_user)

        response = client.get(f"/processes/jobs/{successful_buffer_job.pk}/results/OUTPUT/")

        # for the other user the job doesn't exist
        assert response.status_code == 404

    def test_unknown_output(self, client, successful_buffer_job, user_with_membership_global):
        client.force_login(user_with_membership_global)

        response = client.get(f"/processes/jobs/{successful_buffer_job.pk}/results/RESULT/")

        assert response.status_code == 404

    def test_file_removed_from_the_output_dir(
        self, client, successful_buffer_job, user_with_membership_global, process_output_dir
    ):
        (process_output_dir / "job" / "OUTPUT.geojson").unlink()
        client.force_login(user_with_membership_global)

        response = client.get(f"/processes/jobs/{successful_buffer_job.pk}/results/OUTPUT/")

        assert response.status_code == 404
