import pytest
from asgiref.sync import async_to_sync
from flytower.interface.job.process.description import (
    ProcessDescription,
    ProcessDescriptions,
    ProcessWarning,
)

from georama.processes.adapter import flytower


@pytest.fixture
def file_downloader_process_description():
    """A process for internal use, Georama calls it itself and never publishes it."""
    # the internal flag is all it takes to keep the process off the publishing side
    yield ProcessDescription(id="native:filedownloader", title="Download file", internal=True)


class TestPublishableProcessDescriptions:
    def test_internal_process_is_left_out(
        self, buffer_process_description, file_downloader_process_description
    ):
        # Flytower reports everything it knows, the buffer we want to offer to the world and
        # the file downloader which Georama only uses behind the scenes for itself
        process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description, file_downloader_process_description],
            # both of them come with a warning, so we can see if the warnings are
            # sorted out together with their process or if one is left behind
            warnings=[
                ProcessWarning(process_id="native:buffer", qgis_versions=["3.44", "3.40"]),
                ProcessWarning(process_id="native:filedownloader", qgis_versions=["3.44", "3.40"]),
            ],
        )

        # we ask for what is fit to be shown on the publishing side
        publishable = flytower.publishable_process_descriptions(process_descriptions)

        # the file downloader stays a backstage helper, only the buffer makes it
        # onto the stage
        assert [process.id for process in publishable.processes] == ["native:buffer"]
        # the internal process is gone and with it the warning about it, the warning
        # would tell about a process nobody can see
        assert [warning.process_id for warning in publishable.warnings] == ["native:buffer"]


class TestServedProcesses:
    def test_internal_process_is_not_served(
        self, state_queue, buffer_process_description, file_downloader_process_description
    ):
        # the worker announced both processes through the queue, so from Flytower's point
        # of view the file downloader is just as available as the buffer
        state_queue.process_descriptions = ProcessDescriptions(
            processes=[buffer_process_description, file_downloader_process_description]
        )

        # for the publishing side of Georama the internal process doesn't exist
        assert async_to_sync(flytower.served_algorithm_ids)() == {"native:buffer"}
        # even someone who knows its id and asks for it directly gets nothing back,
        # the backstage door stays closed
        assert async_to_sync(flytower.process_description)("native:filedownloader") is None
        # the buffer on the other hand is handed out exactly as Flytower described it
        assert async_to_sync(flytower.process_description)("native:buffer") == (
            buffer_process_description
        )


class TestNonPublishedProcessDescriptions:
    @pytest.mark.parametrize(
        "search, expected_algorithm_ids",
        [
            # without a search everything which is not published yet shows up
            ("", ["native:mergevectorlayers", "native:exportlayersinformation"]),
            # the search narrows the candidates down to the matching one
            ("merge", ["native:mergevectorlayers"]),
            # buffer is published already, searching for it finds nothing
            ("buffer", []),
        ],
    )
    def test_published_ones_are_left_out(
        self,
        buffer_process_description,
        merge_process_description,
        export_layers_information_process_description,
        search,
        expected_algorithm_ids,
    ):
        # Flytower offers three processes, these are the candidates an admin could pick
        # from when publishing a new one
        process_descriptions = ProcessDescriptions(
            processes=[
                buffer_process_description,
                merge_process_description,
                export_layers_information_process_description,
            ]
        )

        # the buffer is already published, offering it a second time would only
        # confuse, so it is passed as the one to leave out
        non_published = flytower.non_published_process_descriptions(
            process_descriptions, {"native:buffer"}, search
        )

        # only the still unpublished processes matching the search are left, in
        # the order Flytower reported them
        assert [process.id for process in non_published] == expected_algorithm_ids
