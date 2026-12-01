from django.urls import reverse

from georama.processes.apps import central_app_label
from georama.processes.interface.ogc_api.processes.part1.v_100.main import (
    InputDescription,
    OutputDescription,
    ProcessDetail,
)
from georama.processes.interface.ogc_api.processes.part1.v_100.serializers import (
    SchemaSerializer,
)
from georama.processes.models.process import Process


class OpenApiMapper:
    """Maps what a user may access to paths of the OpenAPI document. The generated
    document only knows the generic paths, the processes and their inputs are only known
    at runtime. So each process gets its own execution path with the execute request it
    accepts, and the `id` of a generic path offers the accessible objects.
    """

    @staticmethod
    def restrict_id_parameters(
        paths: dict, list_path: str, parameter_name: str, ids: list[str]
    ) -> None:
        """Offers the given ids as enum on the id parameter of every path below the list
        path, so Swagger shows a dropdown instead of an open field.

        Args:
            paths: The paths of the OpenAPI document, they are changed in place.
            list_path: The path of the list, the detail paths start with it.
            parameter_name: The name of the id in the path, `processID` for processes.
            ids: The ids the user may access.
        """
        # an enum needs at least one value in OpenAPI, without objects the id stays open
        if not ids:
            return
        for path, path_item in paths.items():
            if not path.startswith(f"{list_path}/{{{parameter_name}}}"):
                continue
            for operation in path_item.values():
                for parameter in operation.get("parameters", []):
                    if parameter["in"] == "path" and parameter["name"] == parameter_name:
                        parameter["schema"]["enum"] = ids

    def map_execution_paths(self, processes: list[Process], responses: dict) -> dict:
        """Maps each process to its own execution path. OpenAPI matches a concrete path
        before a templated one, so for this process it wins over the generic `{processID}`.

        Args:
            processes: The executable processes with their `process_detail`.
            responses: The documented responses of the generic execution, a process
                answers like any other.

        Returns:
            The execution paths by their URL.
        """
        return {
            reverse(
                f"{central_app_label}:process-execution", kwargs={"processID": process.algorithm_id}
            ): self.map_execution_path(process.process_detail, responses)
            for process in processes
        }

    def map_execution_path(self, process_detail: ProcessDetail, responses: dict) -> dict:
        return {
            "post": {
                "operationId": f"execute_{process_detail.id}",
                "summary": process_detail.title,
                "description": process_detail.description or "",
                "tags": ["processes"],
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {"schema": self.map_execute_schema(process_detail)}
                    },
                },
                "responses": responses,
            }
        }

    def map_execute_schema(self, process_detail: ProcessDetail) -> dict:
        inputs_schema = {
            "type": "object",
            "properties": {
                input_id: self.map_input_schema(input_description)
                for input_id, input_description in process_detail.inputs.items()
            },
        }
        # OpenAPI 3.0 wants at least one entry in `required`, so it is only set if needed
        if required := [
            input_id
            for input_id, input_description in process_detail.inputs.items()
            if input_description.required
        ]:
            inputs_schema["required"] = required
        return {
            "type": "object",
            "properties": {
                "inputs": inputs_schema,
                "outputs": {
                    "type": "object",
                    "properties": {
                        output_id: self.map_output_schema(output_description)
                        for output_id, output_description in process_detail.outputs.items()
                        if output_description.media_types
                    },
                },
            },
        }

    @staticmethod
    def map_input_schema(input_description: InputDescription) -> dict:
        schema = dict(SchemaSerializer(input_description.schema).data)
        if input_description.description is not None:
            schema.setdefault("description", input_description.description)
        if not input_description.multiple:
            return schema
        array_schema = {"type": "array", "items": schema, "minItems": input_description.min_occurs}
        # `unbounded` has no counterpart in OpenAPI, the array is just left open
        if isinstance(input_description.max_occurs, int):
            array_schema["maxItems"] = input_description.max_occurs
        return array_schema

    @staticmethod
    def map_output_schema(output_description: OutputDescription) -> dict:
        return {
            "type": "object",
            "title": output_description.title,
            "properties": {
                "format": {
                    "type": "object",
                    "properties": {
                        "mediaType": {"type": "string", "enum": output_description.media_types}
                    },
                },
            },
        }
