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


@pytest.fixture
def anonymous_running_buffer_job(buffer_process):
    """A buffer job of an anonymous execution the worker is still running."""
    now = timezone.now()
    job = Job.objects.create(
        created_by=None,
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
        response = client.get("/processes/jobs?f=json")
        assert [job["jobID"] for job in response.json()["jobs"]] == [str(successful_buffer_job.pk)]

        # jobs are neither public nor have object permissions, they belong to their issuer,
        # so the other user neither finds it in the list nor by its id
        client.force_login(other_user)
        response = client.get("/processes/jobs?f=json")
        assert response.json()["jobs"] == []
        response = client.get(f"/processes/jobs/{successful_buffer_job.pk}?f=json")
        assert response.status_code == 404
        assert response.json()["type"] == (
            "http://www.opengis.net/def/exceptions/ogcapi-processes-1/1.0/no-such-job"
        )

        # the anonymous user doesn't see it either
        client.logout()
        response = client.get("/processes/jobs?f=json")
        assert response.json()["jobs"] == []

        # the superuser sees everything
        client.force_login(admin_user)
        response = client.get("/processes/jobs?f=json")
        assert [job["jobID"] for job in response.json()["jobs"]] == [str(successful_buffer_job.pk)]

    def test_anonymous_job_is_reached_by_its_id_only(
        self, client, state_queue, anonymous_running_buffer_job, other_user
    ):
        state_queue.job_state = JobState(id="job", status=Status.RUNNING)

        # the anonymous client follows its job by the id it got with the execution
        response = client.get(f"/processes/jobs/{anonymous_running_buffer_job.pk}?f=json")
        assert response.status_code == 200
        # but nobody lists jobs without issuer, the id is the only key to them
        response = client.get("/processes/jobs?f=json")
        assert response.json()["jobs"] == []

        # whoever knows the id reaches the job, logged in or not
        client.force_login(other_user)
        response = client.get(f"/processes/jobs/{anonymous_running_buffer_job.pk}?f=json")
        assert response.status_code == 200
        response = client.get("/processes/jobs?f=json")
        assert response.json()["jobs"] == []


@pytest.mark.django_db
class TestJobStatus:
    def test_running_job_is_refreshed_from_the_worker(
        self, client, state_queue, running_buffer_job, user_with_membership_global
    ):
        state_queue.job_state = JobState(id="job", status=Status.RUNNING, progress=60)
        client.force_login(user_with_membership_global)

        response = client.get(f"/processes/jobs/{running_buffer_job.pk}?f=json")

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

        response = client.get(f"/processes/jobs/{successful_buffer_job.pk}?f=json")

        assert response.json()["status"] == "successful"

    def test_status_does_not_tell_the_request_on_the_wire(
        self, client, successful_buffer_job, user_with_membership_global
    ):
        client.force_login(user_with_membership_global)

        response = client.get(f"/processes/jobs/{successful_buffer_job.pk}?f=json")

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

        response = client.get(f"/processes/jobs/{successful_buffer_job.pk}/results?f=json")

        assert response.json() == {
            "OUTPUT": {
                "href": f"http://testserver/processes/jobs/{successful_buffer_job.pk}"
                "/results/OUTPUT",
                "type": "application/geo+json",
            }
        }

    def test_results_of_a_running_job_are_not_ready(
        self, client, state_queue, running_buffer_job, user_with_membership_global
    ):
        state_queue.job_state = JobState(id="job", status=Status.RUNNING, progress=60)
        client.force_login(user_with_membership_global)

        response = client.get(f"/processes/jobs/{running_buffer_job.pk}/results?f=json")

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

        response = client.get(f"/processes/jobs/{running_buffer_job.pk}/results?f=json")

        assert response.status_code == 500
        assert response.json()["type"] == (
            "http://www.opengis.net/def/exceptions/ogcapi-processes-1/1.0/job-results-failed"
        )
        assert response.json()["detail"] == "Could not load source layer for INPUT"

    def test_results_of_a_dismissed_job_are_gone(
        self, client, successful_buffer_job, user_with_membership_global
    ):
        # the issuer dismissed the job after it succeeded, its results went with it
        client.force_login(user_with_membership_global)
        client.delete(f"/processes/jobs/{successful_buffer_job.pk}?f=json")

        response = client.get(f"/processes/jobs/{successful_buffer_job.pk}/results?f=json")

        # nothing failed, so no 500, the results are as unknown as the ones of a job which
        # never existed
        assert response.status_code == 404
        assert response.json()["type"] == (
            "http://www.opengis.net/def/exceptions/ogcapi-processes-1/1.0/no-such-job"
        )
        assert response.json()["detail"] == "The job was dismissed."


@pytest.mark.django_db
class TestJobOutputDownload:
    def test_issuer_downloads_the_file(
        self, client, successful_buffer_job, user_with_membership_global
    ):
        client.force_login(user_with_membership_global)

        response = client.get(f"/processes/jobs/{successful_buffer_job.pk}/results/OUTPUT")

        assert response.status_code == 200
        assert response.headers["Content-Type"] == "application/geo+json"
        assert response.headers["Content-Disposition"] == ('attachment; filename="OUTPUT.geojson"')
        assert b"".join(response.streaming_content) == b'{"type": "FeatureCollection"}'

    def test_other_user_is_denied(self, client, successful_buffer_job, other_user):
        client.force_login(other_user)

        response = client.get(f"/processes/jobs/{successful_buffer_job.pk}/results/OUTPUT")

        # for the other user the job doesn't exist
        assert response.status_code == 404

    def test_unknown_output(self, client, successful_buffer_job, user_with_membership_global):
        client.force_login(user_with_membership_global)

        response = client.get(f"/processes/jobs/{successful_buffer_job.pk}/results/RESULT")

        assert response.status_code == 404

    def test_file_removed_from_the_output_dir(
        self, client, successful_buffer_job, user_with_membership_global, process_output_dir
    ):
        (process_output_dir / "job" / "OUTPUT.geojson").unlink()
        client.force_login(user_with_membership_global)

        response = client.get(f"/processes/jobs/{successful_buffer_job.pk}/results/OUTPUT")

        assert response.status_code == 404


@pytest.mark.django_db
class TestJobDismissal:
    def test_anonymous_job_is_dismissed_by_whoever_knows_its_id(
        self, client, state_queue, anonymous_running_buffer_job
    ):
        # the worker is still busy with the job
        state_queue.job_state = JobState(id="job", status=Status.RUNNING)

        response = client.delete(f"/processes/jobs/{anonymous_running_buffer_job.pk}?f=json")

        # the answer is the status of the job, dismissed right away
        assert response.status_code == 200
        assert response.json()["status"] == "dismissed"
        assert response.json()["message"] == "The job was dismissed."
        # the worker was asked to stop it
        assert state_queue.dismissed == [str(anonymous_running_buffer_job.pk)]
        # the record doesn't wait for the worker and is not refreshed from it anymore
        response = client.get(f"/processes/jobs/{anonymous_running_buffer_job.pk}?f=json")
        assert response.json()["status"] == "dismissed"

    @pytest.mark.parametrize(
        "dismisser_fixture, status_code",
        [
            # the issuer and the superuser may, like they may look at the job
            ("user_with_membership_global", 200),
            ("admin_user", 200),
            # anybody else doesn't even find the job
            ("other_user", 404),
            (None, 404),
        ],
        ids=["issuer", "superuser", "other user", "anonymous"],
    )
    def test_job_of_a_user_is_dismissed_by_issuer_and_superuser_only(
        self, request, client, state_queue, running_buffer_job, dismisser_fixture, status_code
    ):
        state_queue.job_state = JobState(id="job", status=Status.RUNNING)
        if dismisser_fixture is not None:
            client.force_login(request.getfixturevalue(dismisser_fixture))

        response = client.delete(f"/processes/jobs/{running_buffer_job.pk}?f=json")

        assert response.status_code == status_code

    def test_running_job_keeps_its_dir_for_the_worker(
        self,
        client,
        state_queue,
        anonymous_running_buffer_job,
        process_output_dir,
        django_capture_on_commit_callbacks,
    ):
        state_queue.job_state = JobState(id="job", status=Status.RUNNING)
        # the worker writes into the dir of the job right now
        anonymous_running_buffer_job.output_dir.mkdir()

        with django_capture_on_commit_callbacks(execute=True):
            client.delete(f"/processes/jobs/{anonymous_running_buffer_job.pk}?f=json")

        # pulling the dir away would make the algorithm fail on writing, the worker
        # removes it itself once it stopped the job
        assert anonymous_running_buffer_job.output_dir.exists()

    def test_finished_job_loses_its_results_and_files(
        self,
        client,
        state_queue,
        successful_buffer_job,
        user_with_membership_global,
        django_capture_on_commit_callbacks,
    ):
        # the worker wrote the files of the job into the dir named by its id
        successful_buffer_job.output_dir.mkdir()
        (successful_buffer_job.output_dir / "OUTPUT.geojson").write_text("{}")
        client.force_login(user_with_membership_global)

        with django_capture_on_commit_callbacks(execute=True):
            response = client.delete(f"/processes/jobs/{successful_buffer_job.pk}?f=json")

        assert response.json()["status"] == "dismissed"
        # the worker is done with the job, there is nothing to stop
        assert state_queue.dismissed == []
        # the results are gone, the files as well
        response = client.get(f"/processes/jobs/{successful_buffer_job.pk}/results/OUTPUT")
        assert response.status_code == 404
        assert not successful_buffer_job.output_dir.exists()

    def test_dismissing_twice_asks_the_worker_once(
        self, client, state_queue, anonymous_running_buffer_job
    ):
        state_queue.job_state = JobState(id="job", status=Status.RUNNING)

        # a client which didn't get the first answer tries again
        client.delete(f"/processes/jobs/{anonymous_running_buffer_job.pk}?f=json")
        response = client.delete(f"/processes/jobs/{anonymous_running_buffer_job.pk}?f=json")

        assert response.status_code == 200
        assert response.json()["status"] == "dismissed"
        assert state_queue.dismissed == [str(anonymous_running_buffer_job.pk)]

    @pytest.mark.parametrize(
        "status, button",
        [
            # a job still at work can be stopped
            ("running", "Stop"),
            ("accepted", "Stop"),
            # a finished one can still get rid of its results
            ("successful", "Dismiss"),
            ("failed", "Dismiss"),
        ],
    )
    def test_job_page_offers_the_button(
        self, client, state_queue, anonymous_running_buffer_job, status, button
    ):
        anonymous_running_buffer_job.status = status
        anonymous_running_buffer_job.save()
        state_queue.job_state = JobState(id="job", status=Status.RUNNING)

        response = client.get(f"/processes/jobs/{anonymous_running_buffer_job.pk}?f=html")

        assert 'hx-delete="/processes/jobs/' in response.content.decode()
        assert f"</i> {button}" in response.content.decode()

    def test_job_page_swaps_in_the_dismissed_job(
        self, client, state_queue, anonymous_running_buffer_job
    ):
        state_queue.job_state = JobState(id="job", status=Status.RUNNING)

        # the button of the page sends the DELETE with htmx, which asks for HTML
        response = client.delete(
            f"/processes/jobs/{anonymous_running_buffer_job.pk}",
            headers={"Accept": "text/html", "HX-Request": "true"},
        )

        # the page of the dismissed job comes back, htmx swaps its state in
        assert response.status_code == 200
        content = response.content.decode()
        assert 'id="job-state"' in content
        assert ">dismissed</span>" in content
        # a dismissed job offers nothing to stop or dismiss anymore
        assert "hx-delete" not in content
