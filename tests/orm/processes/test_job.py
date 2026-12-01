from datetime import timedelta

import pytest
from django.core.management import CommandError, call_command
from django.db import OperationalError
from django.utils import timezone
from qgis_server_light.interface.dispatcher.common import JobState, Status
from qgis_server_light.interface.job.common.output import JobResult
from qgis_server_light.interface.job.process.output import Reference

from georama.processes.interface.ogc_api.processes.part1.v_100.main import StatusCode
from georama.processes.models import Job, Process


class TestJobApplyState:
    @pytest.mark.parametrize(
        "job_state, status, progress, finished",
        [
            (JobState(id="job", status=Status.QUEUED), StatusCode.ACCEPTED, None, False),
            (
                JobState(id="job", status=Status.RUNNING, progress=42),
                StatusCode.RUNNING,
                42,
                False,
            ),
            (
                JobState(id="job", status=Status.FAILURE, message="Distance is negative"),
                StatusCode.FAILED,
                None,
                True,
            ),
            # the worker canceled the job because somebody dismissed it
            (
                JobState(id="job", status=Status.DISMISSED, message="The job was dismissed."),
                StatusCode.DISMISSED,
                None,
                True,
            ),
        ],
    )
    def test_state_of_the_worker(self, job_state, status, progress, finished):
        job = Job(process=Process(algorithm_id="native:buffer"))

        job.apply_state(job_state)

        assert job.status == status
        assert job.progress == progress
        assert job.message == job_state.message
        assert (job.finished is not None) is finished

    def test_result_is_kept(self):
        job = Job(process=Process(algorithm_id="native:buffer"))

        job.apply_state(
            JobState(
                id="job",
                status=Status.SUCCESS,
                progress=100,
                result=JobResult(
                    id="job",
                    # the worker sends the process result as json in the job result
                    data=b'{"outputs": [{"id": "OUTPUT", "value": {"href": "job/OUTPUT.geojson",'
                    b' "type": "application/geo+json"}}], "log": "Buffering..."}',
                    content_type="application/json",
                ),
            )
        )

        assert job.status == StatusCode.SUCCESSFUL
        assert job.finished == job.updated
        assert job.reference("OUTPUT") == Reference(
            href="job/OUTPUT.geojson", type="application/geo+json"
        )
        assert job.process_result.log == "Buffering..."

    def test_job_forgotten_by_the_workers_failed(self):
        job = Job(process=Process(algorithm_id="native:buffer"))

        # the job hash expired in redis or redis was flushed
        job.apply_state(None)

        assert job.status == StatusCode.FAILED
        assert job.message == "The job is not known to the process-workers anymore."

    def test_finished_state_is_kept_from_the_first_time(self, monkeypatch):
        job = Job(process=Process(algorithm_id="native:buffer"))
        first_poll = timezone.now()
        second_poll = first_poll + timedelta(minutes=5)

        # the first poll finds the job failed, this is when it finished
        monkeypatch.setattr(timezone, "now", lambda: first_poll)
        job.apply_state(JobState(id="job", status=Status.FAILURE, message="Distance is negative"))

        # a later poll reads the very same final state from redis again
        monkeypatch.setattr(timezone, "now", lambda: second_poll)
        job.apply_state(JobState(id="job", status=Status.FAILURE, message="Distance is negative"))

        # the job was updated, but it still finished at the first poll
        assert job.finished == first_poll
        assert job.updated == second_poll


class TestJobDismiss:
    def test_running_job(self):
        job = Job(process=Process(algorithm_id="native:buffer"), status="running", progress=40)

        job.dismiss()

        assert job.status == StatusCode.DISMISSED
        assert job.message == "The job was dismissed."
        # it ends now, the worker stops it a moment later
        assert job.finished == job.updated

    def test_successful_job_drops_its_result(self):
        finished = timezone.now() - timedelta(hours=1)
        job = Job(
            process=Process(algorithm_id="native:buffer"),
            status="successful",
            finished=finished,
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

        job.dismiss()

        assert job.status == StatusCode.DISMISSED
        # a dismissed job offers nothing to download anymore
        assert job.job_result is None
        assert job.reference("OUTPUT") is None
        # but it finished when it finished, an hour ago
        assert job.finished == finished


@pytest.mark.django_db
class TestJobManagerUnfinished:
    def test_queued_and_running_jobs_of_the_issuer(
        self, buffer_process, user_with_membership_global, admin_user
    ):
        now = timezone.now()
        # the user has a queued and a running job
        queued_job = Job.objects.create(
            created_by=user_with_membership_global,
            created_at=now,
            expires=now + timedelta(days=1),
            process=buffer_process,
            job_parameters={"inputs": {}, "outputs": {}},
            status="accepted",
        )
        running_job = Job.objects.create(
            created_by=user_with_membership_global,
            created_at=now,
            expires=now + timedelta(days=1),
            process=buffer_process,
            job_parameters={"inputs": {}, "outputs": {}},
            status="running",
        )
        # a finished one doesn't occupy a worker
        Job.objects.create(
            created_by=user_with_membership_global,
            created_at=now,
            expires=now + timedelta(days=1),
            process=buffer_process,
            job_parameters={"inputs": {}, "outputs": {}},
            status="successful",
        )
        # an expired one is gone for the workers as well, only the housekeeping is late
        Job.objects.create(
            created_by=user_with_membership_global,
            created_at=now - timedelta(days=2),
            expires=now - timedelta(days=1),
            process=buffer_process,
            job_parameters={"inputs": {}, "outputs": {}},
            status="running",
        )
        # the jobs of somebody else and of anonymous executions are theirs
        Job.objects.create(
            created_by=admin_user,
            created_at=now,
            expires=now + timedelta(days=1),
            process=buffer_process,
            job_parameters={"inputs": {}, "outputs": {}},
            status="running",
        )
        anonymous_job = Job.objects.create(
            created_by=None,
            created_at=now,
            expires=now + timedelta(days=1),
            process=buffer_process,
            job_parameters={"inputs": {}, "outputs": {}},
            status="running",
        )

        assert set(Job.objects.unfinished(user_with_membership_global)) == {
            queued_job,
            running_job,
        }
        # all anonymous executions count as one issuer
        assert list(Job.objects.unfinished(None)) == [anonymous_job]


class TestJobReferencePath:
    def test_file_in_the_output_dir(self, process_output_dir):
        assert Job.reference_path(
            Reference(href="job/OUTPUT.geojson", type="application/geo+json")
        ) == (process_output_dir / "job" / "OUTPUT.geojson")

    def test_file_outside_the_output_dir_is_never_served(self, process_output_dir):
        # the worker should never tell such a path, still Georama doesn't trust it
        assert Job.reference_path(Reference(href="../../etc/passwd", type="text/plain")) is None


class TestJobInputValues:
    def test_layer_is_shown_by_the_title_of_its_process_input(self):
        job = Job(
            process=Process(algorithm_id="native:buffer"),
            job_parameters={"inputs": {"INPUT": "6f1c0f3e", "DISTANCE": 10.0}},
            # on execution Georama sent the title of the process input as layer name to QSL
            qsl_job_parameters={
                "process_id": "native:buffer",
                "inputs": [
                    {"id": "INPUT", "value": [{"id": "6f1c0f3e", "name": "rivers"}]},
                    {"id": "DISTANCE", "value": [10.0]},
                ],
                "outputs": [],
            },
        )

        # the layer is shown by the title it had when the job was executed, the distance
        # is no layer and stays as it is
        assert job.input_values == {"INPUT": ["rivers"], "DISTANCE": [10.0]}


@pytest.mark.django_db
class TestJobDeletion:
    def test_output_dir_is_removed(
        self,
        buffer_process,
        user_with_membership_global,
        process_output_dir,
        django_capture_on_commit_callbacks,
    ):
        now = timezone.now()
        job = Job.objects.create(
            created_by=user_with_membership_global,
            created_at=now,
            expires=now + timedelta(days=1),
            process=buffer_process,
            job_parameters={"inputs": {}, "outputs": {}},
        )
        # the worker wrote a file for the job, the dir is taken before the job forgets
        # its id on deletion
        output_dir = job.output_dir
        output_dir.mkdir()
        (output_dir / "OUTPUT.geojson").write_text("{}")

        with django_capture_on_commit_callbacks(execute=True):
            job.delete()

        assert not output_dir.exists()

    def test_rolled_back_deletion_keeps_the_output_dir(
        self,
        buffer_process,
        user_with_membership_global,
        process_output_dir,
        django_capture_on_commit_callbacks,
    ):
        now = timezone.now()
        job = Job.objects.create(
            created_by=user_with_membership_global,
            created_at=now,
            expires=now + timedelta(days=1),
            process=buffer_process,
            job_parameters={"inputs": {}, "outputs": {}},
        )
        output_dir = job.output_dir
        output_dir.mkdir()

        # nothing is committed, so the callback which removes the dir is not run
        with django_capture_on_commit_callbacks(execute=False):
            job.delete()

        assert output_dir.exists()


@pytest.mark.django_db
class TestDeleteExpiredJobs:
    def test_only_expired_jobs_are_deleted(
        self, buffer_process, user_with_membership_global, process_output_dir, capsys
    ):
        now = timezone.now()
        # a job from the day before yesterday, it expired yesterday
        expired_job = Job.objects.create(
            created_by=user_with_membership_global,
            created_at=now - timedelta(days=2),
            expires=now - timedelta(days=1),
            process=buffer_process,
            job_parameters={"inputs": {}, "outputs": {}},
        )
        # a job from just now, it expires tomorrow
        fresh_job = Job.objects.create(
            created_by=user_with_membership_global,
            created_at=now,
            expires=now + timedelta(days=1),
            process=buffer_process,
            job_parameters={"inputs": {}, "outputs": {}},
        )

        # the housekeeping runs this command regularly
        call_command("delete_expired_jobs")

        # it tells how many jobs it deleted, only the expired one counts
        assert "Deleted 1 expired jobs" in capsys.readouterr().out
        # the expired job is gone, the fresh one is still there for its client
        assert not Job.objects.filter(pk=expired_job.pk).exists()
        assert Job.objects.filter(pk=fresh_job.pk).exists()

    def test_missing_database_is_a_clean_error(self, monkeypatch):
        # the housekeeping container may start before the database is up or migrated
        def expired():
            raise OperationalError('connection to server at "db" failed')

        monkeypatch.setattr(Job.objects, "expired", expired)

        with pytest.raises(CommandError, match="Database not reachable or not migrated"):
            call_command("delete_expired_jobs")
