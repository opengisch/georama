from asgiref.sync import async_to_sync
from django.urls import reverse

from georama.processes.api.viewsets import ProcessInputViewSet, ProcessViewSet
from georama.processes.mappers.openapi import OpenApiMapper


def postprocess_accessible_paths(result: dict, generator, request, public: bool) -> dict:
    # drf-spectacular only takes hooks as import strings, so this stays a module function
    if request is None:
        # generated on the command line, there is no user to ask for processes
        return result
    async_to_sync(aextend_paths)(result["paths"], request)
    return result


async def aextend_paths(paths: dict, request) -> None:
    processes = await ProcessViewSet(request=request).aexecutable_processes()
    process_input_view = ProcessInputViewSet(request=request)
    process_inputs = await process_input_view.afilter_queryset(process_input_view.get_queryset())
    open_api_mapper = OpenApiMapper()
    process_list_path = reverse("processes:process-list")
    open_api_mapper.restrict_id_parameters(
        paths, process_list_path, [str(process.pk) for process in processes]
    )
    open_api_mapper.restrict_id_parameters(
        paths,
        reverse("processes:process-input-list"),
        [str(process_input.pk) async for process_input in process_inputs],
    )
    # a process answers like any execution, only its request differs
    execution_responses = paths[f"{process_list_path}{{id}}/execution/"]["post"]["responses"]
    paths.update(open_api_mapper.map_execution_paths(processes, execution_responses))
