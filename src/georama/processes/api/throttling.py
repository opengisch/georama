from rest_framework.throttling import SimpleRateThrottle

from georama.processes.processes_config import Config


class ExecuteRateThrottle(SimpleRateThrottle):
    """Counts the executions of processes, a user on their own counter and all anonymous
    clients together on one. Georama knows no ip of an anonymous client it could trust,
    behind a proxy they all share the one of the proxy, so limits per ip are left to the
    security layer in front of Georama.
    """

    scope = "processes_execute"

    def __init__(self, request):
        # the REST framework reads the rate in `__init__`, before it knows the request,
        # but the rate depends on who is asking
        self.is_anonymous = not request.user.is_authenticated
        super().__init__()

    def get_rate(self) -> str | None:
        # `None` switches the throttle off, the REST framework then lets every request pass
        if self.is_anonymous:
            return Config().anonymous_execute_rate
        return Config().user_execute_rate

    def get_cache_key(self, request, view) -> str:
        # the key names the counter, so all anonymous clients end up on the same one
        return self.cache_format % {
            "scope": self.scope,
            "ident": "anonymous" if self.is_anonymous else request.user.pk,
        }
