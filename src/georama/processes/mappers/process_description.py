from collections.abc import Callable

from django.urls import reverse
from django.utils.translation import gettext
from flytower.interface.job.process import description as flytower

from georama.processes.apps import central_app_label
from georama.processes.interface.ogc_api.processes.part1.v_100.main import (
    InputDescription,
    JobControlOptions,
    Link,
    OutputDescription,
    ProcessBase,
    ProcessDetail,
    Schema,
    TransmissionMode,
)
from georama.processes.mappers.layer_inputs import LayerInputMapper
from georama.processes.models.process import Process
from georama.processes.models.process_input import ProcessInput


class ProcessDescriptionMapper(LayerInputMapper):
    """Maps a published process and the Flytower description of its algorithm to the process
    description Georama shows its clients. A layer input gets the process inputs which fit
    its marker as `oneOf`. A link carries the absolute URL, the client follows it as is.
    """

    def __init__(self, absolute_uri: Callable[[str], str], process_inputs: list[ProcessInput]):
        super().__init__(process_inputs)
        self.absolute_uri = absolute_uri

    def map_process(self, process: Process) -> ProcessBase:
        return ProcessBase(
            id=process.algorithm_id,
            description=process.description,
            job_control_options=[JobControlOptions.SYNC, JobControlOptions.ASYNC],
            output_transmission=[TransmissionMode.VALUE],
            title=process.title,
            version="1.0.0",
            links=[
                Link(
                    type="application/json",
                    rel="self",
                    href=self.absolute_uri(
                        reverse(
                            f"{central_app_label}:process-detail",
                            kwargs={"processID": process.algorithm_id},
                        )
                    ),
                    href_lang="en",
                    title=gettext("Process description"),
                ),
                Link(
                    type="application/json",
                    rel="execution",
                    href=self.absolute_uri(
                        reverse(
                            f"{central_app_label}:process-execution",
                            kwargs={"processID": process.algorithm_id},
                        )
                    ),
                    href_lang="en",
                    title=gettext("Process execution"),
                ),
            ],
        )

    def map_process_detail(self, process: Process) -> ProcessDetail:
        return ProcessDetail(
            **vars(self.map_process(process)),
            inputs={
                input_description.id: self.map_input_description(input_description)
                for input_description in process.process_description.inputs
            },
            outputs={
                output_description.id: self.map_output_description(output_description)
                for output_description in process.process_description.outputs
            },
        )

    def map_input_description(
        self, input_description: flytower.InputDescription
    ) -> InputDescription:
        return InputDescription(
            title=input_description.title,
            description=input_description.description,
            schema=self.map_schema(input_description.schema),
            min_occurs=input_description.min_occurs,
            max_occurs=input_description.max_occurs,
        )

    def map_output_description(
        self, output_description: flytower.OutputDescription
    ) -> OutputDescription:
        return OutputDescription(
            title=output_description.title,
            schema=self.map_schema(output_description.schema),
        )

    def map_schema(self, schema: flytower.Schema) -> Schema:
        if schema.x_flytower_layer is not None:
            # the layer format is Flytower's knowledge, the client chooses among process inputs
            return Schema(
                type=schema.type,
                title=schema.title,
                default=schema.default,
                one_of=self.map_layer_marker(schema.x_flytower_layer),
            )
        return Schema(
            type=schema.type,
            format=schema.format,
            title=schema.title,
            minimum=schema.minimum,
            maximum=schema.maximum,
            # Part 1 describes with the schema of OpenAPI 3.0, it knows no `const`
            enum=None if schema.const is None else [schema.const],
            default=schema.default,
            one_of=None
            if schema.one_of is None
            else [self.map_schema(option) for option in schema.one_of],
            content_media_type=schema.content_media_type,
        )
