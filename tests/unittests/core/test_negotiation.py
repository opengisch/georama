import pytest
from django.http import Http404
from rest_framework import renderers
from rest_framework.request import Request

from georama.core.common.negotiation import GeoramaContentNegotiation


@pytest.fixture
def page_and_json_renderers():
    """The renderers of a Georama viewset, the HTML page first and JSON next to it."""
    yield [renderers.TemplateHTMLRenderer(), renderers.JSONRenderer()]


class TestGeoramaContentNegotiation:
    @pytest.mark.parametrize(
        "url, accept, expected_renderer",
        [
            # Swagger asks for the first media type it knows, but the client chose JSON
            ("/?f=json", "text/html", renderers.JSONRenderer),
            # and the other way round, the page is asked for explicitly
            ("/?f=html", "application/json", renderers.TemplateHTMLRenderer),
            # without `f` the Accept header decides, just like DRF does it
            ("/", "application/json", renderers.JSONRenderer),
            ("/", "text/html", renderers.TemplateHTMLRenderer),
            # a browser accepts anything, so it gets the first, the page
            ("/", "text/html,*/*;q=0.8", renderers.TemplateHTMLRenderer),
        ],
    )
    def test_explicit_format_wins_over_accept(
        self, rf, page_and_json_renderers, url, accept, expected_renderer
    ):
        request = Request(rf.get(url, HTTP_ACCEPT=accept))

        renderer, media_type = GeoramaContentNegotiation().select_renderer(
            request, page_and_json_renderers
        )

        assert isinstance(renderer, expected_renderer)
        assert media_type == renderer.media_type

    def test_unknown_format_does_not_exist(self, rf, page_and_json_renderers):
        # there is no XML in Georama, as with DRF the client gets a 404 for it
        request = Request(rf.get("/?f=xml", HTTP_ACCEPT="*/*"))

        with pytest.raises(Http404):
            GeoramaContentNegotiation().select_renderer(request, page_and_json_renderers)
