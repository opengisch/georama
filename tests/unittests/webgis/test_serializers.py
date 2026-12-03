import pytest
from asgiref.sync import async_to_sync

from georama.webgis.api.serializers import ThemeSerializer


@pytest.mark.django_db
class TestThemeSerializer:
    def test_aupdate_theme_with_nested_metadata(self, global_webgis_theme_public):
        # the manage form sends the theme fields and the nested metadata in one go,
        # without the nested update handling DRF refuses this with an AssertionError
        async def run():
            serializer = ThemeSerializer(
                global_webgis_theme_public,
                data={"public": False, "metadata": {"title": "A New Title"}},
                partial=True,
            )
            assert serializer.is_valid(raise_exception=True)
            await serializer.asave()

        async_to_sync(run)()
        global_webgis_theme_public.refresh_from_db()
        global_webgis_theme_public.metadata.refresh_from_db()
        # the field of the theme itself and the one of its metadata are both stored
        assert global_webgis_theme_public.public is False
        assert global_webgis_theme_public.metadata.title == "A New Title"

    def test_aupdate_theme_without_metadata_keeps_metadata(self, global_webgis_theme_public):
        # a partial update which doesn't send metadata at all, the nested update is
        # skipped then and the metadata has to stay as it was
        async def run():
            serializer = ThemeSerializer(
                global_webgis_theme_public,
                data={"public": False},
                partial=True,
            )
            assert serializer.is_valid(raise_exception=True)
            await serializer.asave()

        async_to_sync(run)()
        global_webgis_theme_public.refresh_from_db()
        global_webgis_theme_public.metadata.refresh_from_db()
        # the theme changed, the title from the fixture is untouched
        assert global_webgis_theme_public.public is False
        assert global_webgis_theme_public.metadata.title == "Global Public Theme"
