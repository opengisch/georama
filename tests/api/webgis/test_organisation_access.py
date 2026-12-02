"""Organisation access (gate 1: membership) and theme visibility (gate 2: object
permissions) are independent: a public theme doesn't open a non-public organisation and
a public organisation doesn't open its non-public themes.
"""

from collections.abc import Callable
from dataclasses import dataclass

import pytest
from django.test import Client
from guardian.shortcuts import assign_perm
from rest_framework import status
from xsdata.formats.dataclass.parsers import XmlParser

from georama.core.factories import MembershipFactory, OrganisationFactory
from georama.core.models import Organisation
from georama.integration.factories import ProjectFactory
from georama.maps.interfaces.ogc.wms_1_3_0.capabilities.capabilities_1_3_0 import WmsCapabilities
from georama.webgis.factories import WmsLayerFactory
from georama.webgis.models import WmsLayer

WMS_CAPABILITIES_URL = "/webgis/ows?SERVICE=WMS&REQUEST=GETCAPABILITIES&VERSION=1.3.0"


@dataclass
class OrganisationContent:
    organisation: Organisation
    public_layer: WmsLayer
    non_public_layer: WmsLayer

    @property
    def server_name(self) -> str:
        return f"{self.organisation.domain}.localhost"

    @property
    def public_theme(self):
        return self.public_layer.theme

    @property
    def non_public_theme(self):
        return self.non_public_layer.theme


def create_content(domain: str, public_access: bool) -> OrganisationContent:
    organisation = OrganisationFactory.create(domain=domain, public_access=public_access)
    project = ProjectFactory.create(organisation=organisation)
    public_layer = WmsLayerFactory(
        theme__project=project,
        theme__public=True,
        datasource__project=project,
    )
    non_public_layer = WmsLayerFactory(
        theme__project=project,
        theme__public=False,
        datasource__project=project,
    )
    return OrganisationContent(
        organisation,
        public_layer=public_layer,
        non_public_layer=non_public_layer,
    )


@pytest.fixture
def public_organisation():
    content = create_content("pub", public_access=True)
    yield content
    content.organisation.delete()


@pytest.fixture
def non_public_organisation():
    content = create_content("priv", public_access=False)
    yield content
    content.organisation.delete()


@pytest.fixture
def logged_in_client(user, user_password):
    client = Client()
    client.login(username=user.username, password=user_password)
    return client


def theme_ids(client: Client, content: OrganisationContent) -> set[str]:
    response = client.get("/webgis/themes", {"f": "json"}, SERVER_NAME=content.server_name)
    assert response.status_code == status.HTTP_200_OK
    return {row["id"] for row in response.json()["results"]}


def wms_layer_ids(client: Client, content: OrganisationContent) -> set[str]:
    response = client.get(WMS_CAPABILITIES_URL, SERVER_NAME=content.server_name)
    assert response.status_code == status.HTTP_200_OK
    capabilities = XmlParser().from_bytes(response.content, WmsCapabilities)
    return {layer.name.value for layer in capabilities.capability.layer.layer}


@dataclass
class Listing:
    """What a client can look at: the themes of the API or the layers of the WMS."""

    fetch: Callable[[Client, OrganisationContent], set[str]]
    id_of: Callable[[object], str]

    def expected(self, *layers) -> set[str]:
        return {self.id_of(layer) for layer in layers}


@pytest.fixture(
    params=[
        Listing(theme_ids, lambda layer: str(layer.theme.id)),
        Listing(wms_layer_ids, lambda layer: str(layer.id)),
    ],
    ids=["themes-api", "wms-capabilities"],
)
def listing(request) -> Listing:
    return request.param


@pytest.mark.django_db
class TestPublicThemeInNonPublicOrganisation:
    @pytest.mark.parametrize("path", ["/webgis/themes?f=json", WMS_CAPABILITIES_URL])
    def test_anonymous_is_sent_to_login(self, non_public_organisation, path):
        response = Client().get(path, SERVER_NAME=non_public_organisation.server_name)
        assert response.status_code == status.HTTP_302_FOUND

    @pytest.mark.parametrize("path", ["/webgis/themes?f=json", WMS_CAPABILITIES_URL])
    def test_non_member_is_denied(self, logged_in_client, non_public_organisation, path):
        response = logged_in_client.get(path, SERVER_NAME=non_public_organisation.server_name)
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_member_sees_the_public_theme_only(
        self, logged_in_client, user, non_public_organisation, listing
    ):
        MembershipFactory.create(user=user, organisation=non_public_organisation.organisation)
        assert listing.fetch(logged_in_client, non_public_organisation) == listing.expected(
            non_public_organisation.public_layer
        )


@pytest.mark.django_db
class TestNonPublicThemeInPublicOrganisation:
    def test_anonymous_sees_the_public_theme_only(self, public_organisation, listing):
        assert listing.fetch(Client(), public_organisation) == listing.expected(
            public_organisation.public_layer
        )

    def test_non_member_sees_the_public_theme_only(
        self, logged_in_client, public_organisation, listing
    ):
        assert listing.fetch(logged_in_client, public_organisation) == listing.expected(
            public_organisation.public_layer
        )

    def test_member_without_permission_sees_the_public_theme_only(
        self, logged_in_client, user, public_organisation, listing
    ):
        MembershipFactory.create(user=user, organisation=public_organisation.organisation)
        assert listing.fetch(logged_in_client, public_organisation) == listing.expected(
            public_organisation.public_layer
        )

    def test_non_member_with_permission_sees_the_public_theme_only(
        self, logged_in_client, user, public_organisation, listing
    ):
        assign_perm("view_published_theme", user, public_organisation.non_public_theme)
        assert listing.fetch(logged_in_client, public_organisation) == listing.expected(
            public_organisation.public_layer
        )

    def test_active_member_with_permission_sees_the_non_public_theme(
        self, logged_in_client, user, public_organisation, listing
    ):
        MembershipFactory.create(user=user, organisation=public_organisation.organisation)
        assign_perm("view_published_theme", user, public_organisation.non_public_theme)
        assert listing.fetch(logged_in_client, public_organisation) == listing.expected(
            public_organisation.public_layer,
            public_organisation.non_public_layer,
        )

    def test_inactive_member_with_permission_sees_the_public_theme_only(
        self, logged_in_client, user, public_organisation, listing
    ):
        MembershipFactory.create(
            user=user, organisation=public_organisation.organisation, is_active=False
        )
        assign_perm("view_published_theme", user, public_organisation.non_public_theme)
        assert listing.fetch(logged_in_client, public_organisation) == listing.expected(
            public_organisation.public_layer
        )
