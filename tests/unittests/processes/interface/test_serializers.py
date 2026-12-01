import pytest

from georama.processes.interface.ogc_api.processes.part1.v_100.main import (
    Execute,
    ExecuteOutput,
    Format,
    InputDescription,
    JobControlOptions,
    Link,
    OutputDescription,
    ProcessDetail,
    Results,
    Schema,
    TransmissionMode,
)
from georama.processes.interface.ogc_api.processes.part1.v_100.serializers import (
    ExecuteSerializer,
    ProcessDetailSerializer,
    ResultsSerializer,
)


@pytest.fixture
def buffer_process_detail():
    """`native:buffer` as Georama describes it to a client which may use the rivers and the
    places as process input.
    """
    yield ProcessDetail(
        id="native:buffer",
        title="Buffer",
        # left empty on purpose, it must not show up as null in the rendered process
        description=None,
        version="1.0.0",
        job_control_options=[JobControlOptions.SYNC, JobControlOptions.ASYNC],
        output_transmission=[TransmissionMode.VALUE],
        links=[],
        inputs={
            "INPUT": InputDescription(
                title="Input layer",
                schema=Schema(
                    type="string",
                    # only the rivers and the places are offered, any other layer like the
                    # lakes is refused
                    one_of=[
                        Schema(enum=["rivers"], title="rivers (Water)", description="Line"),
                        Schema(enum=["places"], title="places (Water)", description="Point"),
                    ],
                ),
            ),
            # neither a default nor a format, so the distance is required and renders
            # with its bare type only
            "DISTANCE": InputDescription(title="Distance", schema=Schema(type="number")),
            # the minimum refuses zero segments, the default makes the input optional
            "SEGMENTS": InputDescription(
                title="Segments", schema=Schema(type="integer", minimum=1, default=5)
            ),
            "END_CAP_STYLE": InputDescription(
                title="End cap style",
                schema=Schema(
                    type="integer",
                    default=0,
                    # three end caps only, a fourth one is refused
                    one_of=[
                        Schema(enum=[0], title="Round"),
                        Schema(enum=[1], title="Flat"),
                        Schema(enum=[2], title="Square"),
                    ],
                ),
            ),
            "DISSOLVE": InputDescription(
                title="Dissolve result", schema=Schema(type="boolean", default=False)
            ),
        },
        outputs={
            "OUTPUT": OutputDescription(
                title="Buffered",
                # a file output, the media types are the formats a client may choose
                # from and anything else like a PNG is refused
                schema=Schema(
                    one_of=[
                        Schema(type="string", content_media_type="application/geo+json"),
                        Schema(type="string", content_media_type="application/geopackage+sqlite3"),
                    ]
                ),
            )
        },
    )


@pytest.fixture
def merge_process_detail():
    """`native:mergevectorlayers` as Georama describes it, the layers are multiple values."""
    yield ProcessDetail(
        id="native:mergevectorlayers",
        title="Merge vector layers",
        description=None,
        version="1.0.0",
        job_control_options=[JobControlOptions.SYNC, JobControlOptions.ASYNC],
        output_transmission=[TransmissionMode.VALUE],
        links=[],
        inputs={
            "LAYERS": InputDescription(
                title="Input layers",
                schema=Schema(
                    type="string",
                    one_of=[
                        Schema(enum=["rivers"], title="rivers (Water)"),
                        Schema(enum=["places"], title="places (Water)"),
                    ],
                ),
                # unbounded turns the choice into a choice of many
                max_occurs="unbounded",
            ),
        },
        outputs={},
    )


@pytest.fixture
def string_concatenation_process_detail():
    """`native:stringconcatenation` as Georama describes it, two strings and a literal
    output.
    """
    yield ProcessDetail(
        id="native:stringconcatenation",
        title="String concatenation",
        description=None,
        version="1.0.0",
        job_control_options=[JobControlOptions.SYNC, JobControlOptions.ASYNC],
        output_transmission=[TransmissionMode.VALUE],
        links=[],
        inputs={
            "INPUT_1": InputDescription(title="Input 1", schema=Schema(type="string")),
            "INPUT_2": InputDescription(title="Input 2", schema=Schema(type="string")),
        },
        outputs={
            # a literal output without a media type, so there is no format to choose
            "CONCATENATION": OutputDescription(title="Concatenation", schema=Schema(type="string")),
        },
    )


class TestExecuteSerializer:
    def test_every_input_type_is_taken(self, buffer_process_detail):
        # the client fills in every input the buffer has to offer, a layer, a number, an
        # integer, a choice and a boolean, and picks the GeoPackage as output format
        serializer = ExecuteSerializer(
            data={
                "inputs": {
                    "INPUT": "rivers",
                    "DISTANCE": 10.5,
                    "SEGMENTS": 8,
                    "END_CAP_STYLE": 1,
                    "DISSOLVE": True,
                },
                "outputs": {"OUTPUT": {"format": {"mediaType": "application/geopackage+sqlite3"}}},
            },
            context={"process_detail": buffer_process_detail},
        )

        assert serializer.is_valid(), serializer.errors
        # every value arrives in the Execute just as the client sent it, only the
        # camel cased media type of the JSON finds its way into the dataclass member
        assert serializer.save() == Execute(
            inputs={
                "INPUT": "rivers",
                "DISTANCE": 10.5,
                "SEGMENTS": 8,
                "END_CAP_STYLE": 1,
                "DISSOLVE": True,
            },
            outputs={
                "OUTPUT": ExecuteOutput(format=Format(media_type="application/geopackage+sqlite3"))
            },
        )

    def test_inputs_left_out_are_not_passed(self, buffer_process_detail):
        # the client keeps it short and only gives what is required, the distance even
        # as a plain integer
        serializer = ExecuteSerializer(
            data={"inputs": {"INPUT": "rivers", "DISTANCE": 10}},
            context={"process_detail": buffer_process_detail},
        )

        assert serializer.is_valid(), serializer.errors
        # QGIS takes its defaults for the segments, the end cap style, dissolve and the
        # output format, Georama doesn't fill them in, the distance is a number input and
        # so it turns into a float on its way
        assert serializer.save() == Execute(inputs={"INPUT": "rivers", "DISTANCE": 10.0})

    def test_multiple_values(self, merge_process_detail):
        # the merge takes as many layers as the client likes, here the rivers and the
        # places together
        serializer = ExecuteSerializer(
            data={"inputs": {"LAYERS": ["rivers", "places"]}},
            context={"process_detail": merge_process_detail},
        )

        assert serializer.is_valid(), serializer.errors
        # the list stays a list and is not squeezed into a single value
        assert serializer.save() == Execute(inputs={"LAYERS": ["rivers", "places"]})

    def test_strings(self, string_concatenation_process_detail):
        # two free strings, each one half of the river
        serializer = ExecuteSerializer(
            data={"inputs": {"INPUT_1": "Lim", "INPUT_2": "mat"}},
            context={"process_detail": string_concatenation_process_detail},
        )

        assert serializer.is_valid(), serializer.errors
        # there is no list of choices to check them against, the strings pass untouched
        assert serializer.save() == Execute(inputs={"INPUT_1": "Lim", "INPUT_2": "mat"})

    @pytest.mark.parametrize(
        "inputs, errors",
        [
            # the lakes are no process input the client may use
            (
                {"INPUT": "lakes", "DISTANCE": 10},
                {"INPUT": ['"lakes" is not a valid choice.']},
            ),
            # the distance has no default, leaving it out is not an option
            ({"INPUT": "rivers"}, {"DISTANCE": ["This field is required."]}),
            # a number has to be a number, no matter how well the client means it
            (
                {"INPUT": "rivers", "DISTANCE": "far"},
                {"DISTANCE": ["A valid number is required."]},
            ),
            # the process asks for at least one segment
            (
                {"INPUT": "rivers", "DISTANCE": 10, "SEGMENTS": 0},
                {"SEGMENTS": ["Ensure this value is greater than or equal to 1."]},
            ),
            # and half segments don't exist either
            (
                {"INPUT": "rivers", "DISTANCE": 10, "SEGMENTS": 2.5},
                {"SEGMENTS": ["A valid integer is required."]},
            ),
            # there are only the round, the flat and the square end cap
            (
                {"INPUT": "rivers", "DISTANCE": 10, "END_CAP_STYLE": 3},
                {"END_CAP_STYLE": ['"3" is not a valid choice.']},
            ),
            # dissolving is yes or no, there is nothing in between
            (
                {"INPUT": "rivers", "DISTANCE": 10, "DISSOLVE": "maybe"},
                {"DISSOLVE": ["Must be a valid boolean."]},
            ),
        ],
    )
    def test_invalid_inputs(self, buffer_process_detail, inputs, errors):
        # each case breaks exactly one input, everything else would be fine
        serializer = ExecuteSerializer(
            data={"inputs": inputs}, context={"process_detail": buffer_process_detail}
        )

        assert not serializer.is_valid()
        # the client is told which input went wrong and why, nested below the inputs
        assert serializer.errors == {"inputs": errors}

    def test_layer_which_is_not_offered_among_multiple_values(self, merge_process_detail):
        # the rivers are fine, but the lakes try to sneak in alongside them
        serializer = ExecuteSerializer(
            data={"inputs": {"LAYERS": ["rivers", "lakes"]}},
            context={"process_detail": merge_process_detail},
        )

        assert not serializer.is_valid()
        # one bad apple is enough to refuse the whole request and the lakes are named
        assert serializer.errors == {"inputs": {"LAYERS": ['"lakes" is not a valid choice.']}}

    @pytest.mark.parametrize(
        "outputs, errors",
        [
            # the client may only name outputs the process has
            ({"RESULT": {}}, ["Unknown outputs: RESULT"]),
            # the buffer writes GeoJSON or GeoPackage, a PNG is not on the menu
            (
                {"OUTPUT": {"format": {"mediaType": "image/png"}}},
                {"OUTPUT": {"format": {"mediaType": ['"image/png" is not a valid choice.']}}},
            ),
        ],
    )
    def test_invalid_outputs(self, buffer_process_detail, outputs, errors):
        # the inputs are all in order, only the outputs ask for something impossible
        serializer = ExecuteSerializer(
            data={"inputs": {"INPUT": "rivers", "DISTANCE": 10}, "outputs": outputs},
            context={"process_detail": buffer_process_detail},
        )

        assert not serializer.is_valid()
        # so the complaint is found below the outputs only
        assert serializer.errors == {"outputs": errors}

    def test_literal_output_offers_no_format(self, string_concatenation_process_detail):
        # no data this time, we are only curious which fields the serializer builds
        # from the process
        serializer = ExecuteSerializer(
            context={"process_detail": string_concatenation_process_detail}
        )

        # the concatenation is a string and no file, there is no format to choose
        assert list(serializer.fields["outputs"].fields) == []

    def test_execute_request_is_rendered_as_posted(self, buffer_process_detail):
        # the job was executed with the rivers buffered by 10 and GeoJSON as output
        execute = Execute(
            inputs={"INPUT": "rivers", "DISTANCE": 10.0},
            outputs={"OUTPUT": ExecuteOutput(format=Format(media_type="application/geo+json"))},
        )

        # this is what the job keeps as the request it was executed with, the camel case
        # is back so the client recognises its own request
        assert ExecuteSerializer(
            execute, context={"process_detail": buffer_process_detail}
        ).data == {
            "inputs": {"INPUT": "rivers", "DISTANCE": 10.0},
            "outputs": {"OUTPUT": {"format": {"mediaType": "application/geo+json"}}},
        }


class TestProcessDetailSerializer:
    def test_inputs_and_outputs_are_maps_by_id(self, buffer_process_detail):
        # we render the buffer the way a client gets it to read
        data = ProcessDetailSerializer(buffer_process_detail).data

        # inputs and outputs are keyed by their id and keep the order they were
        # described in
        assert list(data["inputs"]) == [
            "INPUT",
            "DISTANCE",
            "SEGMENTS",
            "END_CAP_STYLE",
            "DISSOLVE",
        ]
        assert list(data["outputs"]) == ["OUTPUT"]

    def test_values_which_are_not_set_are_left_out(self, buffer_process_detail):
        data = ProcessDetailSerializer(buffer_process_detail).data

        # OGC API - Processes types its members without null, so there is no description
        # of the process and no format of the distance
        assert "description" not in data
        assert data["inputs"]["DISTANCE"] == {
            "title": "Distance",
            "schema": {"type": "number"},
            "minOccurs": 1,
            "maxOccurs": 1,
        }
        # the choices of the layer carry their title, description and enum, but no type
        # since they never got one
        assert data["inputs"]["INPUT"]["schema"]["oneOf"] == [
            {"title": "rivers (Water)", "description": "Line", "enum": ["rivers"]},
            {"title": "places (Water)", "description": "Point", "enum": ["places"]},
        ]
        # the output on the other hand has no type of its own, only its formats have
        assert data["outputs"]["OUTPUT"]["schema"] == {
            "oneOf": [
                {"type": "string", "contentMediaType": "application/geo+json"},
                {"type": "string", "contentMediaType": "application/geopackage+sqlite3"},
            ]
        }
        # the enums speak the words of the standard and not the names of their members
        assert data["jobControlOptions"] == ["sync-execute", "async-execute"]
        assert data["outputTransmission"] == ["value"]


class TestResultsSerializer:
    def test_outputs_are_a_map_by_id(self):
        # one job brought a file and a plain string back, both end up in the results
        results = Results(
            outputs={
                "OUTPUT": Link(
                    href="http://testserver/processes/jobs/1/results/OUTPUT/",
                    type="application/geo+json",
                ),
                "CONCATENATION": "Limmat",
            }
        )

        # a file is a link, a literal is the value itself
        assert ResultsSerializer(results).data == {
            "OUTPUT": {
                "href": "http://testserver/processes/jobs/1/results/OUTPUT/",
                "type": "application/geo+json",
            },
            "CONCATENATION": "Limmat",
        }
