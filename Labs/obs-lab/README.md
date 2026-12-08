# obs-lab: стенд наблюдаемости

Стенд для страниц `Бэкенд/Observability/`. Compose-проект `obs-lab`, файл `compose.yaml`.

## Состав

| Сервис | Что это | Порт на хосте |
|---|---|---|
| `payments` | одиночный процесс платёжного сервиса с метриками и admin-ручками | нет |
| `payments-multi-broken` | 4 воркера без multiprocess-режима: счётчики «прыгают» между скрейпами | нет |
| `payments-multi` | 4 воркера с multiprocess-режимом: `/metrics` собирает значения всех воркеров | нет |
| `loadgen` | генератор нагрузки | нет |
| `prometheus` | Prometheus | `127.0.0.1:19090` |
| `cadvisor` | метрики контейнеров | нет |
| `grafana` | Grafana | `127.0.0.1:13000` |
| `docker-proxy` | узкий allowlist Docker API для `stand` | нет |
| `box` | `q`, `promql-eval`, `stand`, `promtool`, `curl`, `jq` | нет |

У `payments` задан лимит `cpus: 0.25` и `mem_limit: 256m`: без лимита CPU cAdvisor не отдаёт `container_cpu_cfs_*`, и троттлинг не виден.

Переключатели `stand config` действуют только на одиночный `payments`; `payments-multi*` показывают лишь multiprocess-метрики.

## Команды (из корня репозитория)

```
make obslab-up                                   # поднять стенд
make obslab-down                                 # погасить и удалить тома
make obslab-block PAGE="Бэкенд/Observability/X.md" TITLE="имя блока"
make obslab-verify PAGE="Бэкенд/Observability/X.md"
make obslab-shell                                # bash в боксе
make obslab-test                                 # pytest payments + pytest box + obs-box.test.sh
```

`obslab-test` сам поднимает стенд (`obs-box.sh up`) и гасит его в конце; тесты payments и box идут в своих образах без стенда.

## Команды бокса

```
q 'sum(rate(payments_requests_total[1m]))' --round 2         # instant-запрос к Prometheus
promql-eval --series 'm{a="1"} 1 2 3' --expr 'rate(m[2m])' --at 3m --interval 1m
stand reset                                                  # вернуть исходное состояние (идемпотентно, с ограничением по времени)
stand stop|start|restart payments-multi
stand load 20 payments payments-multi                        # rps, затем цели
stand config bank_delay_ms=500 bank_error_rate=0.1 label_mode=...
stand wait-scrape                                            # дождаться свежего скрейпа
```

## Правила блоков на страницах

- Живой блок (`sh`/`python` с обычным заголовком) начинается с `stand reset` и ставит `trap 'stand reset' EXIT`.
- Блоки с заголовком `PromQL: ...` — только для синтетики (`promql-eval`): детерминированные, `make obslab-verify` сверяет их stdout посимвольно с ближайшим следующим блоком ```` ```text title="Вывод" ````. Живые блоки этот префикс не используют.
- Блок запускается в боксе (`/work`), stdin — `/dev/null`, лимит — `OBS_BOX_TIMEOUT` (по умолчанию 180 с).
