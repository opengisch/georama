import base64
import binascii
import struct

from adrf import serializers
from asgiref.sync import sync_to_async
from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import ValidationError
from rest_framework.fields import Field, empty

User = get_user_model()


class PngPreviewField(Field):
    PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
    DATA_URL_PREFIX = "data:image/png;base64,"

    def __init__(self, width: int, height: int, **kwargs):
        self.width = width
        self.height = height
        super().__init__(**kwargs)

    def get_value(self, dictionary):
        value = super().get_value(dictionary)
        # an empty form input means something went wrong, we keep the old one
        if value == "":
            return empty
        return value

    def to_representation(self, value):
        return f"{self.DATA_URL_PREFIX}{base64.b64encode(bytes(value)).decode()}"

    def to_internal_value(self, data):
        if not isinstance(data, str) or not data.startswith(self.DATA_URL_PREFIX):
            raise ValidationError(_("The preview must be a PNG image."))
        try:
            image = base64.b64decode(data.removeprefix(self.DATA_URL_PREFIX), validate=True)
        except binascii.Error as error:
            raise ValidationError(_("The preview image could not be decoded.")) from error
        if not image.startswith(self.PNG_SIGNATURE) or len(image) < 24:
            raise ValidationError(_("The preview must be a PNG image."))
        # the PNG header chunk (IHDR) directly follows the signature and holds the dimensions
        width, height = struct.unpack(">II", image[16:24])
        if (width, height) != (self.width, self.height):
            raise ValidationError(
                _("The preview must be %(width)s×%(height)s pixels.")
                % {"width": self.width, "height": self.height}
            )
        return image


class NestedUpdateMixin:
    """Lets a model serializer update its writable nested serializers together with the
    instance itself.

    DRF refuses nested writes on purpose, it can't know how the related objects belong
    to the instance. Here they always hang on an attribute of the same name, so the
    mixin hands each nested part to the update of its own serializer field and nobody
    has to write the same update method in every app again.

    Attributes:
        nested_update_fields: The names of the nested serializer fields which are
            updated on the related object behind the attribute of the same name.
    """

    nested_update_fields: tuple[str, ...] = ()

    @transaction.atomic
    def update(self, instance, validated_data):
        """Updates the instance and then the related objects of the nested fields, all
        in one transaction so a failing nested part doesn't leave a half saved form.

        Args:
            instance: The model instance which is updated.
            validated_data: The validated data including the nested parts.

        Returns:
            The updated instance.
        """
        # the nested parts have to leave validated_data before the default update
        # runs, otherwise it trips over them like plain DRF does
        nested_data = {name: validated_data.pop(name, None) for name in self.nested_update_fields}
        instance = super().update(instance, validated_data)
        for name, data in nested_data.items():
            # a partial update which didn't send this part leaves it alone
            if data is not None:
                # for many=True fields the attribute is the related manager, the list
                # serializer of that field has to know how to deal with it
                self.fields[name].update(getattr(instance, name), data)
        return instance

    async def aupdate(self, instance, validated_data):
        """Async entry point used by adrf, it runs the sync update in a thread since
        transaction.atomic doesn't work in an async context.

        Args:
            instance: The model instance which is updated.
            validated_data: The validated data including the nested parts.

        Returns:
            The updated instance.
        """
        return await sync_to_async(self.update)(instance, validated_data)


class ObjectPermissionSerializer(serializers.Serializer):
    permission_time_created = serializers.DateTimeField(allow_null=True, format=None)
    entity_name = serializers.CharField(read_only=True)
    entity_id = serializers.CharField(read_only=True)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        return self.drop_empty_inherited_permissions(data)

    async def ato_representation(self, instance):
        # this has to be overwritten to async JSNO renders the same content
        # by the serializer
        data = await super().ato_representation(instance)
        return self.drop_empty_inherited_permissions(data)

    @staticmethod
    def drop_empty_inherited_permissions(data):
        if data.get("inherited_permissions", None) is None:
            data.pop("inherited_permissions", None)
        return data


class PermissionActionSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=[])
    users = serializers.ListField(
        child=serializers.UUIDField(),
        default=list,
    )
    groups = serializers.ListField(
        child=serializers.IntegerField(),
        default=list,
    )


class BulkActionSerializer(serializers.Serializer):
    """Validates a bulk action request against the actions passed as context
    `bulk_actions`. The validated `action` is the matching bulk action itself.

    The choices are set per instance, so each viewset only accepts the actions it was
    configured with and nobody has to overwrite this serializer for that.
    """

    action = serializers.ChoiceField(choices=[])
    ids = serializers.ListField(child=serializers.CharField(), allow_empty=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.bulk_actions = {
            bulk_action.name: bulk_action for bulk_action in self.context["bulk_actions"]
        }
        self.fields["action"].choices = list(self.bulk_actions)

    def validate_action(self, value):
        return self.bulk_actions[value]
