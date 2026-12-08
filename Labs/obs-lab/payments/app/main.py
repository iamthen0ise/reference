import asyncio
import os
import random
import time
import uuid
from dataclasses import asdict
from typing import Literal

from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import JSONResponse
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    REGISTRY,
    CollectorRegistry,
    generate_latest,
    multiprocess,
)
from pydantic import BaseModel, Field

from app.config import ConfigStore
from app.metrics import Metrics, build_metrics
from app.middleware import MetricsMiddleware


class PaymentIn(BaseModel):
    amount: int = Field(gt=0)
    currency: str


class ConfigIn(BaseModel):
    bank_delay_ms: int | None = Field(default=None, ge=0, le=5000)
    bank_error_rate: float | None = Field(default=None, ge=0.0, le=1.0)
    label_mode: Literal["route", "raw"] | None = None


def create_app(store: ConfigStore, metrics: Metrics) -> FastAPI:
    app = FastAPI()
    app.add_middleware(MetricsMiddleware, metrics=metrics, store=store)
    # Стенд: платежи в памяти процесса. Правило VI 12-factor здесь сознательно не применяется.
    payments: dict[str, dict] = {}

    async def call_bank() -> bool:
        config = store.get()
        started = time.perf_counter()
        await asyncio.sleep(config.bank_delay_ms / 1000)
        ok = random.random() >= config.bank_error_rate  # noqa: S311
        outcome = "ok" if ok else "error"
        metrics.bank_call.labels(outcome).observe(time.perf_counter() - started)
        return ok

    @app.post("/payments", status_code=201)
    async def create_payment(body: PaymentIn) -> Response:
        if not await call_bank():
            return JSONResponse({"status": "bank_error"}, status_code=502)
        payment_id = uuid.uuid4().hex
        payments[payment_id] = {"amount": body.amount, "currency": body.currency}
        return JSONResponse({"id": payment_id, "status": "paid"}, status_code=201)

    @app.get("/payments/{payment_id}")
    async def get_payment(payment_id: str) -> dict:
        payment = payments.get(payment_id)
        if payment is None:
            raise HTTPException(status_code=404, detail="not found")
        return {"id": payment_id, "status": "paid", **payment}

    @app.get("/metrics")
    async def scrape() -> Response:
        if os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
            registry = CollectorRegistry()
            multiprocess.MultiProcessCollector(registry)
        else:
            registry = metrics.registry
        return Response(generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

    @app.get("/admin/config")
    async def get_config() -> dict:
        return asdict(store.get())

    @app.put("/admin/config")
    async def put_config(body: ConfigIn) -> dict:
        changes = body.model_dump(exclude_none=True)
        return asdict(store.update(**changes))

    @app.post("/admin/reset")
    async def reset_config() -> dict:
        payments.clear()
        return asdict(store.reset())

    return app


# Состояние (ConfigStore, payments) живёт в процессе: при `uvicorn --workers N` /admin/config
# попадёт только в один воркер. Переключатели рассчитаны на одиночный `payments`;
# сервисы payments-multi* нужны лишь для показа multiprocess-метрик.
# В multiprocess-режиме значения лежат в файлах PROMETHEUS_MULTIPROC_DIR, реестр только описывает метрики;
# в одиночном режиме общий REGISTRY даёт ещё process_* и python_*.
app = create_app(ConfigStore(), build_metrics(REGISTRY))
