import pytest
from asgiref.sync import async_to_sync
from flytower.interface.job.process import input as flytower

from georama.processes.interface.ogc_api.processes.part1.v_100.main import (
    Execute,
    ExecuteOutput,
    Format,
    Link,
    Schema,
)
from georama.processes.mappers.execute import ExecuteMapper
from georama.processes.mappers.process_description import ProcessDescriptionMapper
from georama.processes.models import Process, ProcessInput


@pytest.mark.django_db
class TestProcessDescriptionMapper:
    def test_layer_input_offers_the_fitting_process_inputs(
        self,
        buffer_process,
        buffer_process_description,
        rivers_process_input,
        places_process_input,
        dem_process_input,
        project_global_organisation,
    ):
        buffer_process.process_description = buffer_process_description
        process_description_mapper = ProcessDescriptionMapper(
            lambda path: f"http://testserver{path}",
            [rivers_process_input, places_process_input, dem_process_input],
        )

        process_detail = process_description_mapper.map_process_detail(buffer_process)

        # buffer takes vector layers, the dem is no choice. Each choice is the process
        # input, the client never sees what Flytower marked the layer input with
        assert process_detail.inputs["INPUT"].schema == Schema(
            type="string",
            one_of=[
                Schema(
                    enum=[str(rivers_process_input.id)],
                    title=f"rivers ({project_global_organisation.name})",
                    description="Vector layer, Line",
                ),
                Schema(
                    enum=[str(places_process_input.id)],
                    title=f"places ({project_global_organisation.name})",
                    description="Vector layer, Point",
                ),
            ],
        )

    def test_layer_input_of_mixed_kind(
        self,
        export_layers_information_process_description,
        rivers_process_input,
        dem_process_input,
    ):
        process = Process(algorithm_id="native:exportlayersinformation")
        process.process_description = export_layers_information_process_description
        process_description_mapper = ProcessDescriptionMapper(
            lambda path: f"http://testserver{path}", [rivers_process_input, dem_process_input]
        )

        process_detail = process_description_mapper.map_process_detail(process)

        # the vector and the raster are offered both, as multiple values
        layers = process_detail.inputs["LAYERS"]
        assert [option.enum for option in layers.schema.one_of] == [
            [str(rivers_process_input.id)],
            [str(dem_process_input.id)],
        ]
        assert layers.max_occurs == "unbounded"

    def test_literal_inputs_and_links(self, buffer_process, buffer_process_description):
        buffer_process.process_description = buffer_process_description
        process_description_mapper = ProcessDescriptionMapper(
            lambda path: f"http://testserver{path}", []
        )

        process_detail = process_description_mapper.map_process_detail(buffer_process)

        # OGC API - Processes knows no `const`, an option carries its value as enum of one
        assert process_detail.inputs["END_CAP_STYLE"].schema == Schema(
            type="integer",
            default=0,
            one_of=[
                Schema(enum=[0], title="Round"),
                Schema(enum=[1], title="Flat"),
                Schema(enum=[2], title="Square"),
            ],
        )
        assert process_detail.inputs["SEGMENTS"].schema == Schema(
            type="integer", minimum=1, default=5
        )
        assert process_detail.links == [
            Link(
                type="application/json",
                rel="self",
                href=f"http://testserver/processes/processes/{buffer_process.algorithm_id}",
                href_lang="en",
                title="Process description",
            ),
            Link(
                type="application/json",
                rel="execution",
                href=f"http://testserver/processes/processes/{buffer_process.algorithm_id}/execution",
                href_lang="en",
                title="Process execution",
            ),
        ]


@pytest.mark.django_db
class TestExecuteMapper:
    def test_single_layer(self, buffer_process_description, rivers_process_input):
        execute = Execute(
            inputs={"INPUT": str(rivers_process_input.id), "DISTANCE": 10.0},
            outputs={"OUTPUT": ExecuteOutput(format=Format(media_type="application/geo+json"))},
        )

        # the process inputs come prefetched with their datasource, as the view loads them
        process_inputs = list(ProcessInput.objects.all())

        job_parameter = async_to_sync(ExecuteMapper(process_inputs).amap_execute)(
            buffer_process_description, execute
        )

        # every value is a list on the wire, the layer is resolved to what the worker loads
        assert job_parameter.process_id == "native:buffer"
        input_layer, distance = job_parameter.inputs
        assert input_layer.id == "INPUT"
        assert [layer.id for layer in input_layer.value] == [str(rivers_process_input.id)]
        assert [layer.name for layer in input_layer.value] == ["rivers"]
        assert distance.id == "DISTANCE"
        assert distance.value == [10.0]
        assert job_parameter.outputs == [
            flytower.ExecuteOutput(
                id="OUTPUT", format=flytower.Format(media_type="application/geo+json")
            )
        ]

    def test_multiple_layers(
        self, merge_process_description, rivers_process_input, places_process_input
    ):
        execute = Execute(
            inputs={"LAYERS": [str(rivers_process_input.id), str(places_process_input.id)]}
        )

        process_inputs = list(ProcessInput.objects.all())

        job_parameter = async_to_sync(ExecuteMapper(process_inputs).amap_execute)(
            merge_process_description, execute
        )

        (layers,) = job_parameter.inputs
        assert [layer.name for layer in layers.value] == ["rivers", "places"]

    def test_credentials_are_redacted(self, buffer_process_description, rivers_process_input):
        execute_mapper = ExecuteMapper(list(ProcessInput.objects.all()))
        job_parameter = async_to_sync(execute_mapper.amap_execute)(
            buffer_process_description,
            Execute(inputs={"INPUT": str(rivers_process_input.id), "DISTANCE": 10.0}),
        )

        redacted = execute_mapper.redacted(job_parameter)

        # the source of a layer may hold a password, it is never stored with the job
        input_layer, distance = redacted.inputs
        assert [layer.source for layer in input_layer.value] == ["**REDACTED**"]
        assert [layer.name for layer in input_layer.value] == ["rivers"]
        assert distance.value == [10.0]
        # the job parameter which goes to the worker keeps its source
        assert job_parameter.inputs[0].value[0].source != "**REDACTED**"
