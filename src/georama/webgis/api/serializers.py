from adrf import serializers
from asgiref.sync import sync_to_async
from django.conf import settings
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils.crypto import get_random_string
from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import ValidationError

from georama.core.common.serializers import (
    ObjectPermissionSerializer,
    PermissionActionSerializer,
    PngPreviewField,
)
from georama.webgis.models import Theme, UrlShortener
from georama.webgis.models.metadata import Metadata
from georama.webgis.models.wms_layer import WmsLayer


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


class ThemeSerializer(serializers.ModelSerializer):
    preview = PngPreviewField(width=250, height=250, required=False, label=_("preview"))
    metadata = MetadataSerializer()

    class Meta:
        model = Theme
        fields = [
            "id",
            "project_id",
            "public",
            "preview",
            "metadata",
        ]
        extra_kwargs = {"id": {"read_only": True}}

    @transaction.atomic
    def update(self, instance, validated_data):
        metadata_data = validated_data.pop("metadata", None)
        instance = super().update(instance, validated_data)
        if metadata_data is not None:
            self.fields["metadata"].update(instance.metadata, metadata_data)
        return instance

    async def aupdate(self, instance, validated_data):
        return await sync_to_async(self.update)(instance, validated_data)


class WmsLayerSerializer(serializers.ModelSerializer):
    metadata = MetadataSerializer()

    class Meta:
        model = WmsLayer
        fields = [
            "id",
            "datasource_id",
            "extent_wgs84",
            "is_queryable",
            "metadata",
        ]
        extra_kwargs = {"id": {"read_only": True}}


class ThemePermissionSerializer(serializers.Serializer):
    can_view = serializers.BooleanField()
    can_create = serializers.BooleanField()
    can_update = serializers.BooleanField()
    can_delete = serializers.BooleanField()


class ThemeObjectPermissionSerializer(ObjectPermissionSerializer):
    entity_permissions = ThemePermissionSerializer()
    inherited_permissions = ThemePermissionSerializer()


class ThemePermissionActionSerializer(PermissionActionSerializer):
    action = serializers.ChoiceField(
        choices=[(key, value[2]) for key, value in Theme.ACTION_MAP.items()]
    )


class UrlShortenerCreateSerializer(serializers.ModelSerializer):
    short_url = serializers.SerializerMethodField()

    class Meta:
        model = UrlShortener
        fields = ["url", "short_url"]
        extra_kwargs = {"url": {"write_only": True}}

    def get_short_url(self, obj):
        return reverse("webgis:short-detail", kwargs={"pk": obj.pk})

    def validate_url(self, value):
        if not value.startswith(settings.WEBGISURL):
            raise ValidationError("Invalid URL.")
        return value

    def create(self, validated_data):
        while True:
            try:
                return UrlShortener.objects.create(id=get_random_string(length=6), **validated_data)
            except IntegrityError:
                continue


class UrlShortenerRetrieveSerializer(serializers.ModelSerializer):
    long_url = serializers.CharField(source="url")

    class Meta:
        model = UrlShortener
        fields = ["long_url"]
