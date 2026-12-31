from dataclasses import replace

from flytower.interface.common import BaseInterface
from flytower.interface.job.process.description import ProcessDescription
from flytower.interface.job.process.input import (
    ExecuteInput,
    ExecuteOutput,
    Format,
    JobParameterExecuteProcess,
)

from georama.processes.interface.ogc_api.processes.part1.v_100.main import Execute
from georama.processes.mappers.layer_inputs import LayerInputMapper


class ExecuteMapper(LayerInputMapper):
    """Maps the execute request of a client to the execute request on the wire. Each
    process input identifier is resolved to its `JobLayer`.
    """

    redaction = "**REDACTED**"

    async def amap_execute(
        self, process_description: ProcessDescription, execute: Execute
    ) -> JobParameterExecuteProcess:
        return JobParameterExecuteProcess(
            process_id=process_description.id,
            inputs=await self.amap_inputs(process_description, execute),
            outputs=[
                ExecuteOutput(id=output_id, format=Format(media_type=output.format.media_type))
                for output_id, output in execute.outputs.items()
            ],
        )

    async def amap_inputs(
        self, process_description: ProcessDescription, execute: Execute
    ) -> list[ExecuteInput]:
        layer_markers = {
            input_description.id: input_description.schema.x_flytower_layer
            for input_description in process_description.inputs
        }
        execute_inputs = []
        for input_id, value in execute.inputs.items():
            layer_marker = layer_markers[input_id]
            # Flytower takes every input as list of values, a single value is a list of one
            values = value if isinstance(value, list) else [value]
            if layer_marker is not None:
                values = [
                    await self.amap_layer_value(layer_marker, identifier) for identifier in values
                ]
            execute_inputs.append(ExecuteInput(id=input_id, value=values))
        return execute_inputs

    def redacted(self, job_parameter: JobParameterExecuteProcess) -> JobParameterExecuteProcess:
        """A copy of the execute request on the wire to keep on the job record for
        debugging. The layers carry their sources, credentials included, so the fields Flytower
        names as `redacted_fields` are replaced.

        Args:
            job_parameter: The execute request as it is sent to Flytower.

        Returns:
            The execute request without secrets.
        """
        return replace(
            job_parameter,
            inputs=[
                replace(
                    execute_input,
                    value=[self.redacted_value(value) for value in execute_input.value],
                )
                for execute_input in job_parameter.inputs
            ],
        )

    def redacted_value(self, value):
        # Flytower tells which fields it never logs, the same are never stored
        if not isinstance(value, BaseInterface):
            return value
        return replace(value, **dict.fromkeys(value.redacted_fields, self.redaction))
