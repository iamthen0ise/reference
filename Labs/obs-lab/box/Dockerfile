FROM prom/prometheus:v3.16.0 AS prom

FROM python:3.13.18-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PROM_URL=http://prometheus:9090 \
    DOCKER_PROXY_URL=http://docker-proxy:2375 \
    COMPOSE_PROJECT=obs-lab

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl jq bash \
    && rm -rf /var/lib/apt/lists/*
# promtool той же версии, что и Prometheus стенда (spike).
COPY --from=prom /bin/promtool /usr/local/bin/promtool

RUN useradd --system --uid 10001 --create-home app \
    && mkdir /work && chown app:app /work
WORKDIR /work

COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements-dev.txt

COPY pyproject.toml ./
COPY obsbox ./obsbox
COPY tests ./tests
# Entry points q, promql-eval, stand попадают в PATH.
RUN pip install --no-cache-dir --no-deps . && rm -rf build ./*.egg-info
USER app

# Бокс только ждёт: команды запускают через docker compose exec box ...
CMD ["sleep", "infinity"]
