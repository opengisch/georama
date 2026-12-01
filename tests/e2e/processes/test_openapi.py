import pytest
from drf_spectacular.validation import validate_schema
from guardian.shortcuts import assign_perm
from qgis_server_light.interface.job.process.description import ProcessDescriptions

from georama.processes.models import Process


@pytest.fixture
def served_buffer(state_queue, buffer_process_description):
    """A process-worker is alive which serves the buffer."""
    state_queue.process_descriptions = ProcessDescriptions(processes=[buffer_process_description])
    yield state_queue


@pytest.mark.django_db
class TestLanding:
    def test_links_the_api_definition_and_its_documentation(self, client):
        response = client.get("/processes?f=json")

        links = response.json()["links"]
        # a client finds the OpenAPI document by its relation, not by a fixed path
        assert {
            "href": "http://testserver/processes/schema?f=json",
            "rel": "service-desc",
            "type": "application/vnd.oai.openapi+json;version=3.0",
            "hreflang": "en",
            "title": "The API definition as OpenAPI",
        } in links
        # a human gets two ways to read it
        assert {
            "href": "http://testserver/processes/schema/swagger",
            "rel": "service-doc",
            "type": "text/html",
            "hreflang": "en",
            "title": "The API documentation (Swagger)",
        } in links
        assert {
            "href": "http://testserver/processes/schema/redoc",
            "rel": "service-doc",
            "type": "text/html",
            "hreflang": "en",
            "title": "The API documentation (Redoc)",
        } in links

    @pytest.mark.parametrize(
        "url",
        [
            "/processes/schema?f=json",
            "/processes/schema/swagger",
            "/processes/schema/redoc",
        ],
    )
    def test_linked_documents_are_there_for_anonymous(self, client, state_queue, url):
        # no process-worker is alive, the OGC API is public, so its description is as well
        assert client.get(url).status_code == 200

    @pytest.mark.parametrize(
        "url, script",
        [
            ("/processes/schema/swagger", "/static/drf_spectacular_sidecar/swagger-ui-dist/"),
            ("/processes/schema/redoc", "/static/drf_spectacular_sidecar/redoc/bundles/"),
        ],
    )
    def test_documentation_comes_from_the_installed_sidecar(self, client, url, script):
        # `latest` from the CDN brought Redoc 3, which the page of drf-spectacular can't
        # load, the installed version is the one the lock file pins
        response = client.get(url)

        assert f'<script src="{script}' in response.content.decode()


@pytest.mark.django_db
class TestConformance:
    @pytest.mark.parametrize(
        "conformance_class",
        [
            "http://www.opengis.net/spec/ogcapi-processes-1/1.0/conf/oas30",
            # jobs can be dismissed with DELETE
            "http://www.opengis.net/spec/ogcapi-processes-1/1.0/conf/dismiss",
        ],
    )
    def test_conforms_to(self, client, conformance_class):
        response = client.get("/processes/conformance?f=json")

        assert conformance_class in response.json()["conformsTo"]


@pytest.mark.django_db
class TestOpenApiDocument:
    def test_is_valid_openapi(self, client, served_buffer, buffer_process, rivers_process_input):
        # the runtime additions are in, the process path and the id enums
        response = client.get("/processes/schema?f=json")

        # raises if the document breaks the OpenAPI 3.0 specification
        validate_schema(response.json())

    def test_served_process_has_its_own_execution_path(
        self,
        client,
        served_buffer,
        buffer_process,
        rivers_process_input,
        project_global_organisation,
    ):
        response = client.get("/processes/schema?f=json")

        execution = response.json()["paths"][
            f"/processes/processes/{buffer_process.algorithm_id}/execution"
        ]["post"]
        assert execution["summary"] == "Buffer"
        # the request tells the inputs of the buffer, the layer input offers the rivers
        inputs = execution["requestBody"]["content"]["application/json"]["schema"]["properties"][
            "inputs"
        ]
        assert inputs["properties"]["INPUT"]["oneOf"] == [
            {
                "title": f"rivers ({project_global_organisation.name})",
                "description": "Vector layer, Line",
                "enum": [str(rivers_process_input.pk)],
            }
        ]
        assert inputs["required"] == ["INPUT", "DISTANCE"]
        # it answers like any execution, the job status as OGC API document
        assert execution["responses"]["201"]["content"]["application/json"]["schema"] == {
            "$ref": "#/components/schemas/StatusInfo"
        }

    def test_non_public_process_is_described_for_permitted_user_only(
        self, client, served_buffer, user_with_membership_global
    ):
        process = Process.objects.create(algorithm_id="native:buffer", public=False)

        # anonymous doesn't learn about it
        response = client.get("/processes/schema?f=json")
        assert (
            f"/processes/processes/{process.algorithm_id}/execution" not in response.json()["paths"]
        )

        # the user may execute it once permitted, so its path shows up
        assign_perm("execute_process", user_with_membership_global, process)
        client.force_login(user_with_membership_global)
        response = client.get("/processes/schema?f=json")
        assert f"/processes/processes/{process.algorithm_id}/execution" in response.json()["paths"]

    def test_process_is_not_described_without_worker(self, client, state_queue, buffer_process):
        # the process is published, but no process-worker is alive which serves it
        state_queue.process_descriptions = ProcessDescriptions()

        response = client.get("/processes/schema?f=json")

        assert (
            f"/processes/processes/{buffer_process.algorithm_id}/execution"
            not in response.json()["paths"]
        )

    def test_id_offers_the_accessible_processes_and_process_inputs(
        self,
        client,
        served_buffer,
        buffer_process,
        rivers_process_input,
        lakes_process_input_non_public,
    ):
        response = client.get("/processes/schema?f=json")

        paths = response.json()["paths"]
        # the buffer is the one process anonymous may execute
        assert paths["/processes/processes/{processID}"]["get"]["parameters"][1]["schema"][
            "enum"
        ] == [buffer_process.algorithm_id]
        # the rivers are public, the lakes are not
        assert paths["/processes/process_inputs/{id}"]["get"]["parameters"][1]["schema"][
            "enum"
        ] == [str(rivers_process_input.pk)]
        # the jobs stay open, a new job would be missing until the document is reloaded
        assert "enum" not in paths["/processes/jobs/{jobId}"]["get"]["parameters"][1]["schema"]

    @pytest.mark.parametrize(
        "path, method, status, component",
        [
            ("/processes", "get", "200", "Landing"),
            ("/processes/conformance", "get", "200", "Conformance"),
            ("/processes/processes", "get", "200", "Processes"),
            ("/processes/processes/{processID}", "get", "200", "ProcessDetail"),
            ("/processes/processes/{processID}", "get", "404", "ExceptionDocument"),
            ("/processes/processes/{processID}/execution", "post", "201", "StatusInfo"),
            ("/processes/processes/{processID}/execution", "post", "400", "ExceptionDocument"),
            # too many executions or unfinished jobs, and too little space for the outputs
            ("/processes/processes/{processID}/execution", "post", "429", "ExceptionDocument"),
            ("/processes/processes/{processID}/execution", "post", "503", "ExceptionDocument"),
            ("/processes/jobs", "get", "200", "Jobs"),
            ("/processes/jobs/{jobId}", "get", "200", "StatusInfo"),
            # dismissing answers with the status of the dismissed job
            ("/processes/jobs/{jobId}", "delete", "200", "StatusInfo"),
            ("/processes/jobs/{jobId}", "delete", "404", "ExceptionDocument"),
            ("/processes/jobs/{jobId}/results", "get", "404", "ExceptionDocument"),
        ],
    )
    def test_answers_are_the_ogc_api_documents(
        self, client, state_queue, path, method, status, component
    ):
        # no process-worker is alive, the generic paths are there anyway
        response = client.get("/processes/schema?f=json")

        # the documents of the OGC API, not the models of Georama and not as a page
        # wrapped into a list
        content = response.json()["paths"][path][method]["responses"][status]["content"]
        assert content["application/json"]["schema"] == {
            "$ref": f"#/components/schemas/{component}"
        }

    @pytest.mark.parametrize(
        "path, operation_id",
        [
            # adrf calls the actions `alist` and `aretrieve`, the list must still be
            # named as list or both collide and one gets a number
            ("/processes/jobs", "jobs_list"),
            ("/processes/jobs/{jobId}", "jobs_retrieve"),
            ("/processes/processes", "processes_list"),
            ("/processes/processes/{processID}", "processes_retrieve"),
            # results and the output share the path without parameters
            ("/processes/jobs/{jobId}/results", "jobs_results_retrieve"),
            ("/processes/jobs/{jobId}/results/{output_id}", "jobs_results_output_retrieve"),
        ],
    )
    def test_operations_are_named_without_numbers(self, client, state_queue, path, operation_id):
        response = client.get("/processes/schema?f=json")

        assert response.json()["paths"][path]["get"]["operationId"] == operation_id

    def test_ogc_api_components_have_no_developer_notes(self, client, state_queue):
        response = client.get("/processes/schema?f=json")

        # drf-spectacular takes the first docstring up the MRO, the list tells about itself
        # and not about how the base serializer leaves out `null`
        assert response.json()["components"]["schemas"]["Processes"]["description"] == (
            "The processes with the links to page through them."
        )

    def test_ogc_api_operations_have_no_developer_notes(self, client, state_queue):
        response = client.get("/processes/schema?f=json")

        # without its own description the job list showed the docstring of
        # `OgcApiExceptionMixin`, the first mixin of the viewset
        assert response.json()["paths"]["/processes/jobs"]["get"]["description"] == (
            "The jobs the user executed."
        )
