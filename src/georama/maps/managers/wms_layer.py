from django.db import models

from georama.core.common.managers import PublicOrProtectedManager
from georama.core.common.querysets import OrganisationalQuerySet
from georama.core.models import Organisation


class WmsLayerManager(PublicOrProtectedManager):
    def get_queryset(self) -> models.QuerySet:
        """Always prefetch bound fields to reduce queries.

        Returns:
            the filtered QuerySet
        """
        return (
            super()
            .get_queryset()
            .prefetch_related(
                "metadata",
                "datasource",
                "datasource__vector",
                "datasource__raster",
                "datasource__custom",
            )
        )

    def accessible_layers_queryable(
        self,
        organisation: Organisation | None,
        user,
        perms: list[str],
        layer_names: list[str] | None = None,
        include_public: bool = True,
    ) -> OrganisationalQuerySet:
        qs = super().accessible_objects(organisation, user, perms, layer_names, include_public)
        return (
            qs.filter(datasource__vector__isnull=False)
            .filter(datasource__is_spatial=True)
            .filter(queryable=True)
        )
