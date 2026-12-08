import asyncio
import contextlib
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field, field_validator

logger = logging.getLogger(__name__)

TICK_S = 0.1
MISS_EVERY = 20  # каждый 20-й запрос — GET несуществующего id (около 5%)
DEFAULT_TARGETS = ["http://payments:8000"]


@dataclass(frozen=True)
class Request:
    method: str
    url: str
    json: dict | None = None


def plan_requests(
    rps: int, targets: list[str], tick_s: float, start_seq: int = 0
) -> list[Request]:
    """Запросы одного тика: поровну по целям (и промахи тоже), каждый 20-й — GET несуществующего платежа.

    Цель и «промах» выбираются по сквозному номеру запроса (start_seq — номер первого),
    поэтому доли держатся и при малом числе запросов в тике.
    """
    count = round(rps * tick_s)
    planned = []
    for i in range(start_seq, start_seq + count):
        # сдвиг на каждый блок из MISS_EVERY запросов: промахи не залипают на одной цели
        target = targets[(i + i // MISS_EVERY) % len(targets)]
        if i % MISS_EVERY == MISS_EVERY - 1:
            planned.append(Request("GET", f"{target}/payments/missing-{uuid.uuid4().hex[:8]}"))
        else:
            planned.append(Request("POST", f"{target}/payments", {"amount": 100, "currency": "USD"}))
    return planned


class LoadIn(BaseModel):
    rps: int | None = Field(default=None, ge=0, le=500)
    targets: list[str] | None = Field(default=None, min_length=1)

    @field_validator("targets")
    @classmethod
    def _targets_are_http_urls(cls, targets: list[str] | None) -> list[str] | None:
        for target in targets or []:
            parsed = urlparse(target)
            if parsed.scheme not in ("http", "https") or not parsed.netloc:
                msg = f"target must be an http(s) URL: {target!r}"
                raise ValueError(msg)
        return [t.rstrip("/") for t in targets] if targets is not None else None


class LoadState:
    def __init__(self) -> None:
        self.rps = 0
        self.targets = list(DEFAULT_TARGETS)
        self.seq = 0  # сквозной номер запроса для plan_requests

    def as_dict(self) -> dict:
        return {"rps": self.rps, "targets": self.targets}


async def _send(client: httpx.AsyncClient, request: Request) -> None:
    # Любая ошибка одного запроса (цель недоступна, таймаут, плохой URL) не должна ронять генератор.
    try:
        await client.request(request.method, request.url, json=request.json)
    except Exception as exc:  # noqa: BLE001
        logger.warning("request to %s failed: %r", request.url, exc)


async def _run(state: LoadState, client: httpx.AsyncClient, inflight: set[asyncio.Task]) -> None:
    budget = 0.0  # дробные запросы переносятся на следующий тик, иначе rps < 10 дал бы ноль
    while True:
        await asyncio.sleep(TICK_S)
        budget += state.rps * TICK_S
        whole = int(budget)
        budget -= whole
        planned = plan_requests(whole, state.targets, 1.0, state.seq)
        state.seq += len(planned)
        # Open-loop: запросы не ждём, медленная цель не снижает заданный rps.
        for request in planned:
            task = asyncio.create_task(_send(client, request))
            inflight.add(task)
            task.add_done_callback(inflight.discard)


def create_app() -> FastAPI:
    state = LoadState()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        limits = httpx.Limits(max_connections=1000, max_keepalive_connections=100)
        inflight: set[asyncio.Task] = set()
        async with httpx.AsyncClient(timeout=httpx.Timeout(2.0), limits=limits) as client:
            runner = asyncio.create_task(_run(state, client, inflight))
            try:
                yield
            finally:
                runner.cancel()
                for task in list(inflight):
                    task.cancel()
                await asyncio.gather(runner, *inflight, return_exceptions=True)

    app = FastAPI(lifespan=lifespan)

    @app.get("/metrics")
    async def metrics() -> Response:
        # Стандартные process_* и python_* метрики: Prometheus скрейпит loadgen, как остальные сервисы.
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.get("/admin/load")
    async def get_load() -> dict:
        return state.as_dict()

    @app.put("/admin/load")
    async def put_load(body: LoadIn) -> dict:
        if body.rps is not None:
            state.rps = body.rps
        if body.targets is not None:
            state.targets = body.targets
        return state.as_dict()

    @app.post("/admin/reset")
    async def reset_load() -> dict:
        state.rps = 0
        state.targets = list(DEFAULT_TARGETS)
        state.seq = 0
        return state.as_dict()

    return app


app = create_app()
