import json
import logging
import uuid
from pathlib import Path
from typing import Literal

from django.core.exceptions import ObjectDoesNotExist
from django.db import models
from django.utils.translation import gettext_lazy as _
from flytower.interface.common import BBox, Crs, Style
from flytower.interface.exporter.extract import Custom as FlytowerCustom
from flytower.interface.exporter.extract import DataSource
from flytower.interface.exporter.extract import Field as FlytowerField
from flytower.interface.exporter.extract import Raster as FlytowerRaster
from flytower.interface.exporter.extract import Vector as FlytowerVector
from flytower.interface.job.common.input import JobLayer
from xsdata.formats.dataclass.parsers import DictDecoder
from xsdata.formats.dataclass.parsers.config import ParserConfig
from xsdata.formats.dataclass.serializers import DictEncoder

from georama.core.common.managers import OrganisationalManager
from georama.integration.managers.datasource import DatasourceManager, VectorManager
from georama.integration.models.project import Project


class Datasource(models.Model):
    ORGANISATION_FIELD_NAME = "project__organisation"

    class Meta:
        verbose_name = _("datasource")
        verbose_name_plural = _("datasources")
        unique_together = (
            "qgis_layer_id",
            "project",
        )

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        help_text=_("Identifier of the datasource."),
    )
    qgis_layer_id = models.CharField(
        max_length=1000,
        help_text=_("Layer identifier from the source QGIS project."),
        verbose_name=_("QGIS layer ID"),
    )
    name = models.CharField(
        max_length=1000, help_text=_("Name of the datasource."), verbose_name=_("name")
    )
    bbox = models.CharField(
        max_length=1000,
        null=True,
        blank=True,
        help_text=_("Bounding box of the datasource in the source coordinate reference system."),
        verbose_name=_("bounding box"),
    )
    bbox_wgs84 = models.CharField(
        max_length=1000,
        null=True,
        blank=True,
        help_text=_("Bounding box of the datasource transformed to WGS84."),
        verbose_name=_("bounding box (WGS 84)"),
    )
    source = models.JSONField(
        default=dict,
        help_text=_("Source configuration and connection metadata of the datasource."),
        verbose_name=_("source"),
    )
    styles = models.JSONField(
        default=list,
        help_text=_("Rendered style definitions associated with this datasource."),
        verbose_name=_("styles"),
    )
    driver = models.CharField(
        max_length=50,
        help_text=_("Provider driver name used to access the datasource."),
        verbose_name=_("driver"),
    )
    crs = models.JSONField(
        default=dict,
        null=True,
        help_text=_("Coordinate reference system of the datasource."),
        verbose_name=_("CRS"),
    )
    is_spatial = models.BooleanField(
        default=True,
        help_text=_("Whether the datasource has geometries."),
        verbose_name=_("is spatial"),
    )
    minimum_scale = models.FloatField(
        null=True,
        help_text=_("Minimum scale at which the datasource is visible."),
        verbose_name=_("minimum scale"),
    )
    maximum_scale = models.FloatField(
        null=True,
        help_text=_("Maximum scale at which the datasource is visible."),
        verbose_name=_("maximum scale"),
    )
    preview = models.BinaryField(
        null=True,
        blank=True,
        help_text=_("Preview image of the datasource."),
        verbose_name=_("preview"),
    )
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="datasources",
        help_text=_("Project the datasource belongs to."),
        verbose_name=_("project"),
    )

    objects = DatasourceManager()

    def __str__(self):
        return self.name

    @property
    def get_parser_config(self):
        return ParserConfig(fail_on_unknown_attributes=False, fail_on_unknown_properties=False)

    @property
    def source_to_flytower(self) -> DataSource:
        # TODO: Implement an ENV Django app to manipulate datasources in a hookable way
        datasource = DictDecoder(config=self.get_parser_config).decode(self.source, DataSource)
        return datasource

    @property
    def crs_to_flytower(self) -> Crs | None:
        if not self.crs:
            # geometryless datasources have no CRS
            return None
        return DictDecoder(config=self.get_parser_config).decode(self.crs, Crs)

    @property
    def bbox_to_list(self) -> list | None:
        if not self.bbox:
            # geometryless datasources have no bbox
            return None
        return BBox.from_string(self.bbox).to_list()

    @property
    def bbox_2d_string(self) -> str | None:
        if not self.bbox:
            return None
        return BBox.from_string(self.bbox).to_2d_string()

    def get_default_style(self) -> Style:
        default_style_name = "default"
        styles = self.styles_to_flytower
        for style in styles:
            if style.name == default_style_name:
                return style
        if len(styles) > 0:
            first_style = styles[0]
            logging.debug(
                f"Requested style name for layer '{self.name}'"
                f"was {default_style_name} "
                f"but this is not in the available styles,"
                f"we choose the first available style "
                f"instead which is '{first_style.name}'"
            )
            return first_style
        else:
            logging.debug(f"No styles found for layer '{self.name}'")

    @property
    def styles_to_flytower(self) -> list[Style]:
        return DictDecoder(config=self.get_parser_config).decode(self.styles, list[Style])

    def to_flytower_job_layer(
        self,
        identifier: str | None = None,
        name: str | None = None,
        style_name: str | None = None,
    ) -> JobLayer:
        """Convert datasource to Flytower job layer for rendering. Publishing layers (WMS layer,
        process input) pass their own identifier and name, without them the datasource
        speaks for itself.

        Args:
            identifier: The id Flytower knows the layer by, the datasource id if not given.
            name: The name of the layer, the datasource name if not given.
            style_name: The style to render with, the default style if not given.

        Returns:
            The layer as Flytower loads it.
        """
        source_definition = self.source_to_flytower.definition
        if style_name is not None:
            style = self.get_style_by_name(style_name)
        else:
            style = self.get_default_style()
        return JobLayer(
            id=identifier if identifier is not None else str(self.id),
            name=name if name is not None else self.name,
            source=json.dumps(source_definition.to_qgis_decoded_uri),  # noqa: F821
            driver=self.driver,
            style=style,
            remote=source_definition.remote,
            folder_name=str(
                Path(self.project.organisation_folder) / Path(self.project.path).parent
            ),
        )

    @property
    def type(self) -> Literal["vector", "raster", "custom"]:
        for name in ["vector", "raster", "custom"]:
            try:
                getattr(self, name)
                return name
            except ObjectDoesNotExist:
                pass
        raise LookupError("Datasource is stale")

    @property
    def icon(self):
        match self.type:
            case "vector" if not self.is_spatial:
                return "fa fa-table"
            case "vector":
                return "fa fa-bezier-curve"
            case "raster":
                return "fa fa-th"
            case "custom":
                return "fa fa-asterisk"
            case _:
                return "fa fa-question"

    @staticmethod
    async def set_common_values_from_flytower(
        flytower_object: FlytowerVector | FlytowerRaster | FlytowerCustom,
        db_objct: "Vector|Raster|Custom",
    ):
        db_objct.name = flytower_object.title
        db_objct.bbox = flytower_object.bbox.to_string() if flytower_object.bbox else None
        db_objct.bbox_wgs84 = (
            flytower_object.bbox_wgs84.to_string() if flytower_object.bbox_wgs84 else None
        )
        db_objct.styles = DictEncoder().encode(flytower_object.styles)
        db_objct.source = DictEncoder().encode(flytower_object.source)
        db_objct.driver = flytower_object.driver
        db_objct.qgis_layer_id = flytower_object.id
        db_objct.crs = DictEncoder().encode(flytower_object.crs) if flytower_object.crs else None
        db_objct.is_spatial = flytower_object.is_spatial
        db_objct.minimum_scale = flytower_object.minimum_scale
        db_objct.maximum_scale = flytower_object.maximum_scale

    @property
    def extent_in_axis_order(self) -> BBox:
        """The extent in the axis order of its crs, as WMS 1.3.0 expects it for BBOX and
        BoundingBox (e.g. lat/lon for EPSG:4326). The stored extent is always x/y as Flytower
        delivers it.
        """
        extent = BBox.from_string(self.bbox)
        if not self.crs_to_flytower.axis_inverted:
            return extent
        return BBox(
            x_min=extent.y_min,
            y_min=extent.x_min,
            z_min=extent.z_min,
            x_max=extent.y_max,
            y_max=extent.x_max,
            z_max=extent.z_max,
        )


class Vector(Datasource):
    class Meta:
        verbose_name = _("vector")
        verbose_name_plural = _("vectors")

    objects = VectorManager()

    geometry_type_simple = models.CharField(
        max_length=1000,
        null=True,
        blank=True,
        help_text=_(
            "Simplified geometry type of the vector datasource (eg. point, line, polygon)."
        ),
        verbose_name=_("geometry type"),
    )
    geometry_type_wkb = models.CharField(
        max_length=1000,
        null=True,
        blank=True,
        help_text=_("Geometry type of the vector datasource."),
        verbose_name=_("geometry type (WKB)"),
    )

    @property
    def primary_key_field_name(self) -> str | None:
        for vector_field in self.fields.all():
            if vector_field.definition and vector_field.field_definition_flytower.is_primary_key:
                return vector_field.name
        return None

    async def set_values_from_flytower(self, flytower_object: FlytowerVector):
        await self.set_common_values_from_flytower(flytower_object, self)
        self.geometry_type_simple = flytower_object.geometry_type_simple
        self.geometry_type_wkb = flytower_object.geometry_type_wkb


class VectorField(models.Model):
    ORGANISATION_FIELD_NAME = "datasource__project__organisation"

    class Meta:
        unique_together = (
            "name",
            "datasource",
        )
        verbose_name = _("field")
        verbose_name_plural = _("fields")

    id = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        help_text=_("Identifier of the field."),
    )
    name = models.CharField(
        max_length=1000,
        help_text=_("Original field name from the source datasource."),
        verbose_name=_("name"),
    )
    type = models.CharField(
        max_length=1000,
        help_text=_("Original data type from the source datasource."),
        verbose_name=_("type"),
    )
    is_primary_key = models.BooleanField(
        default=False,
        help_text=_("Whether this field is the datasource primary key."),
        verbose_name=_("primary key"),
    )
    type_wfs = models.CharField(
        max_length=1000,
        help_text=_("Field datatype exposed through WFS."),
        verbose_name=_("WFS type"),
    )
    type_oapif = models.CharField(
        max_length=1000,
        help_text=_("Field datatype exposed through OGC API Features."),
        verbose_name=_("OAPIF type"),
    )
    type_oapif_format = models.CharField(
        null=True,
        max_length=1000,
        help_text=_("Output format for the OGC API Features field type."),
        verbose_name=_("OAPIF format"),
    )
    alias = models.CharField(
        max_length=1000, help_text=_("Human-readable field label."), verbose_name=_("alias")
    )
    comment = models.CharField(
        max_length=1000,
        help_text=_("Comment or description of the field."),
        verbose_name=_("comment"),
    )
    nullable = models.BooleanField(
        default=True,
        help_text=_("Whether this field can store null values."),
        verbose_name=_("nullable"),
    )
    length = models.IntegerField(null=True, help_text=_("...."), verbose_name=_("length"))
    precision = models.IntegerField(
        null=True, help_text=_("Numeric precision."), verbose_name=_("precision")
    )
    datasource = models.ForeignKey(
        Vector,
        on_delete=models.CASCADE,
        help_text=_("Vector datasource this field belongs to."),
        related_name="fields",
        verbose_name=_("datasource"),
    )
    definition = models.JSONField(
        blank=True,
        help_text=_("The JSON definition as defined by the Flytower intreface dataclasses"),
        default=dict,
    )

    objects = OrganisationalManager()

    def __str__(self):
        return f"{self.alias} ({self.name})"

    @property
    def field_definition_flytower(self) -> FlytowerField:
        config = ParserConfig(fail_on_unknown_attributes=False, fail_on_unknown_properties=False)
        return DictDecoder(config).decode(self.definition, FlytowerField)

    def set_definition_from_flytower(self, field: FlytowerField):
        self.definition = DictEncoder().encode(field)

    async def set_values_from_flytower(self, flytower_object: FlytowerField):
        self.name = flytower_object.name
        self.type = flytower_object.type
        self.is_primary_key = flytower_object.is_primary_key
        self.type_wfs = flytower_object.type_wfs
        self.type_oapif = flytower_object.type_oapif
        self.type_oapif_format = flytower_object.type_oapif_format
        self.alias = flytower_object.alias
        self.comment = flytower_object.comment
        self.nullable = flytower_object.nullable
        self.length = flytower_object.length
        self.precision = flytower_object.precision
        self.set_definition_from_flytower(flytower_object)


class Raster(Datasource):
    class Meta:
        verbose_name = _("raster")
        verbose_name_plural = _("rasters")

    objects = OrganisationalManager()

    async def set_values_from_flytower(self, flytower_object: FlytowerRaster):
        await self.set_common_values_from_flytower(flytower_object, self)


class Custom(Datasource):
    class Meta:
        verbose_name = _("custom")
        verbose_name_plural = _("custom")

    objects = OrganisationalManager()

    async def set_values_from_flytower(self, flytower_object: FlytowerCustom):
        await self.set_common_values_from_flytower(flytower_object, self)
