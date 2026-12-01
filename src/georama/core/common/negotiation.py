from rest_framework.negotiation import DefaultContentNegotiation


class GeoramaContentNegotiation(DefaultContentNegotiation):
    """Lets an explicit `f` (or a format suffix) pick the renderer. DRF narrows the
    renderers by `f` and then still matches the `Accept` header, which ends in a 406 if
    both disagree. Browsers send `*/*` and never notice, Swagger sends the first
    documented media type and stumbled over it. Without `f` the negotiation stays the one
    of DRF.
    """

    def select_renderer(self, request, renderers, format_suffix=None):
        # an explicit `f` is the client's choice, the Accept header doesn't overrule it
        format = format_suffix or request.query_params.get(self.settings.URL_FORMAT_OVERRIDE)
        if format:
            renderers = self.filter_renderers(renderers, format)
            return renderers[0], renderers[0].media_type
        return super().select_renderer(request, renderers, format_suffix)
