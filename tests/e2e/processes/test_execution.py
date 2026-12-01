import pytest
from qgis_server_light.interface.dispatcher.common import JobState, Status
from qgis_server_light.interface.job.common.input import ExecutionMode
from qgis_server_light.interface.job.common.output import JobResult
from qgis_server_light.interface.job.process.description import ProcessDescriptions

from georama.processes.models import Job, Process


@pytest.mark.django_db
class TestExecution:
    def test_sync_execution_answers_with_the_results(
        self,
        client,
        state_queue,
        buffer_process,
        buffer_process_description,
        rivers_process_input,
        user_with_membership_global,
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )
        # the worker finishes the job while Georama waits for it
        state_queue.job_state = JobState(
            id="job",
            status=Status.SUCCESS,
            progress=100,
            result=JobResult(
                id="job",
                data=b'{"outputs": [{"id": "OUTPUT", "value": {"href": "job/OUTPUT.geojson",'
                b' "type": "application/geo+json"}}], "log": ""}',
                content_type="application/json",
            ),
        )
        client.force_login(user_with_membership_global)

        response = client.post(
            f"/processes/processes/{buffer_process.algorithm_id}/execution?f=json",
            {"inputs": {"INPUT": str(rivers_process_input.id), "DISTANCE": 10}},
            content_type="application/json",
        )

        job = Job.objects.get()
        assert response.status_code == 200
        assert response.json() == {
            "OUTPUT": {
                "href": f"http://testserver/processes/jobs/{job.pk}/results/OUTPUT",
                "type": "application/geo+json",
            }
        }
        # the job went to the worker as sync job, with the layer resolved
        ((job_id, job_parameter, execution_mode),) = state_queue.submitted
        assert job_id == str(job.pk)
        assert execution_mode == ExecutionMode.SYNC
        assert [layer.name for layer in job_parameter.inputs[0].value] == ["rivers"]

    def test_anonymous_execution_of_a_public_process(
        self, client, state_queue, buffer_process, buffer_process_description, rivers_process_input
    ):
        # the buffer and the rivers are public, nobody is logged in
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )

        response = client.post(
            f"/processes/processes/{buffer_process.algorithm_id}/execution?f=json",
            {"inputs": {"INPUT": str(rivers_process_input.id), "DISTANCE": 10}},
            content_type="application/json",
            headers={"Prefer": "respond-async"},
        )

        # the job has no issuer, the client follows it with the id from the answer
        job = Job.objects.get()
        assert response.status_code == 201
        assert job.created_by is None
        assert response.headers["Location"] == f"http://testserver/processes/jobs/{job.pk}"

    def test_job_keeps_the_request_without_credentials(
        self,
        client,
        state_queue,
        buffer_process,
        buffer_process_description,
        rivers_process_input,
        user_with_membership_global,
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )
        client.force_login(user_with_membership_global)

        client.post(
            f"/processes/processes/{buffer_process.algorithm_id}/execution?f=json",
            {"inputs": {"INPUT": str(rivers_process_input.id), "DISTANCE": 10}},
            content_type="application/json",
            headers={"Prefer": "respond-async"},
        )

        job = Job.objects.get()
        # the request of the client as it was validated
        assert job.job_parameters == {
            "inputs": {"INPUT": str(rivers_process_input.id), "DISTANCE": 10.0},
            "outputs": {},
        }
        # the request on the wire for debugging, the source of the layer may hold a
        # password and is never stored
        input_layer, distance = job.qsl_job_parameters["inputs"]
        assert input_layer["value"][0]["source"] == "**REDACTED**"
        assert input_layer["value"][0]["name"] == "rivers"
        assert distance == {"id": "DISTANCE", "value": [10.0]}
        # the worker still gets the source
        ((_, job_parameter, _),) = state_queue.submitted
        assert job_parameter.inputs[0].value[0].source != "**REDACTED**"

    def test_async_execution_answers_with_the_status(
        self,
        client,
        state_queue,
        buffer_process,
        buffer_process_description,
        rivers_process_input,
        user_with_membership_global,
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )
        client.force_login(user_with_membership_global)

        response = client.post(
            f"/processes/processes/{buffer_process.algorithm_id}/execution?f=json",
            {"inputs": {"INPUT": str(rivers_process_input.id), "DISTANCE": 10}},
            content_type="application/json",
            headers={"Prefer": "respond-async"},
        )

        job = Job.objects.get()
        assert response.status_code == 201
        assert response.headers["Location"] == f"http://testserver/processes/jobs/{job.pk}"
        assert response.headers["Preference-Applied"] == "respond-async"
        assert response.json()["status"] == "accepted"
        assert response.json()["jobID"] == str(job.pk)
        ((_, _, execution_mode),) = state_queue.submitted
        assert execution_mode == ExecutionMode.ASYNC

    def test_sync_execution_which_does_not_finish_in_time(
        self,
        client,
        state_queue,
        buffer_process,
        buffer_process_description,
        rivers_process_input,
        user_with_membership_global,
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )
        # the state_queue fixture replaced the waiting on the worker, it does not wait
        # for PROCESSES_SYNC_EXECUTE_TIMEOUT but returns this state immediately. So the
        # view sees what it would see when the timeout ran out while the worker was
        # still running the job
        state_queue.job_state = JobState(id="job", status=Status.RUNNING, progress=30)
        client.force_login(user_with_membership_global)

        response = client.post(
            f"/processes/processes/{buffer_process.algorithm_id}/execution?f=json",
            {"inputs": {"INPUT": str(rivers_process_input.id), "DISTANCE": 10}},
            content_type="application/json",
        )

        # the client continues as if it asked for async
        job = Job.objects.get()
        assert response.status_code == 201
        assert response.headers["Location"] == f"http://testserver/processes/jobs/{job.pk}"
        assert "Preference-Applied" not in response.headers
        assert response.json()["status"] == "running"
        assert response.json()["progress"] == 30
        assert state_queue.submitted[0][2] == ExecutionMode.SYNC

    def test_sync_execution_which_fails(
        self,
        client,
        state_queue,
        buffer_process,
        buffer_process_description,
        rivers_process_input,
        user_with_membership_global,
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )
        state_queue.job_state = JobState(
            id="job", status=Status.FAILURE, message="Could not load source layer for INPUT"
        )
        client.force_login(user_with_membership_global)

        response = client.post(
            f"/processes/processes/{buffer_process.algorithm_id}/execution?f=json",
            {"inputs": {"INPUT": str(rivers_process_input.id), "DISTANCE": 10}},
            content_type="application/json",
        )

        assert response.status_code == 500
        assert response.json() == {
            "type": "http://www.opengis.net/def/exceptions/ogcapi-processes-1/1.0/job-results-failed",
            "title": "The job did not succeed, it has no results.",
            "status": 500,
            "detail": "Could not load source layer for INPUT",
        }
        assert Job.objects.get().status == "failed"

    def test_multiple_layers(
        self,
        client,
        state_queue,
        merge_process_description,
        rivers_process_input,
        places_process_input,
        user_with_membership_global,
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[merge_process_description]
        )
        process = Process.objects.create(algorithm_id="native:mergevectorlayers", public=True)
        client.force_login(user_with_membership_global)

        client.post(
            f"/processes/processes/{process.algorithm_id}/execution?f=json",
            {"inputs": {"LAYERS": [str(rivers_process_input.id), str(places_process_input.id)]}},
            content_type="application/json",
            headers={"Prefer": "respond-async"},
        )

        # both layers are values of the one input
        ((_, job_parameter, _),) = state_queue.submitted
        (layers,) = job_parameter.inputs
        assert layers.id == "LAYERS"
        assert [layer.name for layer in layers.value] == ["rivers", "places"]

    @pytest.mark.parametrize(
        "process_input_fixture,distance,invalid_input,error",
        [
            # the user may use the rivers but forgot the distance
            pytest.param(
                "rivers_process_input",
                {},
                "DISTANCE",
                "This field is required.",
                id="distance missing",
            ),
            # the request is complete, but the lakes are not public and the user has no
            # permission on them, so they are not even offered as a valid choice
            pytest.param(
                "lakes_process_input_non_public",
                {"DISTANCE": 10},
                "INPUT",
                '"{id}" is not a valid choice.',
                id="input not permitted",
            ),
        ],
    )
    def test_invalid_request_is_answered_with_the_errors(
        self,
        request,
        client,
        state_queue,
        buffer_process,
        buffer_process_description,
        user_with_membership_global,
        process_input_fixture,
        distance,
        invalid_input,
        error,
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )
        process_input = request.getfixturevalue(process_input_fixture)
        client.force_login(user_with_membership_global)

        response = client.post(
            f"/processes/processes/{buffer_process.algorithm_id}/execution?f=json",
            {"inputs": {"INPUT": str(process_input.id), **distance}},
            content_type="application/json",
        )

        # only the one invalid input is reported
        assert response.status_code == 400
        assert response.json() == {
            "type": "about:blank",
            "title": "Bad Request",
            "status": 400,
            "detail": "The execute request is invalid.",
            "errors": {"inputs": {invalid_input: [error.format(id=process_input.id)]}},
        }
        # no job was created and none submitted
        assert not Job.objects.exists()
        assert state_queue.submitted == []

    def test_execution_page_is_html_only(
        self,
        client,
        state_queue,
        buffer_process,
        buffer_process_description,
        user_with_membership_global,
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )
        client.force_login(user_with_membership_global)

        response = client.get(
            f"/processes/processes/{buffer_process.algorithm_id}/execution?f=json"
        )

        assert response.status_code == 406


@pytest.mark.django_db
class TestExecutionPage:
    def test_form_offers_inputs_and_output_formats(
        self,
        client,
        state_queue,
        buffer_process,
        buffer_process_description,
        rivers_process_input,
        user_with_membership_global,
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )
        client.force_login(user_with_membership_global)

        response = client.get(
            f"/processes/processes/{buffer_process.algorithm_id}/execution?f=html"
        )

        assert response.status_code == 200
        # the fields are named by their place in the execute request
        assert 'name="inputs.INPUT"' in response.text
        assert f'value="{rivers_process_input.id}"' in response.text
        assert 'name="inputs.DISTANCE"' in response.text
        assert 'name="outputs.OUTPUT.format.mediaType"' in response.text

    def test_posted_form_creates_the_job(
        self,
        client,
        state_queue,
        buffer_process,
        buffer_process_description,
        rivers_process_input,
        user_with_membership_global,
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )
        client.force_login(user_with_membership_global)

        response = client.post(
            f"/processes/processes/{buffer_process.algorithm_id}/execution?f=html",
            {
                "inputs.INPUT": str(rivers_process_input.id),
                "inputs.DISTANCE": "10",
                "inputs.SEGMENTS": "",
                "inputs.END_CAP_STYLE": "1",
                "outputs.OUTPUT.format.mediaType": "application/geopackage+sqlite3",
            },
        )

        # the browser follows to the job page, the job runs async
        job = Job.objects.get()
        assert response.status_code == 302
        assert response.headers["Location"] == f"/processes/jobs/{job.pk}"
        ((_, _, execution_mode),) = state_queue.submitted
        assert execution_mode == ExecutionMode.ASYNC
        # an empty field is left to QGIS, an unchecked box is false
        assert job.job_parameters == {
            "inputs": {
                "INPUT": str(rivers_process_input.id),
                "DISTANCE": 10.0,
                "END_CAP_STYLE": 1,
                "DISSOLVE": False,
            },
            "outputs": {"OUTPUT": {"format": {"mediaType": "application/geopackage+sqlite3"}}},
        }

    def test_invalid_form_is_shown_with_the_errors(
        self,
        client,
        state_queue,
        buffer_process,
        buffer_process_description,
        rivers_process_input,
        user_with_membership_global,
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )
        client.force_login(user_with_membership_global)

        response = client.post(
            f"/processes/processes/{buffer_process.algorithm_id}/execution?f=html",
            {"inputs.INPUT": str(rivers_process_input.id), "inputs.DISTANCE": "far"},
        )

        # the page comes back with the error next to the field, nothing was executed
        assert response.status_code == 400
        assert "A valid number is required." in response.text
        assert not Job.objects.exists()
