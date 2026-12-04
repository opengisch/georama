import json
from unittest.mock import patch

import pytest
from django.test import Client
from rest_framework.status import HTTP_200_OK, HTTP_403_FORBIDDEN

from georama.features.models import FeatureLayer


class TestPygeoapiServer:
    url = "/features/api"

    @pytest.mark.django_db
    def test_anonymous_can_access_public_collections_on_spec(
        self, client, global_feature_layer_public, global_feature_layer_nonpublic
    ):
        assert FeatureLayer.objects.count() == 2
        response = client.get(f"{self.url}/openapi?f=json")
        response = json.loads(response.content)
        assert f"/collections/{global_feature_layer_public.identifier}" in response["paths"]
        assert f"/collections/{global_feature_layer_nonpublic.identifier}" not in response["paths"]

    @pytest.mark.django_db
    def test_permitted_user_can_access_permitted_collections_on_spec(
        self,
        client,
        global_feature_layer_public,
        global_feature_layer_nonpublic,
        user_with_membership_global_feature_layer_view_permission,
    ):
        assert FeatureLayer.objects.count() == 2
        client.force_login(user_with_membership_global_feature_layer_view_permission)
        response = client.get(f"{self.url}/openapi?f=json")
        response = json.loads(response.content)
        assert f"/collections/{global_feature_layer_public.identifier}" in response["paths"]
        assert f"/collections/{global_feature_layer_nonpublic.identifier}" in response["paths"]

    @pytest.mark.django_db
    def test_anonymous_can_list_public_public_collections(
        self, client, global_feature_layer_public, global_feature_layer_nonpublic
    ):
        assert FeatureLayer.objects.count() == 2
        response = client.get(f"{self.url}/collections?f=json")
        response = json.loads(response.content)
        assert len(response["collections"]) == 1
        assert response["collections"][0]["id"] == global_feature_layer_public.identifier

    @pytest.mark.django_db
    def test_permitted_user_list_nonpublic_public_collections(
        self,
        client,
        global_feature_layer_public,
        global_feature_layer_nonpublic,
        user_with_membership_global_feature_layer_view_permission,
    ):
        assert FeatureLayer.objects.count() == 2
        client.force_login(user_with_membership_global_feature_layer_view_permission)
        response = client.get(f"{self.url}/collections?f=json")
        response = json.loads(response.content)
        assert len(response["collections"]) == 2

    @pytest.mark.django_db
    def test_anonymous_can_view_detail_public_collection(
        self, client, global_feature_layer_public, global_feature_layer_nonpublic
    ):
        assert FeatureLayer.objects.count() == 2
        response = client.get(
            f"{self.url}/collections/{global_feature_layer_public.identifier}?f=json"
        )
        assert response.status_code == HTTP_200_OK
        response = json.loads(response.content)
        assert response["id"] == global_feature_layer_public.identifier

    @pytest.mark.django_db
    def test_permitted_user_can_view_detail_nonpublic_collection(
        self,
        client,
        global_feature_layer_public,
        global_feature_layer_nonpublic,
        user_with_membership_global_feature_layer_view_permission,
    ):
        assert FeatureLayer.objects.count() == 2
        client.force_login(user_with_membership_global_feature_layer_view_permission)
        response = client.get(
            f"{self.url}/collections/{global_feature_layer_public.identifier}?f=json"
        )
        assert response.status_code == HTTP_200_OK
        response = json.loads(response.content)
        assert response["id"] == global_feature_layer_public.identifier

        response = client.get(
            f"{self.url}/collections/{global_feature_layer_nonpublic.identifier}?f=json"
        )
        assert response.status_code == HTTP_200_OK
        response = json.loads(response.content)
        assert response["id"] == global_feature_layer_nonpublic.identifier

    @pytest.mark.django_db
    def test_anonymous_can_view_schema_public_collection(
        self, client, global_feature_layer_public, global_feature_layer_nonpublic
    ):
        assert FeatureLayer.objects.count() == 2
        response = client.get(
            f"{self.url}/collections/{global_feature_layer_public.identifier}/schema?f=json"
        )
        assert response.status_code == HTTP_200_OK
        response = json.loads(response.content)
        assert global_feature_layer_public.identifier in response["$id"]

    @pytest.mark.django_db
    def test_permitted_user_can_view_schema_nonpublic_collection(
        self,
        client,
        global_feature_layer_public,
        global_feature_layer_nonpublic,
        user_with_membership_global_feature_layer_view_permission,
    ):
        assert FeatureLayer.objects.count() == 2
        client.force_login(user_with_membership_global_feature_layer_view_permission)
        response = client.get(
            f"{self.url}/collections/{global_feature_layer_public.identifier}/schema?f=json"
        )
        assert response.status_code == HTTP_200_OK
        response = json.loads(response.content)
        assert global_feature_layer_public.identifier in response["$id"]

        response = client.get(
            f"{self.url}/collections/{global_feature_layer_nonpublic.identifier}/schema?f=json"
        )
        assert response.status_code == HTTP_200_OK
        response = json.loads(response.content)
        assert global_feature_layer_nonpublic.identifier in response["$id"]

    @pytest.mark.django_db
    def test_anonymous_can_view_queryables_public_collection(
        self, client, global_feature_layer_public, global_feature_layer_nonpublic
    ):
        assert FeatureLayer.objects.count() == 2
        response = client.get(
            f"{self.url}/collections/{global_feature_layer_public.identifier}/queryables?f=json"
        )
        assert response.status_code == HTTP_200_OK
        response = json.loads(response.content)
        assert global_feature_layer_public.identifier in response["$id"]

    @pytest.mark.django_db
    def test_permitted_user_can_view_queryables_nonpublic_collection(
        self,
        client,
        global_feature_layer_public,
        global_feature_layer_nonpublic,
        user_with_membership_global_feature_layer_view_permission,
    ):
        assert FeatureLayer.objects.count() == 2
        client.force_login(user_with_membership_global_feature_layer_view_permission)
        response = client.get(
            f"{self.url}/collections/{global_feature_layer_public.identifier}/queryables?f=json"
        )
        assert response.status_code == HTTP_200_OK
        response = json.loads(response.content)
        assert global_feature_layer_public.identifier in response["$id"]

        response = client.get(
            f"{self.url}/collections/{global_feature_layer_nonpublic.identifier}/queryables?f=json"
        )
        assert response.status_code == HTTP_200_OK
        response = json.loads(response.content)
        assert global_feature_layer_nonpublic.identifier in response["$id"]

    @pytest.mark.django_db
    def test_anonymous_can_view_items_public_collection(
        self, client, global_feature_layer_public, global_feature_layer_nonpublic
    ):
        assert FeatureLayer.objects.count() == 2
        response = client.get(
            f"{self.url}/collections/{global_feature_layer_public.identifier}/items?f=json"
        )
        assert response.status_code == HTTP_200_OK
        json.loads(response.content)

    @pytest.mark.django_db
    def test_permitted_user_can_view_items_nonpublic_collection(
        self,
        client,
        global_feature_layer_public,
        global_feature_layer_nonpublic,
        user_with_membership_global_feature_layer_view_permission,
    ):
        assert FeatureLayer.objects.count() == 2
        client.force_login(user_with_membership_global_feature_layer_view_permission)
        response = client.get(
            f"{self.url}/collections/{global_feature_layer_public.identifier}/items?f=json"
        )
        assert response.status_code == HTTP_200_OK
        json.loads(response.content)

        response = client.get(
            f"{self.url}/collections/{global_feature_layer_nonpublic.identifier}/items?f=json"
        )
        assert response.status_code == HTTP_200_OK
        json.loads(response.content)

    @pytest.mark.django_db
    def test_anonymous_can_view_item_details_public_collection(
        self, client, global_feature_layer_public, global_feature_layer_nonpublic
    ):
        assert FeatureLayer.objects.count() == 2
        response = client.get(
            f"{self.url}/collections/{global_feature_layer_public.identifier}/items?f=json"
        )
        assert response.status_code == HTTP_200_OK
        items = json.loads(response.content)
        test_item_id = items["features"][0]["id"]
        response = client.get(
            f"{self.url}/collections/{global_feature_layer_public.identifier}/items/{test_item_id}?f=json"
        )
        assert response.status_code == HTTP_200_OK
        item = json.loads(response.content)
        assert test_item_id == item["id"]

    @pytest.mark.django_db
    def test_permitted_user_can_view_item_details_nonpublic_collection(
        self,
        client,
        global_feature_layer_public,
        global_feature_layer_nonpublic,
        user_with_membership_global_feature_layer_view_permission,
    ):
        assert FeatureLayer.objects.count() == 2
        client.force_login(user_with_membership_global_feature_layer_view_permission)
        response = client.get(
            f"{self.url}/collections/{global_feature_layer_public.identifier}/items?f=json"
        )
        assert response.status_code == HTTP_200_OK
        items = json.loads(response.content)
        test_item_id = items["features"][0]["id"]
        response = client.get(
            f"{self.url}/collections/{global_feature_layer_public.identifier}/items/{test_item_id}?f=json"
        )
        assert response.status_code == HTTP_200_OK
        item = json.loads(response.content)
        assert test_item_id == item["id"]

        response = client.get(
            f"{self.url}/collections/{global_feature_layer_nonpublic.identifier}/items?f=json"
        )
        assert response.status_code == HTTP_200_OK
        items = json.loads(response.content)
        test_item_id = items["features"][0]["id"]
        response = client.get(
            f"{self.url}/collections/{global_feature_layer_nonpublic.identifier}/items/{test_item_id}?f=json"
        )
        assert response.status_code == HTTP_200_OK
        item = json.loads(response.content)
        assert test_item_id == item["id"]

    @pytest.mark.django_db
    def test_anonymous_correct_options_public_collection_items(
        self, client, global_feature_layer_public
    ):
        assert FeatureLayer.objects.count() == 1
        response = client.options(
            f"{self.url}/collections/{global_feature_layer_public.identifier}/items?f=json"
        )
        assert response.status_code == HTTP_200_OK
        assert response.headers["Allow"] == "HEAD, GET"

    @pytest.mark.django_db
    def test_permitted_user_correct_options_nonpublic_collection_items(
        self,
        client,
        global_feature_layer_nonpublic,
        user_with_membership_global_feature_layer_view_permission,
    ):
        assert FeatureLayer.objects.count() == 1
        client.force_login(user_with_membership_global_feature_layer_view_permission)
        response = client.options(
            f"{self.url}/collections/{global_feature_layer_nonpublic.identifier}/items?f=json"
        )
        assert response.status_code == HTTP_200_OK
        assert response.headers["Allow"] == "HEAD, GET"

    @pytest.mark.django_db
    @pytest.mark.parametrize(
        "user_fixture,allow",
        [
            # creating is the only write which happens on the items of a collection
            pytest.param(
                "user_with_membership_global_feature_layer_create_permission",
                "HEAD, GET, POST",
                id="create",
            ),
            # updating and deleting happen on a single item, so the items stay read only
            pytest.param(
                "user_with_membership_global_feature_layer_update_permission",
                "HEAD, GET",
                id="update",
            ),
            pytest.param(
                "user_with_membership_global_feature_layer_delete_permission",
                "HEAD, GET",
                id="delete",
            ),
        ],
    )
    def test_permitted_user_allowed_edit_options_nonpublic_collection_items(
        self, request, client, global_feature_layer_nonpublic, user_fixture, allow
    ):
        assert FeatureLayer.objects.count() == 1
        # the user holds exactly one write permission next to the view permission
        client.force_login(request.getfixturevalue(user_fixture))
        response = client.options(
            f"{self.url}/collections/{global_feature_layer_nonpublic.identifier}/items?f=json"
        )
        assert response.status_code == HTTP_200_OK
        # pygeoapi would announce every write method here, Georama only the granted one
        assert response.headers["Allow"] == allow

    @pytest.mark.django_db
    def test_anonymous_correct_options_public_collection_item_details(
        self, client, global_feature_layer_public
    ):
        assert FeatureLayer.objects.count() == 1
        response = client.get(
            f"{self.url}/collections/{global_feature_layer_public.identifier}/items?f=json"
        )
        assert response.status_code == HTTP_200_OK
        items = json.loads(response.content)
        test_item_id = items["features"][0]["id"]
        response = client.options(
            f"{self.url}/collections/{global_feature_layer_public.identifier}/items/{test_item_id}?f=json"
        )
        assert response.status_code == HTTP_200_OK
        assert response.headers["Allow"] == "HEAD, GET"

    @pytest.mark.django_db
    def test_permitted_user_correct_options_nonpublic_collection_item_details(
        self,
        client,
        global_feature_layer_nonpublic,
        user_with_membership_global_feature_layer_view_permission,
    ):
        assert FeatureLayer.objects.count() == 1
        client.force_login(user_with_membership_global_feature_layer_view_permission)
        response = client.get(
            f"{self.url}/collections/{global_feature_layer_nonpublic.identifier}/items?f=json"
        )
        assert response.status_code == HTTP_200_OK
        items = json.loads(response.content)
        test_item_id = items["features"][0]["id"]
        response = client.options(
            f"{self.url}/collections/{global_feature_layer_nonpublic.identifier}/items/{test_item_id}?f=json"
        )
        assert response.status_code == HTTP_200_OK
        assert response.headers["Allow"] == "HEAD, GET"

    @pytest.mark.django_db
    @pytest.mark.parametrize(
        "user_fixture,allow",
        [
            # creating happens on the items of a collection, the single item stays read only
            pytest.param(
                "user_with_membership_global_feature_layer_create_permission",
                "HEAD, GET",
                id="create",
            ),
            # updating and deleting are granted one by one, not as a pair
            pytest.param(
                "user_with_membership_global_feature_layer_update_permission",
                "HEAD, GET, PUT",
                id="update",
            ),
            pytest.param(
                "user_with_membership_global_feature_layer_delete_permission",
                "HEAD, GET, DELETE",
                id="delete",
            ),
        ],
    )
    def test_permitted_user_allowed_edit_options_nonpublic_collection_item_details(
        self, request, client, global_feature_layer_nonpublic, user_fixture, allow
    ):
        assert FeatureLayer.objects.count() == 1
        # the user holds exactly one write permission next to the view permission
        client.force_login(request.getfixturevalue(user_fixture))
        response = client.get(
            f"{self.url}/collections/{global_feature_layer_nonpublic.identifier}/items?f=json"
        )
        assert response.status_code == HTTP_200_OK
        items = json.loads(response.content)
        test_item_id = items["features"][0]["id"]
        response = client.options(
            f"{self.url}/collections/{global_feature_layer_nonpublic.identifier}/items/{test_item_id}?f=json"
        )
        assert response.status_code == HTTP_200_OK
        # pygeoapi would announce PUT and DELETE together, Georama only the granted one
        assert response.headers["Allow"] == allow

    @pytest.mark.django_db
    @pytest.mark.parametrize(
        "user_fixture,items_methods,item_methods",
        [
            # a user who only views gets a read only spec of the collection
            pytest.param(
                "user_with_membership_global_feature_layer_view_permission",
                {"get", "options"},
                {"get", "options"},
                id="view",
            ),
            pytest.param(
                "user_with_membership_global_feature_layer_create_permission",
                {"get", "options", "post"},
                {"get", "options"},
                id="create",
            ),
            pytest.param(
                "user_with_membership_global_feature_layer_update_permission",
                {"get", "options"},
                {"get", "options", "put"},
                id="update",
            ),
            pytest.param(
                "user_with_membership_global_feature_layer_delete_permission",
                {"get", "options"},
                {"get", "options", "delete"},
                id="delete",
            ),
        ],
    )
    def test_permitted_user_sees_granted_write_operations_on_spec(
        self,
        request,
        client,
        global_feature_layer_nonpublic,
        user_fixture,
        items_methods,
        item_methods,
    ):
        assert FeatureLayer.objects.count() == 1
        client.force_login(request.getfixturevalue(user_fixture))
        response = client.get(f"{self.url}/openapi?f=json")
        paths = json.loads(response.content)["paths"]
        collection_path = f"/collections/{global_feature_layer_nonpublic.identifier}"
        # the spec is built per user, so it lists only the writes this user may do,
        # the same as the `Allow` header on OPTIONS
        assert set(paths[f"{collection_path}/items"]) == items_methods
        assert set(paths[f"{collection_path}/items/{{featureId}}"]) == item_methods

    @pytest.mark.django_db
    def test_permitted_user_can_create_item(
        self,
        client,
        global_feature_layer_nonpublic,
        user_with_membership_global_feature_layer_create_permission,
    ):
        with patch(
            "pygeoapi.api.itemtypes.manage_collection_item",
            return_value=({}, 200, "application/json"),
        ) as mocked_method:
            assert FeatureLayer.objects.count() == 1
            client.force_login(user_with_membership_global_feature_layer_create_permission)
            client.post(
                f"{self.url}/collections/{global_feature_layer_nonpublic.identifier}/items?f=json",
                data=json.dumps({}),
                content_type="application/json",
            )
            mocked_method.assert_called_once()

            args, kwargs = mocked_method.call_args
            request = args[1]
            action = args[2]
            dataset = args[3]

            assert action == "create"
            assert dataset == global_feature_layer_nonpublic.identifier
            assert json.loads(request.data) == {}

    @pytest.mark.django_db
    def test_permitted_user_can_update_item(
        self,
        client,
        global_feature_layer_nonpublic,
        user_with_membership_global_feature_layer_update_permission,
    ):
        with patch(
            "pygeoapi.api.itemtypes.manage_collection_item",
            return_value=({}, 200, "application/json"),
        ) as mocked_method:
            assert FeatureLayer.objects.count() == 1
            client.force_login(user_with_membership_global_feature_layer_update_permission)
            response = client.get(
                f"{self.url}/collections/{global_feature_layer_nonpublic.identifier}/items?f=json"
            )
            assert response.status_code == HTTP_200_OK
            items = json.loads(response.content)
            test_item_id = items["features"][0]["id"]
            client.put(
                f"{self.url}/collections/{global_feature_layer_nonpublic.identifier}/items/{test_item_id}?f=json",
                data=json.dumps({}),
                content_type="application/json",
            )
            mocked_method.assert_called_once()

            args, kwargs = mocked_method.call_args
            request = args[1]
            action = args[2]
            dataset = args[3]
            identifier = args[4]

            assert identifier == test_item_id
            assert action == "update"
            assert dataset == global_feature_layer_nonpublic.identifier
            assert json.loads(request.data) == {}

    @pytest.mark.django_db
    def test_permitted_user_can_delete_item(
        self,
        client,
        global_feature_layer_nonpublic,
        user_with_membership_global_feature_layer_delete_permission,
    ):
        with patch(
            "pygeoapi.api.itemtypes.manage_collection_item",
            return_value=({}, 200, "application/json"),
        ) as mocked_method:
            assert FeatureLayer.objects.count() == 1
            client.force_login(user_with_membership_global_feature_layer_delete_permission)
            response = client.get(
                f"{self.url}/collections/{global_feature_layer_nonpublic.identifier}/items?f=json"
            )
            assert response.status_code == HTTP_200_OK
            items = json.loads(response.content)
            test_item_id = items["features"][0]["id"]
            client.delete(
                f"{self.url}/collections/{global_feature_layer_nonpublic.identifier}/items/{test_item_id}?f=json"
            )
            mocked_method.assert_called_once()

            args, kwargs = mocked_method.call_args
            action = args[2]
            dataset = args[3]
            identifier = args[4]

            assert identifier == test_item_id
            assert action == "delete"
            assert dataset == global_feature_layer_nonpublic.identifier


class TestPygeoapiServerCsrf:
    """External OGC API clients authenticate through session or basic auth they don't know
    about CSRF token. So with this test we ensure thos clients can reach through anyhow.
    """

    url = "/features/api"
    item_id = "1"

    @pytest.fixture
    def csrf_client(self):
        return Client(enforce_csrf_checks=True)

    @pytest.mark.django_db
    def test_permitted_user_can_create_item_without_csrf_token(
        self,
        csrf_client,
        global_feature_layer_nonpublic,
        user_with_membership_global_feature_layer_create_permission,
    ):
        with patch(
            "pygeoapi.api.itemtypes.manage_collection_item",
            return_value=({}, 201, ""),
        ) as mocked_method:
            csrf_client.force_login(user_with_membership_global_feature_layer_create_permission)
            response = csrf_client.post(
                f"{self.url}/collections/{global_feature_layer_nonpublic.identifier}/items?f=json",
                data=json.dumps({}),
                content_type="application/geo+json",
            )
            assert response.status_code != HTTP_403_FORBIDDEN
            mocked_method.assert_called_once()

    @pytest.mark.django_db
    def test_permitted_user_can_update_item_without_csrf_token(
        self,
        csrf_client,
        global_feature_layer_nonpublic,
        user_with_membership_global_feature_layer_update_permission,
    ):
        with patch(
            "pygeoapi.api.itemtypes.manage_collection_item",
            return_value=({}, 204, ""),
        ) as mocked_method:
            csrf_client.force_login(user_with_membership_global_feature_layer_update_permission)
            response = csrf_client.put(
                f"{self.url}/collections/{global_feature_layer_nonpublic.identifier}/items/{self.item_id}?f=json",
                data=json.dumps({}),
                content_type="application/geo+json",
            )
            assert response.status_code != HTTP_403_FORBIDDEN
            mocked_method.assert_called_once()

    @pytest.mark.django_db
    def test_permitted_user_can_delete_item_without_csrf_token(
        self,
        csrf_client,
        global_feature_layer_nonpublic,
        user_with_membership_global_feature_layer_delete_permission,
    ):
        with patch(
            "pygeoapi.api.itemtypes.manage_collection_item",
            return_value=({}, 200, ""),
        ) as mocked_method:
            csrf_client.force_login(user_with_membership_global_feature_layer_delete_permission)
            response = csrf_client.delete(
                f"{self.url}/collections/{global_feature_layer_nonpublic.identifier}/items/{self.item_id}?f=json"
            )
            assert response.status_code != HTTP_403_FORBIDDEN
            mocked_method.assert_called_once()
