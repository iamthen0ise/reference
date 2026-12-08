# Observability, блок 1: Prometheus — план реализации

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** стенд `Labs/obs-lab/` (сервис платежей с метриками, Prometheus, cAdvisor, Grafana, бокс с инструментами) и три страницы в `Бэкенд/Observability/` с выводом, снятым на стенде.

**Architecture:** блоки кода со страниц выполняются в контейнере `box` внутри compose-стенда командой `make obslab-block`, как в разделе Linux. Концепции PromQL показываются на синтетических рядах через `promtool` (детерминированно, `make obslab-verify` сверяет вывод посимвольно), поведение живого процесса — на сервисе под нагрузкой. Смена состояния стенда из блока — служебные эндпоинты сервиса и генератора и start/stop контейнеров через socket-proxy, как в Kafka-лабе.

**Tech Stack:** Python 3.13, FastAPI, uvicorn, `prometheus_client`, httpx, pytest; Prometheus 3.x и `promtool`, cAdvisor, Grafana, `wollomatic/socket-proxy`; bash; Obsidian markdown, Astro Starlight.

**Spec:** `docs/superpowers/specs/2026-12-08-observability-prometheus-design.md`

## Global Constraints

- Ветка `obs-prometheus` от `main`; посторонние незакоммиченные файлы (`.obsidian/`, спеки Kafka-лабы) не коммитить — `git add` только по путям задачи.
- Перед кодом прочитать правила из `~/.agents/rules/`: Python — `python-core`, `python-pitfalls`, `python-workflow`, `python-tests`, `python-tooling`; Dockerfile и compose — `docker-core`; bash — `shell-core`; метрики — `observability-core`.
- Версии всех образов и пакетов зафиксированы точно (без `latest`, без диапазонов); значения берутся из spike (Task 1), а не по памяти.
- Порты наружу только на `127.0.0.1`: Prometheus `19090`, Grafana `13000`. 8088 и 8089 заняты другими стендами. Остальные сервисы портов не публикуют.
- Имя проекта compose — `obs-lab`.
- Интервал скрейпа и оценки правил — `5s`.
- Формат страниц — Obsidian: frontmatter `title`, `[[вики-ссылки]]`, `\|` в alias внутри таблиц; имя файла уникально во всём vault; вывод — ```` ```text title="Вывод" ````; исполняемые блоки — ```` ```sh title="..." ```` или ```` ```python title="..." ````.
- Блок с заголовком, начинающимся на `PromQL: `, — синтетический: его вывод детерминирован и проверяется `make obslab-verify`. Живые блоки так не называются.
- Утверждение на странице, не подтвердившееся на стенде, не пишется; расхождение с документацией отмечается явно.
- Каждая новая страница — в `sidebar` в `.site/astro.config.mjs`; `make check` зелёный в конце.

## Review Focus

1. Запрос на несуществующий путь в режиме `route` (например, `GET /nope/123`) — одно значение метки `route="<unmatched>"`, а не ряд на каждый путь.
2. Исключение в обработчике — запрос учтён со `status="500"`, `http_requests_in_flight` вернулся к прежнему значению.
3. Блок упал посередине — стенд всё равно возвращается в исходное состояние (`stand reset` в `trap ... EXIT`), следующий блок не видит чужих переключателей и остановленных контейнеров.
4. `stand stop` с именем вне allowlist или контейнером чужого compose-проекта — отказ с ненулевым кодом, ничего не остановлено.
5. Перезапуск `payments-multi` — каталог `PROMETHEUS_MULTIPROC_DIR` очищается при старте; без этого счётчики прошлого запуска «воскресают».

---

### Task 1: Spike — версии, native histograms, cAdvisor, печать значений promtool

**Риск:** обычный — одноразовые проверки, кода в репозитории нет, результат — документ.
**Зависит от:** —
**Внешнее:** нет — только локальный Docker.

**Files:**
- Create: `docs/superpowers/specs/2026-12-08-observability-prometheus-spike.md`

Одноразовые скрипты — в `/tmp/obsspike/`, не в репозитории. Формат документа — как `docs/superpowers/specs/2026-11-27-kafka-lab-spike.md`: сводная таблица «проверка → результат → что меняется в плане», затем раздел на каждую проверку с командами и выводом.

- [ ] **Step 1: Версии.** По официальным release notes (GitHub releases, PyPI) выбрать последние стабильные: `prom/prometheus` 3.x, `grafana/grafana`, cAdvisor (`gcr.io/cadvisor/cadvisor` или `ghcr.io/google/cadvisor`), `prometheus_client`, `fastapi`, `uvicorn`, `httpx`, `pytest`; `wollomatic/socket-proxy` — `1.14.0`, как в Kafka-лабе, если не вышла новая с изменением флагов. Записать таблицу «компонент → версия → ссылка на release notes».
- [ ] **Step 2: Native histograms.** Проверить, умеет ли выбранный `prometheus_client` отдавать native histogram (protobuf или текстовый формат), и скрейпит ли его Prometheus 3.x с `scrape_native_histograms: true` (или тем, что требует выбранная версия). Записать итог `NATIVE_HISTOGRAMS: да | нет` и минимальный рабочий конфиг либо причину отказа.
- [ ] **Step 3: cAdvisor на Docker Desktop (macOS).** Поднять cAdvisor рядом с двумя контейнерами (один с `mem_limit` и `cpus: 0.5` под нагрузкой `python -c "while True: pass"`). Проверить в `/metrics` cAdvisor наличие по этим контейнерам: `container_memory_working_set_bytes`, `container_memory_rss`, `container_cpu_usage_seconds_total`, `container_cpu_cfs_throttled_periods_total`, `container_cpu_cfs_periods_total`, и что метки содержат имя compose-сервиса. Записать итог `CADVISOR: полностью | частично (что есть) | нет` и рабочие флаги и тома.
- [ ] **Step 4: Печать значения PromQL на синтетике.** Найти способ, при котором значение выражения на рядах в нотации `promtool` (`0+10x10 0+10x5`) печатает инструмент, а не человек. Кандидат 1: `promtool test rules` с заведомо пустым `exp_samples` — разобрать `got:` из вывода ошибки (проверить формат на выбранной версии, в том числе гистограммы и пустой результат). Кандидат 2: `promtool tsdb create-blocks-from openmetrics` + временный Prometheus. Записать итог `PROMTOOL_PRINT: <способ>`, пример входа и сырого вывода.
- [ ] **Step 5: Commit**

```bash
git add docs/superpowers/specs/2026-12-08-observability-prometheus-spike.md
git commit -m "Observability: spike стенда Prometheus"
```

---

### Task 2: Сервис payments и генератор нагрузки

**Риск:** высокий — конкурентность (async, multiprocess-режим uvicorn), учёт in-flight при исключениях.
**Зависит от:** 1
**Внешнее:** нет — код стенда.

**Files:**
- Create: `Labs/obs-lab/payments/Dockerfile`, `pyproject.toml`, `requirements.txt`, `requirements-dev.txt`, `entrypoint.sh`
- Create: `Labs/obs-lab/payments/app/__init__.py`, `config.py`, `metrics.py`, `middleware.py`, `main.py`, `loadgen.py`
- Test: `Labs/obs-lab/payments/tests/test_metrics.py`, `test_admin.py`, `test_loadgen.py`

**Interfaces:**
- Produces (HTTP, порт `8000` внутри сети compose):
  - `POST /payments` `{"amount": int > 0, "currency": str}` → `201 {"id": str, "status": "paid"}`; ошибка «банка» → `502 {"status": "bank_error"}`.
  - `GET /payments/{id}` → `200` или `404`.
  - `GET /metrics` — формат Prometheus; при заданном `PROMETHEUS_MULTIPROC_DIR` — через `MultiProcessCollector` на отдельном `CollectorRegistry`.
  - `GET /admin/config` → `{"bank_delay_ms": int, "bank_error_rate": float, "label_mode": "route" | "raw"}`; `PUT /admin/config` — частичное обновление, `422` на `bank_delay_ms` вне `0..5000`, `bank_error_rate` вне `[0, 1]`, неизвестный `label_mode`; `POST /admin/reset` → значения по умолчанию `20 / 0.0 / "route"`. `/admin/*` и `/metrics` в метрики запросов не попадают.
  - Генератор (`uvicorn app.loadgen:app`, порт `8000`): `PUT /admin/load` `{"rps": int 0..500, "targets": list[str]}`; `POST /admin/reset` → `rps=0`, `targets=["http://payments:8000"]`; `GET /admin/load` — текущие значения.
- Produces (метрики, имена фиксированы для страниц):
  - `http_requests_total{method, route, status}` — Counter.
  - `http_request_duration_seconds{method, route}` — Histogram, `BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)`.
  - `http_requests_in_flight` — Gauge, `multiprocess_mode="livesum"`.
  - `bank_call_duration_seconds{outcome}` — Summary (`outcome` = `ok` | `error`).
  - стандартные `process_*` и `python_*` в одиночном режиме; native histogram — только если `NATIVE_HISTOGRAMS: да` (отдельная метрика `http_request_duration_native_seconds`, способ — из spike).
- Python-интерфейсы: `config.RuntimeConfig` (dataclass, три поля выше), `config.ConfigStore` с `get() -> RuntimeConfig`, `update(**changes) -> RuntimeConfig` (валидация, `ValueError` на плохие значения), `reset() -> RuntimeConfig`; `metrics.build_metrics(registry: CollectorRegistry) -> Metrics`; `main.create_app(store: ConfigStore, metrics: Metrics) -> FastAPI`; `middleware.MetricsMiddleware` — чистый ASGI-middleware (не `BaseHTTPMiddleware`).

- [ ] **Step 1: Тесты метрик** (`test_metrics.py`, `TestClient`, свежий `CollectorRegistry` на тест):
  - `test_route_label_uses_template` — после `GET /payments/<id>` есть `http_requests_total{method="GET",route="/payments/{payment_id}",status="404"} == 1`.
  - `test_raw_label_mode_uses_path` — после `PUT /admin/config {"label_mode":"raw"}` два `GET` с разными id дают два ряда с `route` = фактический путь.
  - `test_unmatched_path_single_series` — `GET /nope/1` и `GET /nope/2` в режиме `route` → один ряд `route="<unmatched>"` со значением 2 (Review Focus 1).
  - `test_exception_counted_as_500_and_in_flight_restored` — обработчик, бросающий исключение (тестовый маршрут через `create_app` + `app.add_api_route`), → `status="500"`, `http_requests_in_flight == 0` (Review Focus 2).
  - `test_histogram_observes_duration` — `http_request_duration_seconds_count{method="POST",route="/payments"} == 1` после одного `POST`.
  - `test_bank_error_rate_one_gives_502` — при `bank_error_rate=1.0` `POST` → 502 и `bank_call_duration_seconds_count{outcome="error"} == 1`.
  - `test_admin_and_metrics_not_counted` — после `GET /metrics` и `GET /admin/config` нет рядов с `route` `/metrics` или `/admin/...`.
- [ ] **Step 2: Тесты служебных эндпоинтов** (`test_admin.py`): частичный `PUT` меняет только переданное; `422` на `bank_error_rate=1.5`, `bank_delay_ms=-1`, `label_mode="x"`; `POST /admin/reset` возвращает `20 / 0.0 / "route"`.
- [ ] **Step 3: Тесты генератора** (`test_loadgen.py`): `PUT /admin/load` с `rps=600` → 422; `reset` → `rps=0` и цели по умолчанию; функция планирования `plan_requests(rps: int, targets: list[str], tick_s: float) -> list[Request]` (чистая, без I/O) равномерно делит запросы по целям и даёт около 5% `GET` на несуществующий id.
- [ ] **Step 4: Запустить тесты — красные.** `cd Labs/obs-lab && docker compose run --rm --build payments python -m pytest -q` (compose появится в Task 3; до него — `docker build -t obs-payments payments && docker run --rm obs-payments python -m pytest -q`). Ожидание: FAIL на импорте `app`.
- [ ] **Step 5: Реализовать** модули по Interfaces. Шаблон маршрута — из `scope["route"].path` после вызова приложения; нет маршрута → `"<unmatched>"`. Задержка «банка» — `asyncio.sleep`, ошибка — `random.random() < bank_error_rate`. Хранилище платежей — словарь в памяти (стенд; правило VI 12-factor здесь сознательно не применяется — отметить комментарием). Генератор — фоновая `asyncio`-задача в `lifespan` с тиком 100 мс, httpx `AsyncClient` с таймаутом; ошибки запросов не роняют цикл.
- [ ] **Step 6: `entrypoint.sh`** — если задан `PROMETHEUS_MULTIPROC_DIR`, очищает и создаёт каталог, затем `exec "$@"` (Review Focus 5). Dockerfile по образцу `Labs/kafka-lab/runner/Dockerfile`: `python:3.13-slim`, пользователь без root, зависимости до копирования кода.
- [ ] **Step 7: Тесты зелёные** той же командой. Ожидание: все PASS.
- [ ] **Step 8: Commit**

```bash
git add Labs/obs-lab/payments
git commit -m "obs-lab: сервис payments с метриками и генератор нагрузки"
```

---

### Task 3: Compose-стенд: Prometheus, cAdvisor, Grafana, multiprocess-сервисы

**Риск:** обычный — конфигурация.
**Зависит от:** 1, 2
**Внешнее:** нет — локальный Docker.

**Files:**
- Create: `Labs/obs-lab/compose.yaml`, `Labs/obs-lab/prometheus/prometheus.yml`, `Labs/obs-lab/grafana/provisioning/datasources/prometheus.yaml`, `Labs/obs-lab/grafana/provisioning/dashboards/dashboards.yaml`, `Labs/obs-lab/grafana/dashboards/payments.json`
- Modify: `Makefile` (цели `obslab-up`, `obslab-down`, `.PHONY`)

**Interfaces:**
- Produces (сервисы compose, проект `obs-lab`):
  - `payments` — один процесс uvicorn.
  - `payments-multi-broken` — `uvicorn --workers 4`, без `PROMETHEUS_MULTIPROC_DIR`.
  - `payments-multi` — `uvicorn --workers 4`, `PROMETHEUS_MULTIPROC_DIR=/tmp/prom-multiproc`, через `entrypoint.sh`.
  - `loadgen`, `prometheus` (`127.0.0.1:19090`), `cadvisor` (без публикации порта; если `CADVISOR: нет` — сервиса нет), `grafana` (`127.0.0.1:13000`, анонимный вход с ролью Admin, без пароля — стенд).
  - Задания скрейпа: `payments`, `payments-multi-broken`, `payments-multi`, `loadgen`, `cadvisor`, `prometheus`; `scrape_interval` и `evaluation_interval` `5s`; native histograms — по итогам spike.
  - У каждого сервиса healthcheck, `make obslab-up` = `docker compose -p obs-lab -f Labs/obs-lab/compose.yaml up -d --build --wait`; `make obslab-down` = то же с `down -v`.

- [ ] **Step 1: Проверка до реализации.** `make obslab-up` → ошибка (цели нет).
- [ ] **Step 2: Реализовать** `compose.yaml`, конфиги и цели Makefile. Дашборд Grafana: панели RPS по `route` и `status`, доля ошибок, p50/p95/p99 из гистограммы, in-flight, CPU и память `payments` (cAdvisor или `process_*`).
- [ ] **Step 3: Проверить.** `make obslab-up` завершается с кодом 0; `curl -s 127.0.0.1:19090/api/v1/query --data-urlencode 'query=up' | jq '[.data.result[].value[1]] | unique'` → `["1"]`; Grafana отвечает на `127.0.0.1:13000/api/health`. `make obslab-down` удаляет контейнеры и тома.
- [ ] **Step 4: Commit**

```bash
git add Labs/obs-lab/compose.yaml Labs/obs-lab/prometheus Labs/obs-lab/grafana Makefile
git commit -m "obs-lab: compose со Prometheus, cAdvisor и Grafana"
```

---

### Task 4: Бокс: инструменты `q`, `promql-eval`, `stand` и socket-proxy

**Риск:** высокий — доступ к Docker API (остановка контейнеров хоста), allowlist.
**Зависит от:** 1, 3
**Внешнее:** нет — локальный Docker.

**Files:**
- Create: `Labs/obs-lab/box/Dockerfile`, `pyproject.toml`, `requirements.txt`, `requirements-dev.txt`
- Create: `Labs/obs-lab/box/obsbox/__init__.py`, `promq.py`, `promeval.py`, `stand.py`
- Test: `Labs/obs-lab/box/tests/test_promq.py`, `test_promeval.py`, `test_stand.py`
- Modify: `Labs/obs-lab/compose.yaml` (сервисы `docker-proxy`, `box`)

**Interfaces:**
- Consumes: эндпоинты Task 2, сервисы Task 3.
- Produces (команды в `PATH` бокса, entry points из `pyproject.toml`):
  - `q EXPR [--round N]` — instant-запрос к `http://prometheus:9090`; печать строк `{label="v", ...} value`, метки в алфавитном порядке, строки отсортированы, значение округлено до `N` знаков после запятой (по умолчанию 3); пустой результат → строка `(пусто)`.
  - `promql-eval --series 'METRIC{labels} NOTATION' [--series ...] --expr EXPR --at DURATION [--interval 1m] [--round N]` — значение на синтетических рядах способом `PROMTOOL_PRINT` из spike; формат вывода тот же, что у `q`, пустой результат → `(пусто)`; ошибка разбора выражения → сообщение `promtool` в stderr и код 1.
  - `stand reset` — `POST /admin/reset` у `payments` и `loadgen`, запуск остановленных контейнеров из allowlist, ожидание healthy; `stand stop|start|restart SERVICE`; `stand load RPS [TARGET ...]` (цель — имя сервиса, превращается в `http://<name>:8000`); `stand config key=value ...` → `PUT /admin/config` у `payments`; `stand wait-scrape` — ждёт, пока у всех заданий скрейпа обновится `timestamp(up)` после момента вызова.
  - Allowlist `stand stop|start|restart`: `payments`, `payments-multi`, `payments-multi-broken`, `loadgen`. Контейнер ищется по `/containers/json` (через proxy) по меткам `com.docker.compose.project=obs-lab` и `com.docker.compose.service=<имя>`; действие — `POST /containers/<id>/<action>`.
  - Python: `stand.select_container(containers: list[dict], project: str, service: str) -> str` (id) — чистая функция, `LookupError`, если не найден или не в allowlist.
- Спека говорит «docker.sock только для чтения, по образцу Kafka-лабы»; образец — это proxy с `docker.sock:ro`, поэтому так и делаем: бокс сокета не видит.
- `docker-proxy` — копия блока из `Labs/kafka-lab/compose.yaml` (`wollomatic/socket-proxy`, `-allowfrom=box`, `-allowGET=/containers/json`, `-allowPOST=/containers/[0-9a-f]{12,64}/(start|stop|restart|kill)`, `read_only`, `cap_drop`, комментарии про `DOCKER_GID`). docker.sock монтируется только в proxy, не в бокс.
- Бокс: `python:3.13-slim` + `curl`, `jq`, `bash`; `promtool` копируется multi-stage из образа `prom/prometheus` той же версии; рабочий каталог `/work`; `CMD ["sleep", "infinity"]`; переменные `PROM_URL=http://prometheus:9090`, `DOCKER_PROXY_URL=http://docker-proxy:2375`, `COMPOSE_PROJECT=obs-lab`.

- [ ] **Step 1: Тесты** (pytest, без сети; HTTP подменяется `httpx.MockTransport`):
  - `test_q_formats_sorted_labels_and_rounds` — ответ API с двумя рядами в произвольном порядке → две строки в отсортированном порядке, значение `0.333` при `1/3`.
  - `test_q_empty_prints_placeholder` → `(пусто)`.
  - `test_promeval_counter_reset` — `--series 'c 0+10x10 0+10x5' --expr 'increase(c[15m])' --at 15m` печатает значение, которое выдал `promtool` (тест вызывает настоящий `promtool` в образе; ожидаемое число зафиксировать по первому прогону и сверить руками с определением `increase` — записать расчёт в комментарии теста).
  - `test_promeval_empty_result` → `(пусто)`; `test_promeval_bad_expr_exit_1`.
  - `test_select_container_rejects_foreign_project` и `test_select_container_rejects_not_allowlisted` — `LookupError` (Review Focus 4); `test_select_container_finds_service` → id.
- [ ] **Step 2: Тесты красные:** `docker compose -p obs-lab -f Labs/obs-lab/compose.yaml run --rm --build --no-deps box python -m pytest -q` → FAIL на импорте `obsbox`.
- [ ] **Step 3: Реализовать** модули, Dockerfile, сервисы compose.
- [ ] **Step 4: Тесты зелёные** той же командой.
- [ ] **Step 5: Проверка на живом стенде** (`make obslab-up`, затем `docker compose -p obs-lab exec box ...`): `stand stop payments` → `q 'up{job="payments"}'` после `stand wait-scrape` печатает `0`; `stand reset` → `1`; `stand stop prometheus` → отказ, код не 0, Prometheus работает; `stand load 20 payments` → через 15 с `q 'sum(rate(http_requests_total{job="payments"}[30s]))'` около 20.
- [ ] **Step 6: Commit**

```bash
git add Labs/obs-lab/box Labs/obs-lab/compose.yaml
git commit -m "obs-lab: бокс с q, promql-eval, stand и socket-proxy"
```

---

### Task 5: Запуск блоков со страниц: obs-box.sh, общий извлекатель, verify, тесты

**Риск:** обычный — bash-обвязка под существующими тестами `linux-test`.
**Зависит от:** 4
**Внешнее:** нет.

**Files:**
- Create: `.site/scripts/lib/extract-block.sh`, `.site/scripts/obs-box.sh`, `.site/scripts/obs-box.test.sh`
- Modify: `.site/scripts/linux-box.sh` (удалить `extract_block`, подключить `lib/extract-block.sh`)
- Modify: `Makefile` (`obslab-block`, `obslab-shell`, `obslab-verify`, `obslab-test`, `.PHONY`)
- Create: `Labs/obs-lab/README.md`

**Interfaces:**
- Produces:
  - `lib/extract-block.sh` — функция `extract_block PAGE TITLE` с поведением текущей `linux-box.sh` байт в байт (первая строка — `sh` или `python`, затем тело; код 1, если блока нет или он не один). `k8s-box.sh` и `sql-pg.sh` не трогаются (другие языки ограждений).
  - `obs-box.sh up | down | block PAGE TITLE | verify PAGE | shell`. `up`/`down` — как цели Task 3. `block` — тело во временный файл в `box`, запуск `bash` или `python3 -u` с `timeout -k 5 ${OBS_BOX_TIMEOUT:-180}`, stdin `/dev/null`, код выхода блока наружу, сообщение о таймауте как в `linux-box.sh`. `verify PAGE` — для каждого блока `sh`/`python` с заголовком `PromQL: *` выполнить его и сравнить stdout посимвольно с ближайшим следующим ```` ```text title="Вывод" ````; печать `ok   <title>` / `FAIL <title>` с `diff`; код 1 при любом FAIL или если на странице нет ни одного `PromQL:`-блока.
  - Makefile: `obslab-block PAGE=... TITLE=...`, `obslab-shell`, `obslab-verify PAGE=...`, `obslab-test` = pytest payments + pytest box + `bash .site/scripts/obs-box.test.sh`.

- [ ] **Step 1: Тесты** `obs-box.test.sh` (стиль `linux-box.test.sh`: `ok`/`FAIL`, свой временный каталог): страница-фикстура с блоками `sh` `PromQL: ok` (вывод совпадает), `PromQL: bad` (не совпадает), живым `sh` `live`, `python` `py`; проверки: `block` печатает вывод и передаёт код выхода; `verify` на фикстуре печатает `ok   PromQL: ok`, `FAIL PromQL: bad` и выходит с 1; `verify` на странице без `PromQL:`-блоков → код 1; smoke — все цели `up == 1`.
- [ ] **Step 2: Тесты красные:** `make obslab-test` → FAIL (скрипта нет).
- [ ] **Step 3: Вынести `extract_block`** в `lib/extract-block.sh`, подключить из `linux-box.sh`; `make linux-test` — зелёный (поведение не изменилось).
- [ ] **Step 4: Реализовать** `obs-box.sh` и цели Makefile.
- [ ] **Step 5: Тесты зелёные:** `make obslab-test`, `make linux-test`.
- [ ] **Step 6: `Labs/obs-lab/README.md`** — состав стенда, порты, команды `make obslab-*`, команды бокса (`q`, `promql-eval`, `stand`) с примерами, правило: живой блок начинается с `stand reset` и ставит `trap 'stand reset' EXIT` (Review Focus 3), `PromQL:`-блоки только для синтетики.
- [ ] **Step 7: Commit**

```bash
git add .site/scripts/lib .site/scripts/obs-box.sh .site/scripts/obs-box.test.sh .site/scripts/linux-box.sh Makefile Labs/obs-lab/README.md
git commit -m "obs-lab: запуск блоков страниц, verify и тесты"
```

---

### Задачи 6–8: страницы — общее

Для каждой страницы:
- Файл в `Бэкенд/Observability/`, тон и глубина — как `Бэкенд/Очереди/Kafka/Когда двигать offset.md`: frontmatter `title`, строка «Рядом: ...», абзац **Суть**, разделы техники с блоками кода и «Вывод», `## Бизнес-кейс` (платежи), `## Что спросят дальше`.
- Каждый блок «Вывод» снят командой `make obslab-block` по блоку над ним; синтетические блоки — `PromQL: ...` на `promql-eval`; живые блоки начинаются с `stand reset` и `trap 'stand reset' EXIT`.
- Абзац «Как читать выводы» в начале: стенд `Labs/obs-lab`, версии из spike, живые числа у читателя будут другими, синтетические — те же.
- Проверка задачи: `make obslab-verify PAGE="Бэкенд/Observability/<страница>.md"` зелёный; каждый живой блок перезапущен и вывод совпадает по смыслу; `make check` зелёный. Страница добавляется в sidebar в этой же задаче: группа `Observability` в «Бэкенд» после «Очереди» (`pages('Бэкенд/Observability', [...])`); первая выполненная задача её создаёт, обзорную страницу первой в списке ставит Task 9.
- Риск — обычный (документация); ревью — на соответствие спеке и на совпадение выводов с блоками.

### Task 6: Страница «Типы метрик Prometheus»

**Риск:** обычный — документация.
**Зависит от:** 5
**Внешнее:** нет.

**Files:**
- Create: `Бэкенд/Observability/Типы метрик Prometheus.md`
- Modify: `.site/astro.config.mjs` (группа `Observability` в `Бэкенд` после `Очереди`)

Разделы и блоки (заголовки блоков фиксированы, чтобы ревью могло сверить):
- **Pull-модель и `/metrics`** — живой `sh` «Выдача /metrics» (`curl payments:8000/metrics` с фильтром по `http_` и `bank_`): `# HELP`, `# TYPE`, `_total`, `_bucket{le}`, `_sum`, `_count`; `up` и что он значит.
- **Counter, gauge, histogram, summary** — таблица «тип → что хранится → когда брать → агрегируется ли»; summary в Python-клиенте без квантилей (виден в выводе `bank_call_duration_seconds`) — проверено на стенде.
- **Бакеты** — как выбирать под SLO (порог 300 мс должен быть границей бакета); ссылка на раздел квантилей в [[PromQL на практике]]. Native histograms — по `NATIVE_HISTOGRAMS`: живой блок «Native histogram» или пометка «на стенде не показано, потому что ...».
- **CPU и память** — живой «CPU процесса» (`stand load 50 payments`, `q 'rate(process_cpu_seconds_total{job="payments"}[30s])'` — доля ядра) и «Память процесса» (`process_resident_memory_bytes`); контейнер — по `CADVISOR`: блок «Working set и RSS» и «Троттлинг CPU» (`rate(container_cpu_cfs_throttled_periods_total[30s]) / rate(container_cpu_cfs_periods_total[30s])`) или cgroup-файлы `memory.current` и `cpu.stat` с пометкой. Ссылка на [[Ресурсы и остановка в Kubernetes]].
- **Несколько воркеров: multiprocess** — живой «Счётчик прыгает» (10 раз `curl payments-multi-broken:8000/metrics | grep` по одной строке `http_requests_total` при нагрузке — значения не монотонны), живой «Multiprocess исправлен» (то же на `payments-multi` — монотонно), ограничения: `process_*` пропадают, режимы gauge (`livesum`), очистка каталога при старте.

- [ ] **Step 1:** написать страницу, снимая выводы `make obslab-block`.
- [ ] **Step 2:** sidebar; `make check` зелёный.
- [ ] **Step 3: Commit** `git add "Бэкенд/Observability/Типы метрик Prometheus.md" .site/astro.config.mjs && git commit -m "Observability: страница «Типы метрик Prometheus»"`

### Task 7: Страница «PromQL на практике»

**Риск:** обычный — документация.
**Зависит от:** 5
**Внешнее:** нет.

**Files:**
- Create: `Бэкенд/Observability/PromQL на практике.md`
- Modify: `.site/astro.config.mjs`

Раздел-введение без блоков: мгновенный и диапазонный вектор, окно запроса относительно интервала скрейпа.

Синтетические блоки (все `PromQL: ...`, проверяются `obslab-verify`):
- `PromQL: rate, irate и increase` — счётчик с неравномерным ростом.
- `PromQL: сброс счётчика` — `0+10x10 0+10x5`: `rate` и `increase` переживают сброс, `delta` — нет.
- `PromQL: increase не целый` — экстраполяция на границах окна.
- `PromQL: sum(rate) против rate(sum)` — две реплики, одна перезапустилась; `rate(sum(...))` записывается через подзапрос `rate(sum(c)[5m:1m])`, показать провал.
- `PromQL: доля ошибок` — `sum by (route) (rate(...{status=~"5.."}[5m])) / sum by (route) (rate(...[5m]))`, `on`/`ignoring` при разных метках.
- `PromQL: p95 p98 p99 по гистограмме` — `histogram_quantile` с `sum by (le)`.
- `PromQL: точность p98 на грубых бакетах` — одни и те же наблюдения, разложенные по бакетам по умолчанию и по бакетам с границей у порога; показать ошибку интерполяции.
- `PromQL: среднее перцентилей` — две реплики с разным распределением: `avg(histogram_quantile(...))` против `histogram_quantile(0.99, sum by (le) (...))`.

Живые блоки:
- «Окно меньше интервала скрейпа» — `rate(...[5s])` при скрейпе 5s → пусто; правило «окно не меньше 4× интервала».
- «absent и staleness» — `stand stop payments`, `stand wait-scrape`, затем `q 'up{job="payments"}'` (ожидается `0`), `q 'http_requests_total{job="payments"}'` (ряд пропал сразу благодаря маркеру устаревания, а не через 5 минут lookback) и `q 'absent(http_requests_total{job="payments"})'` (ожидается `1`). Если Prometheus ведёт себя иначе — на странице наблюдаемое поведение.
- «Перезапуск сбрасывает счётчик» — `stand restart payments`, `resets(http_requests_total{job="payments"}[2m])`.
- Recording rules — раздел с правилом в `prometheus/rules/` не добавляется (вне блока 1 конфиг правил не нужен); показать синтаксис правила текстом и объяснить, когда оно ускоряет запрос.

- [ ] **Step 1:** написать страницу; `make obslab-verify PAGE="Бэкенд/Observability/PromQL на практике.md"` зелёный.
- [ ] **Step 2:** sidebar; `make check` зелёный.
- [ ] **Step 3: Commit** `git commit -m "Observability: страница «PromQL на практике»"` (add по путям).

### Task 8: Страница «Кардинальность метрик»

**Риск:** обычный — документация.
**Зависит от:** 5
**Внешнее:** нет.

**Files:**
- Create: `Бэкенд/Observability/Кардинальность метрик.md`
- Modify: `.site/astro.config.mjs`

- **Суть и счёт** — ряд = имя + уникальный набор меток; `PromQL: число рядов` на синтетике (`count(...)`, `count by (route)`); умножение мощностей меток (метод × маршрут × статус × бакеты гистограммы).
- Живой «Метка с id» — `stand config label_mode=raw`, `stand load 100 payments`, замер `prometheus_tsdb_head_series` и `count({__name__=~"http_request.*", job="payments"})` до и через 60 с; затем `label_mode=route` и тот же замер — рост остановился.
- Живой «Кто виноват» — `topk(5, count by (__name__) ({job="payments"}))` и `curl prometheus:9090/api/v1/status/tsdb | jq` (`seriesCountByMetricName`, `labelValueCountByLabelName`).
- **Стоимость и что делать** — память head-блока, медленные запросы, шаблон маршрута, бакетизация значений, идентификаторы — в логи и трейсы; exemplars — абзац со ссылкой «подробно — в блоке про трассировку» (страницы ещё нет — простой текст, не вики-ссылка).

- [ ] **Step 1:** написать страницу; `make obslab-verify` зелёный.
- [ ] **Step 2:** sidebar; `make check` зелёный.
- [ ] **Step 3: Commit** `git commit -m "Observability: страница «Кардинальность метрик»"`.

---

### Task 9: Обзор Observability, ссылки, проверка выводов в тестах

**Риск:** обычный — документация и навигация.
**Зависит от:** 6, 7, 8
**Внешнее:** нет.

**Files:**
- Create: `Бэкенд/Observability/Observability.md`
- Modify: `.site/astro.config.mjs` (обзор — первая страница группы), `Бэкенд/Чек-лист бэкенда.md` (строка «Рядом» — ссылка на [[Observability]]; блок чек-листа — в блоке 3), `Бэкенд/Очереди/Kafka/Консьюмер и группы Kafka.md` (лаг — ссылка на [[PromQL на практике]]), `Бэкенд/Базы данных/Redis/Персистентность и память Redis.md` (память — ссылка на [[Типы метрик Prometheus#CPU и память]]), `Бэкенд/Очереди/RabbitMQ/Эксплуатация RabbitMQ.md` (раздел «Management API и метрики» — ссылка на [[Типы метрик Prometheus]]), `index.md` (если там перечислены разделы «Бэкенда»), `.site/scripts/obs-box.test.sh` (в конце — `verify` по трём страницам)

- [ ] **Step 1:** `Observability.md` — суть трёх сигналов (логи, метрики, трейсы) и ошибок в 5–7 строк, «Страницы по порядку чтения» (три страницы блока 1), «Как читать выводы» про стенд; пометка, что трассировка, OpenTelemetry, SLO и логи появятся позже — без вики-ссылок на несуществующие страницы.
- [ ] **Step 2:** обратные ссылки в перечисленных статьях — одной фразой в существующем месте, не новыми разделами; якоря проверить по фактическим заголовкам.
- [ ] **Step 3:** `obs-box.test.sh` — `verify` по трём страницам; `make obslab-test` зелёный.
- [ ] **Step 4:** `make check` зелёный.
- [ ] **Step 5: Commit** `git commit -m "Observability: обзор, ссылки из статей, проверка выводов страниц"` (add по путям).
