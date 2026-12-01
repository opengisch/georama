from asgiref.sync import async_to_sync
from django.urls import reverse

from georama.processes.api.viewsets import ProcessInputViewSet, ProcessViewSet
from georama.processes.mappers.openapi import OpenApiMapper


def postprocess_accessible_paths(result: dict, generator, request, public: bool) -> dict:
    """Tells the generated OpenAPI document what the user of the request may access. The
    generator only sees the generic paths, the processes are only known at runtime.

    Args:
        result: The OpenAPI document drf-spectacular generated.
        generator: The schema generator, not needed here.
        request: The request asking for the document, None when generated with
            `manage.py spectacular`.
        public: True if the document is served to the public, not needed here.

    Returns:
        The document with the accessible paths.
    """
    # drf-spectacular only takes hooks as import strings, so this stays a module function
    if request is None:
        # `manage.py spectacular` generates the document without a request, so there is no
        # user whose processes could be added, the generic paths stay as they are
        return result
    async_to_sync(aextend_paths)(result["paths"], request)
    return result


async def aextend_paths(paths: dict, request) -> None:
    """Restricts the `id` of the processes and process inputs to the ones the user may
    access and adds an execution path for each executable process. The viewsets are asked
    so the document filters exactly like the API answers.

    Args:
        paths: The paths of the OpenAPI document, they are changed in place.
        request: The request asking for the document.
    """
    processes = await ProcessViewSet(request=request).aexecutable_processes()
    process_input_view = ProcessInputViewSet(request=request)
    process_inputs = await process_input_view.afilter_queryset(process_input_view.get_queryset())
    open_api_mapper = OpenApiMapper()
    process_list_path = reverse("processes:process-list")
    open_api_mapper.restrict_id_parameters(
        paths, process_list_path, "processID", [process.algorithm_id for process in processes]
    )
    open_api_mapper.restrict_id_parameters(
        paths,
        reverse("processes:process-input-list"),
        "id",
        [str(process_input.pk) async for process_input in process_inputs],
    )
    # a process answers like any execution, only its request differs
    execution_responses = paths[f"{process_list_path}/{{processID}}/execution"]["post"]["responses"]
    paths.update(open_api_mapper.map_execution_paths(processes, execution_responses))
