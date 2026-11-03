from adrf import serializers
from django.utils.translation import gettext_lazy as _
from rest_framework.serializers import PrimaryKeyRelatedField

from georama.core.common.serializers import (
    NestedUpdateMixin,
    ObjectPermissionSerializer,
    PermissionActionSerializer,
)
from georama.maps.models import Metadata, WmsLayer


class MetadataSerializer(serializers.ModelSerializer):
    class Meta:
        model = Metadata
        fields = [
            "id",
            "title",
            "description",
            "license",
            "fees",
            "access_constraints",
        ]
        extra_kwargs = {"id": {"read_only": True}}


class WmsLayerSerializer(NestedUpdateMixin, serializers.ModelSerializer):
    nested_update_fields = ("metadata",)
    metadata = MetadataSerializer()
    datasource = PrimaryKeyRelatedField(read_only=True)

    class Meta:
        model = WmsLayer
        fields = [
            "id",
            "public",
            "queryable",
            "datasource",
            "extent_wgs84",
            "is_queryable",
            "metadata",
        ]
        extra_kwargs = {"id": {"read_only": True}}


class PreviewGeneratorResult(serializers.Serializer):
    layer_id = serializers.UUIDField(
        read_only=True, help_text=_("UUID (primary key) of layer entity")
    )


class PreviewGeneratorBulkResult(serializers.Serializer):
    results = PreviewGeneratorResult(
        many=True,
        read_only=True,
        help_text=_("Collection of the layers previews were generated for."),
    )
    failed = PreviewGeneratorResult(
        many=True,
        read_only=True,
        help_text=_("Collection of the layers previews could not be generated for."),
    )


class PreviewGeneratorInput(serializers.Serializer):
    layer_ids = serializers.ListField(
        child=serializers.UUIDField(),
        required=True,
        help_text=_("UUIDs (primary keys) of layer entities"),
    )


class PublishFromDatasourceInput(serializers.Serializer):
    pk = serializers.UUIDField(
        required=True,
        help_text=_("UUIDs (primary key) of the datasource the layer should be published from."),
    )


class WmsLayerPermissionSerializer(serializers.Serializer):
    can_view = serializers.BooleanField()


class WmsLayerObjectPermissionSerializer(ObjectPermissionSerializer):
    entity_permissions = WmsLayerPermissionSerializer()
    inherited_permissions = WmsLayerPermissionSerializer()


class WmsLayerPermissionActionSerializer(PermissionActionSerializer):
    action = serializers.ChoiceField(
        choices=[(key, value[2]) for key, value in WmsLayer.ACTION_MAP.items()]
    )
