import os

import httpx
import pytest

from e2e.declarations import PROJECTS
from e2e.georama_api import PublishedProject, publish_project

# the tests run in the georama container, next to the server
GEORAMA_URL = "http://localhost:4242"


@pytest.fixture(scope="session")
def client():
    """An HTTP client logged in as the superuser run.sh creates. It logs in like an
    administrator does, through the login form: HTTP Basic refuses superusers.
    """
    with httpx.Client(
        base_url=GEORAMA_URL,
        headers={"Accept": "application/json"},
        # rendering and exporting a project may take a while
        timeout=120,
    ) as client:
        # the login page sets the CSRF cookie the form has to send back
        client.get("/admin/login/")
        response = client.post(
            "/admin/login/",
            data={
                "username": "e2e",
                "password": os.environ["E2E_ADMIN_PASSWORD"],
                "csrfmiddlewaretoken": client.cookies["csrftoken"],
            },
        )
        assert response.status_code == 302, f"login failed: {response.status_code}"
        # the token changes with the login, the API wants it with every write
        client.headers["X-CSRFToken"] = client.cookies["csrftoken"]
        yield client


@pytest.fixture(scope="session", params=PROJECTS, ids=lambda project: project.path)
def published_project(request, client) -> PublishedProject:
    """Each project is published once for all tests, the stack is removed afterwards."""
    return publish_project(client, request.param)
