# Spike стенда Prometheus: версии, native histograms, cAdvisor, печать значений promtool (результаты)

Стенд: Docker Desktop (macOS, Apple Silicon), Docker Engine 29.5.3, linux/arm64, ядро VM 6.12.76-linuxkit, cgroup v2.
Образы: `prom/prometheus:v3.16.0`, `ghcr.io/google/cadvisor:v0.61.1`, `python:3.13.18-slim-trixie`.
Одноразовые скрипты и compose-файлы: `/tmp/obsspike/` (вне репозитория), compose-проект `obsspike`, после проверок удалён (`down -v`).
Версии взяты из GitHub releases и PyPI на 2026-12-08, а не по памяти.

## Сводка

| Проверка | Результат | Что меняется в плане |
|---|---|---|
| Версии | Prometheus 3.16.0, Grafana 13.3.2, cAdvisor 0.61.1, prometheus_client 0.26.0 и др. (таблица ниже) | Зафиксировать эти теги в compose и `requirements` |
| `NATIVE_HISTOGRAMS` | **нет** | Страница: теория плюс пометка «на стенде не показано», причина ниже; в сервисе только классические гистограммы |
| `CADVISOR` | **полностью** (нужны `docker.sock` и `containerd.sock`) | cAdvisor в стенде, метрики памяти и CPU по сервисам compose; `throttled`/`periods` только для контейнеров с лимитом CPU |
| `PROMTOOL_PRINT` | `promtool test rules` с заведомо неверным `exp_samples`, разбор строки `got:` | Раннер «значение на синтетике» вызывает `promtool test rules` и парсит `got:` (формат ниже) |

## 1. Версии

| Компонент | Версия | Дата | Release notes |
|---|---|---|---|
| `prom/prometheus` | v3.16.0 | 2026-11-05 | https://github.com/prometheus/prometheus/releases/tag/v3.16.0 |
| `grafana/grafana` | 13.3.2 | 2026-11-24 | https://github.com/grafana/grafana/releases/tag/v13.3.2 |
| cAdvisor | v0.61.1 | 2026-11-18 | https://github.com/google/cadvisor/releases/tag/v0.61.1 |
| `prometheus_client` | 0.26.0 | 2026-07-24 | https://github.com/prometheus/client_python/releases/tag/v0.26.0 |
| `fastapi` | 0.165.2 | 2026-12-05 | https://pypi.org/project/fastapi/0.165.2/ |
| `uvicorn` | 0.56.0 | 2026-12-07 | https://pypi.org/project/uvicorn/0.56.0/ |
| `httpx` | 0.29.0 | 2026-11-26 | https://pypi.org/project/httpx/0.29.0/ |
| `python` (образ) | 3.13.18-slim-trixie | 2026-11-28 | https://www.python.org/downloads/release/python-31318/ ; образ https://hub.docker.com/_/python (digest `sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7`, тот же, что у прогонов на плавающем `3.13-slim`) |
| `pytest` | 9.2.0 | 2026-10-27 | https://pypi.org/project/pytest/9.2.0/ |
| `wollomatic/socket-proxy` | 1.14.0 | 2026-11-21 | https://github.com/wollomatic/socket-proxy/releases/tag/1.14.0 (остаётся последней, как в Kafka-лабе) |

- Образ cAdvisor: `ghcr.io/google/cadvisor:v0.61.1` скачивается; `gcr.io/cadvisor/cadvisor:v0.61.1` — нет (`not found`). Брать ghcr.
- `promtool` внутри `prom/prometheus:v3.16.0` (`promtool, version 3.16.0`), отдельный образ не нужен: `--entrypoint promtool`.
- Grafana и socket-proxy в spike не запускались, версии только по release notes.

## 2. Native histograms: `NATIVE_HISTOGRAMS: нет`

Причина отказа в двух частях.

1. `prometheus_client` 0.26.0 не создаёт native histogram. Сигнатура `Histogram(name, documentation, labelnames, ..., buckets)`: параметров для native нет,
   классический `Histogram` всегда считает бакеты. В библиотеке есть только тип `NativeHistogram` в `samples.py` с комментарием
   `# NativeHistogram is experimental and subject to change at any time` и вывод такого сэмпла в OpenMetrics 2.0 (`openmetrics/exposition.py`,
   при `version < 2.0.0` такие сэмплы пропускаются). Получить native можно только самописным коллектором, который сам собирает спаны и дельты.
2. Prometheus 3.16.0 такой вывод не принимает «из коробки» и не разобрал его на практике. Проверка: коллектор отдаёт
   `NativeHistogram(count=10, sum=5.5, schema=3, zero_threshold=2.9e-39, zero_count=0, pos_spans=[(0,2)], pos_deltas=[4,2])`,
   Prometheus с `scrape_native_histograms: true` и `scrape_protocols: [OpenMetricsText2.0.0, PrometheusProto, OpenMetricsText1.0.0, PrometheusText0.0.4]`.
   - Без флага: цель `down`, `received OpenMetrics 2.0 Content-Type "application/openmetrics-text; version=2.0.0; ...", but the openmetrics2 feature flag is not enabled and no fallback_scrape_protocol specified`. Заголовок `Accept` Prometheus 3.16 действительно ставит `application/openmetrics-text;version=2.0.0` первым, клиент его принимает и отвечает 2.0.
   - С `--enable-feature=openmetrics2`: цель `down`, `unknown composite field, got "positive_d" ("INVALID") while parsing: "nh_demo_seconds {count:10,sum:5.5,schema:3,zero_threshold:2.938735877055719e-39,zero_count:0,positive_spans:[0:2],positive_d"`.
     Клиент пишет поля `positive_spans`/`positive_deltas`, парсер Prometheus 3.16 их не принимает: форматы эксперимента расходятся, запрос `nh_demo_seconds` пуст.
   Рабочий путь (protobuf-экспозиция) у Python-клиента отсутствует: `PrometheusProto` он не отдаёт.

Итог: native histograms не показываем на стенде. Страница даёт теорию (экспоненциальные бакеты, `schema`, `histogram_quantile` по native) и пометку
«на стенде не показано: `prometheus_client` 0.26 не умеет их создавать, а его экспериментальный вывод OpenMetrics 2.0 не разбирается Prometheus 3.16».
Конфиг для будущего: `scrape_native_histograms: true` на уровне job (в 3.16 ключ есть), клиент на Go или Java.
Перепроверить при выходе `prometheus_client` с поддержкой native в `Histogram`.

## 3. cAdvisor на Docker Desktop: `CADVISOR: полностью`

Стенд проверки: контейнеры `limited` (`mem_limit: 128m`, `cpus: 0.5`, `python -c "while True: pass"`), `idle` (`sleep infinity`), `cadvisor`.
Через 30 с после старта в `/metrics` по сервисам compose есть все пять метрик:

| Метрика | `limited` | `idle` |
|---|---|---|
| `container_memory_working_set_bytes` | 4.5e6 | 6.9e5 |
| `container_memory_rss` | 3.9e6 | 9.8e4 |
| `container_cpu_usage_seconds_total` | 53.27 (растёт) | 0.0119 |
| `container_cpu_cfs_periods_total` | 1069 | **нет** |
| `container_cpu_cfs_throttled_periods_total` | 1064 | **нет** |

Дополнительно: `container_spec_memory_limit_bytes` = 134217728 (128 MiB) у `limited` и 0 без лимита; `container_spec_cpu_quota` = 50000 (0.5 CPU при периоде 100000).
Сработавший троттлинг виден: 1064 из 1069 периодов. `cfs_*` есть только у контейнера с лимитом CPU (у `idle` без `cpus` ряда нет, это норма, а не отказ).

Метки (ряд `limited`): `container_label_com_docker_compose_service="limited"`, `container_label_com_docker_compose_project="obsspike"`,
`name="obsspike-limited-1"`, `image="python:3.13-slim"` (так было при проверке; позже образ закреплён как `python:3.13.18-slim-trixie` с тем же digest, поэтому в стенде с пином метка будет `python:3.13.18-slim-trixie`), `id="/docker/<id>"`. Метки `service` без префикса нет: в запросах `container_label_com_docker_compose_service`
(на скрейпе переименовать через `metric_relabel_configs`, если нужно короткое `service`).
Кроме контейнеров compose в выводе есть служебные ряды без имени (`id="/"`, `/docker`, `/docker/buildx`, `/kubepods` и т.п.), с пустыми `container_label_*`:
фильтровать запросами `{container_label_com_docker_compose_service!=""}` или `name!=""`.

### Рабочие флаги и тома

```yaml
cadvisor:
  image: ghcr.io/google/cadvisor:v0.61.1
  privileged: true
  devices: ["/dev/kmsg"]
  volumes:
    - /:/rootfs:ro
    - /var/run/docker.sock:/var/run/docker.sock:ro
    - /run/containerd/containerd.sock:/run/containerd/containerd.sock:ro
    - /sys:/sys:ro
    - /var/lib/docker/:/var/lib/docker:ro
    - /dev/disk/:/dev/disk:ro
  ports: ["18080:8080"]
```

Флаги запуска не понадобились. Путь к ним такой (три итерации):

1. Стандартный набор с `/var/run:/var/run:ro`, без сокета Docker: в `/metrics` ряды есть только для cgroup (`id="/docker/<hash>"`), без `name` и без меток compose. Лог: `Registration of the docker container factory failed: ... failed to connect to the docker API at unix:///var/run/docker.sock`.
2. Добавлен `/var/run/docker.sock`: фабрика docker всё равно не зарегистрировалась (`unable to create containerd client: ... /run/containerd/containerd.sock: no such file or directory`). Docker 29 использует containerd image store, cAdvisor ходит ещё и в containerd.
3. Добавлен `/run/containerd/containerd.sock`: `Registration of the docker container factory successfully`, `Registration of the containerd container factory successfully`, метки и `name` появились.

Оговорки:
- cAdvisor с `privileged: true` и доступом к `docker.sock` фактически имеет полный доступ к Docker: в стенде не публиковать порт 8080 наружу (только сеть compose). Через socket-proxy (как в Kafka-лабе) связку не проверял: прокси должен пропускать `GET /containers/json`, `/info`, `/version`, `/images`, `/events`, и `containerd.sock` проксировать им нельзя. Проверять в задаче, где подключается cAdvisor.
- Предупреждение `Failed to get system UUID: open /etc/machine-id` в логе безвредно.
- Проверка на Docker Desktop с cgroup v2; на Linux-хосте пути и набор метрик могут отличаться.

## 4. Печать значения PromQL на синтетике: `PROMTOOL_PRINT: promtool test rules + got:`

Способ: `promtool test rules <file>` с `exp_samples`, который заведомо не совпадёт. Инструмент считает выражение на рядах в нотации `0+10x10 0+10x5` и печатает фактическое значение в строке `got:`.
Кандидат 2 (`tsdb create-blocks-from openmetrics` + временный Prometheus) не понадобился.

Все файлы лежат в одном каталоге `<dir>` вместе с `r.yml` (одна строка `groups: []`: `rule_files` в тестовом файле обязателен, пустой набор правил годится).
Запуск каждого: `docker run --rm -v <dir>:/pt --entrypoint promtool prom/prometheus:v3.16.0 test rules /pt/<файл> 2>&1 >/dev/null`, код возврата 1 при любом расхождении.
Потоки: **результат (блоки `FAILED:`, `expr:`, `exp:`, `got:` и строки `err:`) `promtool` пишет в stderr**. В stdout только строка `Processing test file: <путь>` и пустые строки, значений там нет.
Поэтому раннер читает stderr (редирект `2>&1 >/dev/null` оставляет только его; при `2>&1` без `>/dev/null` пустые строки stdout перемешиваются со stderr непредсказуемо).
Вывод ниже — stderr, снятый повторным прогоном по показанным файлам, без правок; завершающие пустые строки опущены. Три прогона подряд дали одинаковый результат (md5 совпал).

Заведомо неверный ожидаемый ряд (`labels: 'x'`) печатается в `exp:`. Файл `t2.yml`:

```yaml
rule_files: [r.yml]
evaluation_interval: 1m
tests:
  - interval: 1m
    input_series:
      - series: 'req_total{job="a"}'
        values: '0+10x10 0+10x5'
      - series: 'gap{job="a"}'
        values: '1 2 _ _ 5'
      - series: 'h{job="a"}'
        values: '{{schema:0 sum:5 count:4 buckets:[1 2 1]}}+{{schema:0 sum:1 count:1 buckets:[1]}}x5'
    promql_expr_test:
      - expr: req_total > 1000
        eval_time: 10m
        exp_samples:
          - {labels: 'x{a="b"}', value: 1}
      - expr: scalar(sum(req_total))
        eval_time: 10m
        exp_samples:
          - {labels: 'x', value: 1}
      - expr: increase(req_total[10m])
        eval_time: 12m
        exp_samples:
          - {labels: 'x', value: 1}
      - expr: gap
        eval_time: 3m
        exp_samples:
          - {labels: 'x', value: 1}
      - expr: h
        eval_time: 3m
        exp_samples:
          - {labels: 'x', value: 1}
      - expr: histogram_quantile(0.5, h)
        eval_time: 3m
        exp_samples:
          - {labels: 'x', value: 1}
      - expr: histogram_count(h)
        eval_time: 3m
        exp_samples:
          - {labels: 'x', value: 1}
      - expr: 1/0
        eval_time: 3m
        exp_samples:
          - {labels: 'x', value: 1}
```

Вывод:

```text
  FAILED:
    expr: "req_total > 1000", time: 10m,
        exp: {__name__="x", a="b"} 1E+00
        got: nil
    expr: "scalar(sum(req_total))", time: 10m,
        exp: {__name__="x"} 1E+00
        got: {} 1E+02
    expr: "increase(req_total[10m])", time: 12m,
        exp: {__name__="x"} 1E+00
        got: {job="a"} 8.888888888888889E+01
    expr: "gap", time: 3m,
        exp: {__name__="x"} 1E+00
        got: {__name__="gap", job="a"} 2E+00
    expr: "h", time: 3m,
        exp: {__name__="x"} 1E+00
        got: {__name__="h", job="a"} {{count:7 sum:8 counter_reset_hint:not_reset buckets:[4 2 1]}}
    expr: "histogram_quantile(0.5, h)", time: 3m,
        exp: {__name__="x"} 1E+00
        got: {job="a"} 9.170040432046712E-01
    expr: "histogram_count(h)", time: 3m,
        exp: {__name__="x"} 1E+00
        got: {job="a"} 7E+00
    expr: "1/0", time: 3m,
        exp: {__name__="x"} 1E+00
        got: {} +Inf
```

Несколько рядов и пустой `exp_samples`. Файл `t.yml`:

```yaml
rule_files: [r.yml]
evaluation_interval: 1m
tests:
  - interval: 1m
    input_series:
      - series: 'req_total{job="a"}'
        values: '0+10x10 0+10x5'
      - series: 'req_total{job="b"}'
        values: '0+5x15'
    promql_expr_test:
      - expr: rate(req_total[5m])
        eval_time: 10m
        exp_samples: []
      - expr: sum(req_total)
        eval_time: 10m
        exp_samples: []
      - expr: req_total
        eval_time: 10m
        exp_samples: []
      - expr: req_total > 1000
        eval_time: 10m
        exp_samples: []
```

Вывод (четвёртое выражение, `req_total > 1000`, даёт пустой результат при `exp_samples: []`, тест проходит и блока в выводе нет):

```text
  FAILED:
    expr: "rate(req_total[5m])", time: 10m,
        exp: nil
        got: {job="a"} 1.6666666666666666E-01, {job="b"} 8.333333333333333E-02
    expr: "sum(req_total)", time: 10m,
        exp: nil
        got: {} 1.5E+02
    expr: "req_total", time: 10m,
        exp: nil
        got: {__name__="req_total", job="a"} 1E+02, {__name__="req_total", job="b"} 5E+01
```

Ошибка разбора выражения (опечатка `rate(req_total[5m`). Файл `t3.yml`:

```yaml
rule_files: [r.yml]
evaluation_interval: 1m
tests:
  - interval: 1m
    input_series:
      - series: 'req_total{job="a"}'
        values: '0+10x10 0+10x5'
      - series: 'gap{job="a"}'
        values: '1 2 _ _ 5'
      - series: 'h{job="a"}'
        values: '{{schema:0 sum:5 count:4 buckets:[1 2 1]}}+{{schema:0 sum:1 count:1 buckets:[1]}}x5'
    promql_expr_test:
      - expr: rate(req_total[5m
        eval_time: 10m
        exp_samples:
          - {labels: 'x{a="b"}', value: 1}
```

Вывод:

```text
  FAILED:
    expr: "rate(req_total[5m", time: 10m, err: 1:18: parse error: unclosed left parenthesis
```

Формат, по которому парсить `got:` (для реализации раннера):

- Всё ниже — про stderr (см. выше); stdout не разбирать.
- Блок на выражение: строка `    expr: "<expr>", time: <t>,`, затем `        exp: ...` и `        got: ...` (8 пробелов). Ошибка вместо `exp/got`: та же первая строка, но заканчивается на `, err: <текст>` (одна строка).
- `got:` — всегда одна строка. Ряды разделены `, ` (запятая с пробелом): `{labels} value, {labels} value`. Метки в `{...}`, без `__name__` у результата функций и агрегаций (`rate`, `sum`, `histogram_quantile`), с `__name__` у голого селектора.
  Значение с запятой внутри метки сломает наивное разбиение по `, `: разбирать от `}` до пробела, либо не использовать такие метки на синтетике.
- Скаляр (`scalar(...)`, `1/0`) печатается как вектор без меток: `got: {} 1E+02`, `got: {} +Inf`.
- Число в форме Go `%E`: `1E+02`, `1.5E+02`, `1.6666666666666666E-01`, `+Inf`; `float()` в Python разбирает все эти формы, включая `+Inf`. Это полная точность float64.
- **Пустой результат**: `got: nil`, но только если `exp_samples` не пуст. При `exp_samples: []` и пустом результате тест проходит, и блока в stderr нет вообще (код возврата 0), поэтому всегда подставлять заведомо неверный ожидаемый ряд, а отсутствие блока `expr:` считать сбоем раннера.
- Нативная гистограмма: `got: {labels} {{count:7 sum:8 counter_reset_hint:not_reset buckets:[4 2 1]}}`. Число вместо значения заменено текстом `{{...}}`, у `histogram_quantile`/`histogram_count` результат обычный float.
- Строка `exp:` показывает `__name__` из `labels: 'x'` и в разборе не нужна.
- Нотация рядов: `0+10x10 0+10x5` разворачивается инструментом (после `x10` идёт 11 точек, затем следующий отрезок), `_` — пропуск (на 3m вернулось последнее значение 2 в пределах lookback 5m), `{{schema:0 sum:5 count:4 buckets:[1 2 1]}}+{{...}}x5` — гистограммный ряд.
- Одна проверка: выражение — один блок `promql_expr_test` с одним `eval_time`. Диапазон (график) инструмент не печатает: для ряда по времени нужно несколько `eval_time` в одном тесте.
- Числа `got:` в полной точности float64: при показе в лабе округлять.

## Что подстроено в плане

- Версии из таблицы раздела 1 в compose и зависимости; образ cAdvisor с ghcr.
- Страница о native histograms: теория без стенда (раздел 2).
- cAdvisor: два сокета (Docker и containerd), метки `container_label_com_docker_compose_service`, фильтр служебных рядов; `cfs_*` только при лимите CPU.
- «Значение на синтетике»: раннер генерирует YAML для `promtool test rules`, парсит `got:`, пустой результат ловит через `got: nil` с заведомо неверным ожидаемым.
