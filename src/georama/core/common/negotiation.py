from rest_framework.negotiation import DefaultContentNegotiation


class GeoramaContentNegotiation(DefaultContentNegotiation):
    def select_renderer(self, request, renderers, format_suffix=None):
        # an explicit `f` is the client's choice, the Accept header doesn't overrule it
        format = format_suffix or request.query_params.get(self.settings.URL_FORMAT_OVERRIDE)
        if format:
            renderers = self.filter_renderers(renderers, format)
            return renderers[0], renderers[0].media_type
        return super().select_renderer(request, renderers, format_suffix)
