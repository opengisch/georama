from collections.abc import Mapping

from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema_serializer
from rest_framework import serializers
from rest_framework.utils import html

from georama.processes.interface.ogc_api.processes.part1.v_100.main import (
    Execute,
    ExecuteOutput,
    Format,
    InputDescription,
    Link,
    OutputDescription,
    ProcessDetail,
    Results,
    Schema,
)


# The base of the OGC API - Processes documents. Optional values which are not set are
# left out instead of being written as `null`, the specification types them without
# `null`. No docstring on purpose: drf-spectacular takes the first docstring of the MRO
# as description of a component, the documents below tell about themselves instead
class OgcApiSerializer(serializers.Serializer):
    def to_representation(self, instance) -> dict:
        return {
            key: value
            for key, value in super().to_representation(instance).items()
            if value is not None
        }


class LinkSerializer(OgcApiSerializer):
    """A link to a related document."""

    href = serializers.CharField()
    rel = serializers.CharField(required=False)
    type = serializers.CharField(required=False)
    hreflang = serializers.CharField(source="href_lang", required=False)
    title = serializers.CharField(required=False)


class BaseSerializer(OgcApiSerializer):
    links = LinkSerializer(many=True)


class LandingSerializer(BaseSerializer):
    """The landing page with the links to the API definition, the conformance and the
    processes.
    """

    title = serializers.CharField()
    description = serializers.CharField()


class ConformanceSerializer(OgcApiSerializer):
    """The conformance classes this API implements."""

    def get_fields(self) -> dict:
        return {"conformsTo": serializers.ListField(source="conforms_to")}


class SchemaSerializer(OgcApiSerializer):
    """The schema of the value of an input or an output. A choice is an entry of `oneOf`
    with its value as `enum` of one and a `title`.
    """

    type = serializers.CharField(required=False)
    format = serializers.CharField(required=False)
    title = serializers.CharField(required=False)
    description = serializers.CharField(required=False)
    minimum = serializers.JSONField(required=False)
    maximum = serializers.JSONField(required=False)
    enum = serializers.ListField(required=False)
    default = serializers.JSONField(required=False)

    def get_fields(self) -> dict:
        fields = super().get_fields()
        # declared here, the class doesn't exist yet when its own body is read
        fields["oneOf"] = SchemaSerializer(source="one_of", many=True, required=False)
        fields["contentMediaType"] = serializers.CharField(
            source="content_media_type", required=False
        )
        return fields

    def to_representation(self, instance: Schema) -> dict:
        representation = super().to_representation(instance)
        if representation.get("oneOf") == []:
            # JSON Schema wants at least one entry in `oneOf`. A choice without options,
            # like a layer input the user has no fitting process input for, accepts no
            # value at all, and that is what `not: {}` says
            del representation["oneOf"]
            representation["not"] = {}
        return representation


class InputDescriptionSerializer(OgcApiSerializer):
    """An input of a process. With `maxOccurs` other than 1 it takes a list of values."""

    title = serializers.CharField()
    description = serializers.CharField(required=False)
    schema = SchemaSerializer()

    def get_fields(self) -> dict:
        fields = super().get_fields()
        fields["minOccurs"] = serializers.IntegerField(source="min_occurs")
        fields["maxOccurs"] = serializers.JSONField(source="max_occurs")
        return fields


class OutputDescriptionSerializer(OgcApiSerializer):
    """An output of a process. A file output offers its formats as `oneOf`."""

    title = serializers.CharField()
    schema = SchemaSerializer()


class ProcessSerializer(BaseSerializer):
    """A process as the process list shows it, without inputs and outputs."""

    id = serializers.CharField()
    title = serializers.CharField()
    description = serializers.CharField(required=False)
    version = serializers.CharField()

    def get_fields(self) -> dict:
        fields = super().get_fields()
        fields["jobControlOptions"] = serializers.ListField(source="job_control_options")
        fields["outputTransmission"] = serializers.ListField(source="output_transmission")
        return fields


class ProcessDetailSerializer(ProcessSerializer):
    """The full description of a process with its inputs and outputs."""

    inputs = serializers.DictField(child=InputDescriptionSerializer())
    outputs = serializers.DictField(child=OutputDescriptionSerializer())


# the list of the OGC API is one document with links, it is not wrapped as list
@extend_schema_serializer(many=False)
class ProcessesSerializer(BaseSerializer):
    """The processes with the links to page through them."""

    processes = ProcessSerializer(many=True)


class StatusInfoSerializer(BaseSerializer):
    """The status of a job. `progress` is only there if the algorithm reports it."""

    type = serializers.CharField()
    status = serializers.CharField()
    message = serializers.CharField(required=False)
    progress = serializers.IntegerField(required=False)
    created = serializers.DateTimeField(required=False)
    started = serializers.DateTimeField(required=False)
    finished = serializers.DateTimeField(required=False)
    updated = serializers.DateTimeField(required=False)

    def get_fields(self) -> dict:
        fields = super().get_fields()
        fields["jobID"] = serializers.CharField(source="job_id")
        fields["processID"] = serializers.CharField(source="process_id")
        return fields


@extend_schema_serializer(many=False)
class JobsSerializer(BaseSerializer):
    """The jobs with the links to page through them."""

    jobs = StatusInfoSerializer(many=True)


class ResultsSerializer(serializers.Serializer):
    """The results are a map by output id, each a literal value or the link to a file."""

    def to_representation(self, instance: Results) -> dict:
        return {
            output_id: LinkSerializer(value).data if isinstance(value, Link) else value
            for output_id, value in instance.outputs.items()
        }


class ExceptionDocumentSerializer(OgcApiSerializer):
    """The answer of an error. An invalid execute request carries its validation errors
    in `errors`.
    """

    type = serializers.CharField()
    title = serializers.CharField(required=False)
    status = serializers.IntegerField(required=False)
    detail = serializers.CharField(required=False)
    instance = serializers.CharField(required=False)
    errors = serializers.JSONField(required=False)


class ExecuteInputsSerializer(serializers.Serializer):
    """The inputs of the execute request. They are only known at runtime, so the fields
    are built per instance from the `ProcessDetail` in the context.
    """

    field_class_by_schema_type = {
        "string": serializers.CharField,
        "boolean": serializers.BooleanField,
        "number": serializers.FloatField,
        "integer": serializers.IntegerField,
    }

    def get_fields(self) -> dict:
        process_detail: ProcessDetail = self.context["process_detail"]
        return {
            input_id: self.input_field(input_description)
            for input_id, input_description in process_detail.inputs.items()
        }

    def input_field(self, input_description: InputDescription) -> serializers.Field:
        """Builds the field for one input. A choice becomes a choice field, a multiple
        choice for an input taking several values, anything else the field of its type
        with the bounds of the schema.

        Args:
            input_description: The description of the input.

        Returns:
            The field validating the value and rendering it on the HTML page.
        """
        schema = input_description.schema
        kwargs = {
            "label": input_description.title,
            "help_text": input_description.description,
            "required": input_description.required,
        }
        if schema.default is not None:
            kwargs["initial"] = schema.default
        if schema.one_of is not None:
            # pairs and no dict, a dict would only offer its keys as titles. Each option
            # carries its value as enum of one, so the title stays next to it
            choices = [(option.enum[0], self.choice_text(option)) for option in schema.one_of]
            if input_description.multiple:
                return serializers.MultipleChoiceField(
                    choices=choices, allow_empty=not input_description.required, **kwargs
                )
            return serializers.ChoiceField(
                choices=choices, allow_blank=not input_description.required, **kwargs
            )
        if schema.minimum is not None:
            kwargs["min_value"] = schema.minimum
        if schema.maximum is not None:
            kwargs["max_value"] = schema.maximum
        return self.field_class_by_schema_type[schema.type](**kwargs)

    @staticmethod
    def choice_text(option: Schema) -> str:
        # a dropdown shows no tooltip, so the description goes right into the text
        if option.description is None:
            return option.title
        return f"{option.title} – {option.description}"


class ExecuteFormatSerializer(serializers.Serializer):
    """The format an output is asked for in, one of the media types it is offered in."""

    def __init__(self, *args, media_types: list[str], **kwargs):
        self.media_types = media_types
        super().__init__(*args, **kwargs)

    def get_fields(self) -> dict:
        return {
            "mediaType": serializers.ChoiceField(
                label=_("Media type"),
                choices=self.media_types,
                initial=self.media_types[0],
            )
        }


class ExecuteOutputSerializer(serializers.Serializer):
    """One output of the execute request."""

    def __init__(self, *args, output_description: OutputDescription, **kwargs):
        self.output_description = output_description
        super().__init__(*args, **kwargs)

    def get_fields(self) -> dict:
        return {
            # without a format the worker writes the first offered one
            "format": ExecuteFormatSerializer(
                label="",
                required=False,
                media_types=self.output_description.media_types,
            )
        }


class ExecuteOutputsSerializer(serializers.Serializer):
    """The outputs of the execute request, a format choice per file output. Built per
    instance like `ExecuteInputsSerializer`.
    """

    def get_fields(self) -> dict:
        process_detail: ProcessDetail = self.context["process_detail"]
        return {
            output_id: ExecuteOutputSerializer(
                label=output_description.title,
                required=False,
                output_description=output_description,
            )
            for output_id, output_description in process_detail.outputs.items()
            if output_description.media_types
        }

    def to_internal_value(self, data):
        # the HTML page only posts the outputs it offers, a JSON client may name any
        is_json_object = not html.is_html_input(data) and isinstance(data, Mapping)
        if is_json_object and (unknown_output_ids := set(data) - set(self.fields)):
            raise serializers.ValidationError(
                _("Unknown outputs: %s") % ", ".join(sorted(unknown_output_ids))
            )
        return super().to_internal_value(data)


class ExecuteSerializer(serializers.Serializer):
    """The execute request of a process, for JSON and for the HTML execution page."""

    inputs = ExecuteInputsSerializer(label=_("Parameters"), required=False)
    outputs = ExecuteOutputsSerializer(label=_("Output formats"), required=False)

    def create(self, validated_data) -> Execute:
        return Execute(
            inputs={
                input_id: value
                for input_id, value in validated_data.get("inputs", {}).items()
                # an input which was left empty is not passed to the process, QGIS takes
                # its default then
                if value not in (None, "", [])
            },
            outputs={
                output_id: ExecuteOutput(format=Format(media_type=output["format"]["mediaType"]))
                for output_id, output in validated_data.get("outputs", {}).items()
                if "format" in output
            },
        )

    def to_representation(self, instance: Execute) -> dict:
        return {
            "inputs": instance.inputs,
            "outputs": {
                output_id: {"format": {"mediaType": output.format.media_type}}
                for output_id, output in instance.outputs.items()
            },
        }
