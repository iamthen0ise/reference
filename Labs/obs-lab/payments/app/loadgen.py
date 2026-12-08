import asyncio
import contextlib
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

import httpx
from fastapi import FastAPI
from pydantic import BaseModel, Field

TICK_S = 0.1
MISS_EVERY = 20  # каждый 20-й запрос — GET несуществующего id (около 5%)
DEFAULT_TARGETS = ["http://payments:8000"]


@dataclass(frozen=True)
class Request:
    method: str
    url: str
    json: dict | None = None


def plan_requests(rps: int, targets: list[str], tick_s: float) -> list[Request]:
    """Запросы одного тика: поровну по целям, каждый 20-й — GET несуществующего платежа."""
    count = round(rps * tick_s)
    planned = []
    for i in range(count):
        target = targets[i % len(targets)]
        if i % MISS_EVERY == MISS_EVERY - 1:
            planned.append(Request("GET", f"{target}/payments/missing-{uuid.uuid4().hex[:8]}"))
        else:
            planned.append(Request("POST", f"{target}/payments", {"amount": 100, "currency": "USD"}))
    return planned


class LoadIn(BaseModel):
    rps: int | None = Field(default=None, ge=0, le=500)
    targets: list[str] | None = Field(default=None, min_length=1)


class LoadState:
    def __init__(self) -> None:
        self.rps = 0
        self.targets = list(DEFAULT_TARGETS)

    def as_dict(self) -> dict:
        return {"rps": self.rps, "targets": self.targets}


async def _send(client: httpx.AsyncClient, request: Request) -> None:
    # Ошибки цели (недоступна, таймаут) не должны ронять генератор.
    with contextlib.suppress(httpx.HTTPError):
        await client.request(request.method, request.url, json=request.json)


async def _run(state: LoadState, client: httpx.AsyncClient) -> None:
    budget = 0.0  # дробные запросы переносятся на следующий тик, иначе rps < 10 дал бы ноль
    while True:
        await asyncio.sleep(TICK_S)
        budget += state.rps * TICK_S
        whole = int(budget)
        budget -= whole
        planned = plan_requests(whole, state.targets, 1.0)
        if planned:
            await asyncio.gather(*(_send(client, r) for r in planned))


def create_app() -> FastAPI:
    state = LoadState()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        async with httpx.AsyncClient(timeout=httpx.Timeout(2.0)) as client:
            task = asyncio.create_task(_run(state, client))
            try:
                yield
            finally:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task

    app = FastAPI(lifespan=lifespan)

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
        return state.as_dict()

    return app


app = create_app()
