import uuid

import pytest

from georama.processes.interface.ogc_api.processes.part1.v_100.main import (
    InputDescription,
    OutputDescription,
    ProcessDetail,
    Schema,
)
from georama.processes.mappers.openapi import OpenApiMapper
from georama.processes.models import Process


@pytest.fixture
def buffer_process_detail():
    """The buffer as Georama describes it to its clients, the layer input already offers
    the rivers as the one process input which fits.
    """
    yield ProcessDetail(
        id="native:buffer",
        title="Buffer",
        description="Buffers the features of a layer.",
        version="1.0.0",
        job_control_options=[],
        output_transmission=[],
        links=[],
        inputs={
            "INPUT": InputDescription(
                title="Input layer",
                schema=Schema(
                    type="string",
                    one_of=[Schema(enum=["rivers-id"], title="rivers (That)")],
                ),
            ),
            "DISTANCE": InputDescription(
                title="Distance",
                description="The distance in map units.",
                schema=Schema(type="number"),
            ),
            "SEGMENTS": InputDescription(
                title="Segments", schema=Schema(type="integer", minimum=1, default=5)
            ),
        },
        outputs={
            "OUTPUT": OutputDescription(
                title="Buffered",
                schema=Schema(
                    one_of=[
                        Schema(type="string", content_media_type="application/geo+json"),
                        Schema(type="string", content_media_type="application/geopackage+sqlite3"),
                    ]
                ),
            ),
        },
    )


@pytest.fixture
def generated_paths():
    """The paths as drf-spectacular generates them, the ids are open on all of them."""
    yield {
        "/processes/processes": {"get": {"parameters": []}},
        "/processes/processes/{processID}": {
            "get": {
                "parameters": [{"in": "path", "name": "processID", "schema": {"type": "string"}}]
            }
        },
        "/processes/processes/{processID}/execution": {
            "get": {
                "parameters": [{"in": "path", "name": "processID", "schema": {"type": "string"}}]
            },
            "post": {
                "parameters": [{"in": "path", "name": "processID", "schema": {"type": "string"}}]
            },
        },
        "/processes/jobs/{jobId}": {
            "get": {"parameters": [{"in": "path", "name": "jobId", "schema": {"type": "string"}}]}
        },
    }


class TestOpenApiMapper:
    def test_process_gets_its_own_execution_path(self, buffer_process_detail):
        process = Process(
            id=uuid.UUID("6f1c0f3e-0000-4000-8000-000000000001"), algorithm_id="native:buffer"
        )
        process.process_detail = buffer_process_detail
        # the responses are the ones the generic execution path documents
        responses = {"201": {"description": "The status of the job."}}

        paths = OpenApiMapper().map_execution_paths([process], responses)

        # the process is reached by its own path with its algorithm id, the title tells
        # which one it is
        execution = paths["/processes/processes/native:buffer/execution"]["post"]
        assert execution["operationId"] == "execute_native:buffer"
        assert execution["summary"] == "Buffer"
        assert execution["responses"] == responses
        # the request body is the execute request this very process accepts
        assert execution["requestBody"]["content"]["application/json"]["schema"] == {
            "type": "object",
            "properties": {
                "inputs": {
                    "type": "object",
                    "properties": {
                        # the layer input offers the process inputs to choose from
                        "INPUT": {
                            "type": "string",
                            "oneOf": [{"title": "rivers (That)", "enum": ["rivers-id"]}],
                        },
                        # the description of the input helps where the schema has none
                        "DISTANCE": {"type": "number", "description": "The distance in map units."},
                        "SEGMENTS": {"type": "integer", "minimum": 1, "default": 5},
                    },
                    # the segments have a default, so they are not required
                    "required": ["INPUT", "DISTANCE"],
                },
                "outputs": {
                    "type": "object",
                    "properties": {
                        "OUTPUT": {
                            "type": "object",
                            "title": "Buffered",
                            "properties": {
                                "format": {
                                    "type": "object",
                                    "properties": {
                                        "mediaType": {
                                            "type": "string",
                                            "enum": [
                                                "application/geo+json",
                                                "application/geopackage+sqlite3",
                                            ],
                                        }
                                    },
                                }
                            },
                        }
                    },
                },
            },
        }

    def test_inputs_with_defaults_only_require_nothing(self):
        # OpenAPI 3.0 doesn't allow an empty `required`, so it is left out
        process_detail = ProcessDetail(
            id="native:buffer",
            title="Buffer",
            description=None,
            version="1.0.0",
            job_control_options=[],
            output_transmission=[],
            links=[],
            inputs={
                "SEGMENTS": InputDescription(
                    title="Segments", schema=Schema(type="integer", default=5)
                ),
            },
            outputs={},
        )

        schema = OpenApiMapper().map_execute_schema(process_detail)

        assert "required" not in schema["properties"]["inputs"]

    @pytest.mark.parametrize(
        "min_occurs, max_occurs, expected_schema",
        [
            # a merge of any number of layers, but at least one
            (
                1,
                "unbounded",
                {"type": "array", "items": {"type": "string"}, "minItems": 1},
            ),
            # a process which takes two or three layers
            (
                2,
                3,
                {"type": "array", "items": {"type": "string"}, "minItems": 2, "maxItems": 3},
            ),
        ],
    )
    def test_input_of_multiple_values_is_an_array(self, min_occurs, max_occurs, expected_schema):
        input_description = InputDescription(
            title="Input layers",
            schema=Schema(type="string"),
            min_occurs=min_occurs,
            max_occurs=max_occurs,
        )

        assert OpenApiMapper.map_input_schema(input_description) == expected_schema

    def test_id_offers_the_ids_below_the_list_path(self, generated_paths):
        OpenApiMapper.restrict_id_parameters(
            generated_paths, "/processes/processes", "processID", ["native:buffer", "native:merge"]
        )

        assert generated_paths == {
            # the list has no id at all
            "/processes/processes": {"get": {"parameters": []}},
            # the detail and the execution of the processes offer the ids
            "/processes/processes/{processID}": {
                "get": {
                    "parameters": [
                        {
                            "in": "path",
                            "name": "processID",
                            "schema": {"type": "string", "enum": ["native:buffer", "native:merge"]},
                        }
                    ]
                }
            },
            "/processes/processes/{processID}/execution": {
                "get": {
                    "parameters": [
                        {
                            "in": "path",
                            "name": "processID",
                            "schema": {"type": "string", "enum": ["native:buffer", "native:merge"]},
                        }
                    ]
                },
                "post": {
                    "parameters": [
                        {
                            "in": "path",
                            "name": "processID",
                            "schema": {"type": "string", "enum": ["native:buffer", "native:merge"]},
                        }
                    ]
                },
            },
            # the jobs are below another list, their id stays open
            "/processes/jobs/{jobId}": {
                "get": {
                    "parameters": [{"in": "path", "name": "jobId", "schema": {"type": "string"}}]
                }
            },
        }

    def test_id_stays_open_without_ids(self, generated_paths):
        # OpenAPI doesn't allow an empty enum, without any process the id stays as it is
        OpenApiMapper.restrict_id_parameters(
            generated_paths, "/processes/processes", "processID", []
        )

        assert generated_paths["/processes/processes/{processID}"]["get"]["parameters"][0][
            "schema"
        ] == {"type": "string"}
