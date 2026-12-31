"""Utilities for Flytower operations."""

import logging

from flytower.interface.common import BBox
from flytower.interface.dispatcher.common import Status
from flytower.interface.job.common.input import JobLayer
from flytower.interface.job.render.input import JobParameterRender
from httpx import RequestError

from georama.maps.apps import flytower_redis_queue
from georama.maps.maps_config import Config


async def render_image(
    flytower_layers: list[JobLayer],
    bbox: BBox,
    crs: str,
    width: int,
    height: int,
) -> bytes | None:
    """Renders a png through Flytower.

    Args:
        flytower_layers: The Flytower job layers to render.
        bbox: The extent to render, in the axis order of `crs`.
        crs: The auth id of the crs to render in, e.g. `EPSG:2056`.
        width: The width of the image in pixel.
        height: The height of the image in pixel.

    Returns:
        The png or `None` if the job could not be created.

    Raises:
        RequestError: In case Flytower did not render the image successfully.
    """
    # this way we always set a style, or it will fail if list has no styles
    # we could make that configurable in admin gui easily
    get_map_job = JobParameterRender(
        bbox=bbox,
        crs=crs,
        width=width,
        height=height,
        dpi=72,
        format="image/png",
        layers=flytower_layers,
    )
    try:
        result_tuple = await flytower_redis_queue.post(get_map_job, Config().job_timeout)
        result, status = result_tuple
        if status == Status.SUCCESS.value:
            return result.data
        else:
            logging.error(
                f"Preview image generation through Flytower was not successful. "
                f"Status: {status} Result: {result}"
            )
            raise RequestError(
                f"The request to Flytower returned non successful. Status: {status}, "
                f"Reason: {result.data}"
            )
    except ValueError as e:
        logging.exception(f"Error while generating preview image: {e}")
    except PermissionError as e:
        logging.exception(f"Permission error while generating preview image: {e}")
    return None
