import time

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.config import ConfigStore
from app.metrics import Metrics

UNMATCHED = "<unmatched>"
IGNORED_PREFIXES = ("/admin", "/metrics")


def _is_ignored(path: str) -> bool:
    return any(path == p or path.startswith(p + "/") for p in IGNORED_PREFIXES)


class MetricsMiddleware:
    """Чистый ASGI-middleware: считает запросы, длительность и in-flight."""

    def __init__(self, app: ASGIApp, metrics: Metrics, store: ConfigStore) -> None:
        self.app = app
        self.metrics = metrics
        self.store = store

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or _is_ignored(scope["path"]):
            await self.app(scope, receive, send)
            return

        status = 500  # если обработчик упал до ответа, запрос считается 500
        started = time.perf_counter()

        async def send_wrapper(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        self.metrics.in_flight.inc()
        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            self.metrics.in_flight.dec()
            self._record(scope, status, time.perf_counter() - started)

    def _record(self, scope: Scope, status: int, elapsed: float) -> None:
        route = scope.get("route")  # выставляет роутер после сопоставления
        if self.store.get().label_mode == "raw":
            label = scope["path"]
        else:
            label = route.path if route is not None else UNMATCHED
        method = scope["method"]
        self.metrics.requests.labels(method, label, str(status)).inc()
        self.metrics.duration.labels(method, label).observe(elapsed)
