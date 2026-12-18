import pytest
from guardian.shortcuts import assign_perm
from rest_framework import status
from rest_framework.test import APIClient

from georama.core.factories import GroupFactory, MembershipFactory, UserFactory
from georama.integration.factories import ProjectFactory
from georama.webgis.factories import MetadataFactory, ThemeFactory
from georama.webgis.models.theme import ThemeUserObjectPermission


@pytest.fixture
def group():
    group = GroupFactory.create()
    yield group
    group.delete()


@pytest.fixture
def admin_client(admin_user, admin_user_name, admin_password):
    client = APIClient()
    client.login(username=admin_user_name, password=admin_password)
    yield client


def permissions_path(theme):
    return f"/webgis/manage/themes/{theme.pk}/permissions"


class TestPermissionsJsonRepresentation:
    @pytest.mark.django_db
    def test_groups_have_no_inherited_permissions(
        self, admin_client, global_webgis_theme_public, group
    ):
        response = admin_client.get(
            permissions_path(global_webgis_theme_public),
            {"f": "json", "entity": "groups"},
            SERVER_NAME="localhost",
        )
        assert response.status_code == status.HTTP_200_OK
        rows = response.json()["results"]
        assert rows
        assert all("inherited_permissions" not in row for row in rows)

    @pytest.mark.django_db
    def test_users_have_inherited_permissions(
        self, admin_client, global_webgis_theme_public, user_with_membership_global
    ):
        response = admin_client.get(
            permissions_path(global_webgis_theme_public),
            {"f": "json", "entity": "users"},
            SERVER_NAME="localhost",
        )
        assert response.status_code == status.HTTP_200_OK
        rows = response.json()["results"]
        assert rows
        # one entry per permission of the theme, the user is in no group which has any
        assert all(
            row["inherited_permissions"]
            == {"can_view": False, "can_create": False, "can_update": False, "can_delete": False}
            for row in rows
        )

    @pytest.mark.django_db
    def test_users_of_a_global_theme(
        self,
        admin_client,
        global_webgis_theme_public,
        user_with_membership_global,
        membership_non_public_organisation,
    ):
        # a user who is member of another organisation only
        other_user = UserFactory.create(username="otto", is_staff=False, is_superuser=False)
        other_user.memberships.add(membership_non_public_organisation)
        # a user who is member of no organisation, e.g. after the first login through an
        # identity provider
        UserFactory.create(username="nora", is_staff=False, is_superuser=False)
        response = admin_client.get(
            permissions_path(global_webgis_theme_public),
            {"f": "json", "entity": "users"},
            SERVER_NAME="localhost",
        )
        assert response.status_code == status.HTTP_200_OK
        offered_users = [row["entity_name"] for row in response.json()["results"]]
        # the global member is offered, and so is the user without membership, with
        # global public access they reach the global organisation as well
        assert user_with_membership_global.username in offered_users
        assert "nora" in offered_users
        # the member of another organisation is not
        assert "otto" not in offered_users


@pytest.fixture
def organisation_theme(organisation_non_public_access):
    project = ProjectFactory.create(organisation=organisation_non_public_access)
    theme = ThemeFactory.create(
        project=project, public=False, metadata=MetadataFactory.create(title="Organisation Theme")
    )
    yield theme
    theme.delete()
    project.delete()


def organisation_users(admin_client, theme, organisation):
    """Names of the users offered on the permission page of the theme."""
    response = admin_client.get(
        permissions_path(theme),
        {"f": "json", "entity": "users"},
        SERVER_NAME=f"{organisation.domain}.localhost",
    )
    assert response.status_code == status.HTTP_200_OK
    return [row["entity_name"] for row in response.json()["results"]]


class TestUsersOfAnOrganisationTheme:
    @pytest.mark.django_db
    def test_permissions_offers_members_of_the_organisation_only(
        self, admin_client, organisation_theme, organisation_non_public_access, user
    ):
        MembershipFactory.create(user=user, organisation=organisation_non_public_access)
        other_user = UserFactory.create(username="otto", is_staff=False, is_superuser=False)
        MembershipFactory.create(user=other_user, organisation=None)

        offered = organisation_users(
            admin_client, organisation_theme, organisation_non_public_access
        )

        assert user.username in offered
        assert other_user.username not in offered

    @pytest.mark.django_db
    @pytest.mark.xfail(
        strict=True,
        reason="Pending members are offered like active ones, without being marked as pending",
    )
    def test_does_not_offer_pending_members(
        self, admin_client, organisation_theme, organisation_non_public_access, user
    ):
        MembershipFactory.create(
            user=user, organisation=organisation_non_public_access, is_active=False
        )

        offered = organisation_users(
            admin_client, organisation_theme, organisation_non_public_access
        )

        assert user.username not in offered


class TestLeftoverPermissionsOfFormerMembers:
    @pytest.fixture
    def former_member(self, user, organisation_theme, organisation_non_public_access):
        membership = MembershipFactory.create(
            user=user, organisation=organisation_non_public_access
        )
        assign_perm("view_published_theme", user, organisation_theme)
        membership.delete()
        return user

    @pytest.mark.django_db
    def test_leftover_permission_does_not_open_a_non_public_organisation(
        self, former_member, user_password, organisation_non_public_access
    ):
        client = APIClient()
        client.login(username=former_member.username, password=user_password)
        response = client.get(
            "/webgis/themes",
            {"f": "json"},
            SERVER_NAME=f"{organisation_non_public_access.domain}.localhost",
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    @pytest.mark.django_db
    @pytest.mark.xfail(
        strict=True,
        reason="Permissions outlive the membership and can't be seen or cleaned up from the "
        "permission pages, which show only users with a Membership",
    )
    def test_deleting_a_membership_removes_the_permissions_in_that_organisation(
        self, former_member
    ):
        assert not ThemeUserObjectPermission.objects.filter(user=former_member).exists()
