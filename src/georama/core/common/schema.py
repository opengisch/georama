from drf_spectacular.openapi import AutoSchema


class GeoramaAutoSchema(AutoSchema):
    """Teaches drf-spectacular the async viewsets of adrf. It lives in its own module,
    the schema views resolve `DEFAULT_SCHEMA_CLASS` while they are imported and a module
    which imports them would end in a circular import.
    """

    def _is_list_view(self, serializer=None) -> bool:
        # adrf routes async viewsets to `alist`, drf-spectacular only knows `list`. Without
        # this the list is named like the detail and documented as a single object
        if getattr(self.view, "action", None) == "alist":
            return True
        return super()._is_list_view(serializer)
