import pytest
from guardian.core import ObjectPermissionChecker
from guardian.shortcuts import assign_perm

from georama.features.factories import FeatureLayerFactory, MetadataFactory
from georama.features.views.pygeoapi import PygeoapiServer


class TestOgrLayerWritePermissions:
    """The OGR provider of pygeoapi only reads, so a layer on an OGR datasource is never
    writable, whatever the user was granted.
    """

    @pytest.mark.django_db
    def test_ogr_layer_grants_no_write(
        self, user_with_membership_global, global_geometryless_vector
    ):
        # the geometryless lookup table comes from an OGR datasource
        feature_layer = FeatureLayerFactory.create(
            public=False,
            datasource=global_geometryless_vector,
            metadata=MetadataFactory.create(title="Global NonPublic OGR"),
        )
        # the user holds every write permission on the layer
        for perm in (
            "view_objects_on_published_layer",
            "create_objects_on_published_layer",
            "update_objects_on_published_layer",
            "delete_objects_on_published_layer",
        ):
            assign_perm(perm, user_with_membership_global, feature_layer)
        permission_checker = ObjectPermissionChecker(user_with_membership_global)
        # still nothing is granted, so neither the `Allow` header nor the spec offers a write
        assert PygeoapiServer().granted_write_perms(feature_layer, permission_checker) == set()
        # and the provider is not configured as editable
        assert not PygeoapiServer().is_editable(feature_layer, permission_checker)
