FEATURE_LIMIT = 10


def test_oapif_returns_items_of_every_feature_layer(client, published_project):
    failures = []
    for layer in published_project.feature_layers:
        response = client.get(
            f"/features/api/collections/{layer['id']}/items",
            params={"f": "json", "limit": FEATURE_LIMIT},
        )
        if response.status_code != 200:
            failures.append(f"{layer['metadata']['title']}: {response.status_code} {response.text}")
        elif not response.json()["features"]:
            failures.append(f"{layer['metadata']['title']}: no feature")
    assert failures == []
