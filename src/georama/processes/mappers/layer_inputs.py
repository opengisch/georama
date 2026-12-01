from asgiref.sync import sync_to_async
from qgis_server_light.interface.job.common.input import QslJobLayer
from qgis_server_light.interface.job.process.description import QslLayerMarker

from georama.processes.interface.ogc_api.processes.part1.v_100.main import Schema
from georama.processes.models.process_input import ProcessInput


class LayerInputMapper:
    """Offers process inputs to the layer inputs of process descriptions. QSL marks the
    schema of a layer input with `x-qsl-layer`, a process input is offered there if it
    fits the marker.
    """

    def __init__(self, process_inputs: list[ProcessInput]):
        self.process_inputs = process_inputs

    def fitting_process_inputs(self, layer_marker: QslLayerMarker) -> list[ProcessInput]:
        return [
            process_input
            for process_input in self.process_inputs
            if process_input.fits(layer_marker)
        ]

    def map_layer_marker(self, layer_marker: QslLayerMarker) -> list[Schema]:
        """Offers the fitting process inputs as choices of a layer input, the marker of
        QSL is replaced by them.

        Args:
            layer_marker: The marker of the layer input.

        Returns:
            A choice per fitting process input, its id as `enum` of one.
        """
        return [
            Schema(
                enum=[process_input.identifier],
                title=process_input.qualified_title,
                description=process_input.description,
            )
            for process_input in self.fitting_process_inputs(layer_marker)
        ]

    async def amap_layer_value(self, layer_marker: QslLayerMarker, identifier: str) -> QslJobLayer:
        """Resolves the process input a client chose for a layer input to the layer QSL
        loads. The execute serializer only accepts the offered choices, so the identifier
        fits.

        Args:
            layer_marker: The marker of the layer input.
            identifier: The id of the chosen process input.

        Returns:
            The layer with its source.
        """
        fitting_process_inputs = {
            process_input.identifier: process_input
            for process_input in self.fitting_process_inputs(layer_marker)
        }
        return await sync_to_async(fitting_process_inputs[identifier].to_qsl_job_layer)()
