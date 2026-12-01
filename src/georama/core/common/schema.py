from drf_spectacular.openapi import AutoSchema


# own module, the schema views resolve `DEFAULT_SCHEMA_CLASS` while they are imported
class GeoramaAutoSchema(AutoSchema):
    def _is_list_view(self, serializer=None) -> bool:
        # adrf routes async viewsets to `alist`, drf-spectacular only knows `list`
        if getattr(self.view, "action", None) == "alist":
            return True
        return super()._is_list_view(serializer)
