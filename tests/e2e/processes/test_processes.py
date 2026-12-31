from dataclasses import replace

import pytest
from flytower.interface.job.process.description import ProcessDescriptions
from guardian.shortcuts import assign_perm

from georama.processes.models import Process


@pytest.mark.django_db
class TestProcessList:
    def test_served_process_is_listed(
        self, client, state_queue, buffer_process, buffer_process_description
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )

        response = client.get("/processes/processes?f=json")

        assert response.status_code == 200
        assert response.json()["processes"] == [
            {
                "links": [
                    {
                        "href": f"http://testserver/processes/processes/{buffer_process.algorithm_id}",
                        "rel": "self",
                        "type": "application/json",
                        "hreflang": "en",
                        "title": "Process description",
                    },
                    {
                        "href": f"http://testserver/processes/processes/{buffer_process.algorithm_id}/execution",
                        "rel": "execution",
                        "type": "application/json",
                        "hreflang": "en",
                        "title": "Process execution",
                    },
                ],
                "id": "native:buffer",
                "title": "Buffer",
                "version": "1.0.0",
                "jobControlOptions": ["sync-execute", "async-execute"],
                "outputTransmission": ["value"],
            }
        ]

    def test_process_no_worker_serves_is_not_listed(self, client, state_queue, buffer_process):
        # the process is published, but no process-worker is alive which serves it
        state_queue.process_descriptions = ProcessDescriptions()

        response = client.get("/processes/processes?f=json")

        assert response.status_code == 200
        assert response.json()["processes"] == []

    def test_published_process_turned_internal_is_not_listed(
        self, client, state_queue, buffer_process, buffer_process_description
    ):
        # the buffer is published and served, so it is listed
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )
        response = client.get("/processes/processes?f=json")
        assert [process["id"] for process in response.json()["processes"]] == ["native:buffer"]

        # the deployment moved the very same buffer onto the internal allowlist
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[replace(buffer_process_description, internal=True)]
        )
        response = client.get("/processes/processes?f=json")
        assert response.json()["processes"] == []

    def test_non_public_process_is_listed_for_permitted_user_only(
        self, client, state_queue, buffer_process_description, user_with_membership_global
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )
        process = Process.objects.create(algorithm_id="native:buffer", public=False)

        # anonymous doesn't see it
        response = client.get("/processes/processes?f=json")
        assert response.json()["processes"] == []

        # the user may execute it once permitted
        assign_perm("execute_process", user_with_membership_global, process)
        client.force_login(user_with_membership_global)
        response = client.get("/processes/processes?f=json")
        assert [process["id"] for process in response.json()["processes"]] == ["native:buffer"]


@pytest.mark.django_db
class TestProcessDetail:
    def test_layer_input_offers_permitted_fitting_process_inputs(
        self,
        client,
        state_queue,
        buffer_process,
        buffer_process_description,
        rivers_process_input,
        dem_process_input,
        lakes_process_input_non_public,
        user_with_membership_global,
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )

        # anonymous may use the rivers, the dem is no vector and the lakes are not public
        response = client.get(f"/processes/processes/{buffer_process.algorithm_id}?f=json")
        assert response.status_code == 200
        input_layer = response.json()["inputs"]["INPUT"]
        assert [option["enum"] for option in input_layer["schema"]["oneOf"]] == [
            [str(rivers_process_input.id)]
        ]

        # the user permitted on the lakes is offered them as well
        assign_perm(
            "use_as_process_input", user_with_membership_global, lakes_process_input_non_public
        )
        client.force_login(user_with_membership_global)
        response = client.get(f"/processes/processes/{buffer_process.algorithm_id}?f=json")
        input_layer = response.json()["inputs"]["INPUT"]
        assert sorted(option["enum"][0] for option in input_layer["schema"]["oneOf"]) == sorted(
            [str(rivers_process_input.id), str(lakes_process_input_non_public.id)]
        )

    def test_marker_of_flytower_is_not_shown(
        self, client, state_queue, buffer_process, buffer_process_description
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )

        response = client.get(f"/processes/processes/{buffer_process.algorithm_id}?f=json")

        # the layer marker and format are Flytower's knowledge, a client only chooses among
        # process inputs
        assert "x-flytower-layer" not in response.text
        assert "flytower-layer" not in response.text

    def test_inputs_and_outputs_are_maps_by_id(
        self, client, state_queue, buffer_process, buffer_process_description
    ):
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )

        response = client.get(f"/processes/processes/{buffer_process.algorithm_id}?f=json")

        assert list(response.json()["inputs"]) == [
            "INPUT",
            "DISTANCE",
            "SEGMENTS",
            "END_CAP_STYLE",
            "DISSOLVE",
        ]
        assert list(response.json()["outputs"]) == ["OUTPUT"]

    def test_published_process_turned_internal_does_not_exist(
        self, client, state_queue, buffer_process, buffer_process_description
    ):
        # the buffer is published and served, so it is described
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description]
        )
        response = client.get(f"/processes/processes/{buffer_process.algorithm_id}?f=json")
        assert response.status_code == 200

        # the deployment moved the very same buffer onto the internal allowlist
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[replace(buffer_process_description, internal=True)]
        )
        response = client.get(f"/processes/processes/{buffer_process.algorithm_id}?f=json")

        # OGC API - Processes answers with its exception document
        assert response.status_code == 404
        assert response.json() == {
            "type": "http://www.opengis.net/def/exceptions/ogcapi-processes-1/1.0/no-such-process",
            "title": "The process does not exist.",
            "status": 404,
            "detail": "No Process matches the given query.",
        }
