---
title: Типы метрик Prometheus
---

Рядом: [[Ресурсы и остановка в Kubernetes]] · [[Память в Linux]] · [[Контейнеры изнутри]] · [[Консьюмер и группы Kafka]]

**Суть.** Prometheus сам приходит за метриками (pull): сервис отдаёт текущие значения по HTTP в текстовом формате, сервер раз в интервал скрейпа забирает их и пишет как временные ряды. Тип метрики (counter, gauge, histogram, summary) говорит, что хранится в ряду и какие операции над ним осмысленны: у счётчика берут `rate`, у gauge смотрят значение как есть, у гистограммы считают квантили по бакетам. Ошибка в выборе типа или в способе запуска (несколько воркеров без multiprocess-режима) даёт правдоподобные, но неверные графики.

**Как читать выводы.** Стенд — `Labs/obs-lab` (Docker Desktop, Prometheus 3.16.0, cAdvisor 0.61.1, Grafana 13.3.2, `prometheus_client` 0.26.0). Поднять: `make obslab-up`; блок запускается `make obslab-block PAGE="Бэкенд/Observability/Типы метрик Prometheus.md" TITLE="<имя>"`, вывод ниже снят именно так. Счётчики кумулятивны с момента старта сервиса: `stand reset` сбрасывает только переключатели `stand config` и нагрузку и сервисы не перезапускает, поэтому в блоках значения счётчиков включают нагрузку предыдущих блоков (например, `6071.0` в «Выдача /metrics» при 20 запросах в секунду: это не за 10 секунд, а накопленное с запуска стенда), а у вас на свежем стенде они будут меньше. Каждый живой блок начинается с `stand reset` и по выходу снова вызывает его. Живые числа (значения счётчиков, память, доли CPU) у вас будут другими, порядок и форма вывода те же. У сервиса `payments` на стенде лимит `cpus: 0.25` и `mem_limit: 256m`: без него cAdvisor не отдаёт данные по троттлингу CPU. На этой странице нет синтетических блоков (`PromQL: ...`): типы метрик показывает живой сервис.

## Pull-модель и `/metrics`

Сервис не знает о Prometheus: он только держит в памяти значения и отдаёт их на `GET /metrics`. Prometheus по списку целей (`scrape_configs`) раз в `scrape_interval` (на стенде 5 секунд) делает такой запрос и сам ставит время на каждый образец. Следствия: цель, которая упала, видна по самому факту неудачного скрейпа, а не по тишине; метрику можно посмотреть руками через `curl`; частоту сбора выбирает сервер.

Каждый скрейп сам порождает ряд `up` с метками `job` и `instance`: `1`, если скрейп удался, `0`, если нет (цель недоступна, таймаут, невалидный ответ). `up == 0` — первая проверка «жива ли цель», но не «здоров ли сервис»: `up` говорит только о том, что `/metrics` ответил.

```sh title="Выдача /metrics"
stand reset
trap 'stand reset' EXIT
stand load 20 payments
sleep 10
curl -s payments:8000/metrics | grep -E '^(# (HELP|TYPE) )?(http_|bank_)' | grep -v -e '_created' -e 'GET'
echo '--- up'
q 'up{job="payments"}'
```

```text title="Вывод"
# HELP http_requests_total HTTP requests by method, route and status.
# TYPE http_requests_total counter
http_requests_total{method="POST",route="/payments",status="201"} 6071.0
# HELP http_request_duration_seconds HTTP request duration.
# TYPE http_request_duration_seconds histogram
http_request_duration_seconds_bucket{le="0.005",method="POST",route="/payments"} 0.0
http_request_duration_seconds_bucket{le="0.01",method="POST",route="/payments"} 0.0
http_request_duration_seconds_bucket{le="0.025",method="POST",route="/payments"} 4392.0
http_request_duration_seconds_bucket{le="0.05",method="POST",route="/payments"} 5829.0
http_request_duration_seconds_bucket{le="0.1",method="POST",route="/payments"} 6064.0
http_request_duration_seconds_bucket{le="0.25",method="POST",route="/payments"} 6071.0
http_request_duration_seconds_bucket{le="0.5",method="POST",route="/payments"} 6071.0
http_request_duration_seconds_bucket{le="1.0",method="POST",route="/payments"} 6071.0
http_request_duration_seconds_bucket{le="2.5",method="POST",route="/payments"} 6071.0
http_request_duration_seconds_bucket{le="5.0",method="POST",route="/payments"} 6071.0
http_request_duration_seconds_bucket{le="+Inf",method="POST",route="/payments"} 6071.0
http_request_duration_seconds_count{method="POST",route="/payments"} 6071.0
http_request_duration_seconds_sum{method="POST",route="/payments"} 154.9122502140117
# HELP http_requests_in_flight HTTP requests being handled now.
# TYPE http_requests_in_flight gauge
http_requests_in_flight 0.0
# HELP bank_call_duration_seconds Duration of the call to the bank.
# TYPE bank_call_duration_seconds summary
bank_call_duration_seconds_count{outcome="ok"} 6071.0
bank_call_duration_seconds_sum{outcome="ok"} 148.99650014499912
--- up
{__name__="up", instance="payments:8000", job="payments"} 1
```

Блок отфильтрован: оставлены имена на `http_` и `bank_`, без маршрута `GET` и без рядов `_created` (клиент Python отдаёт их отдельным gauge с временем создания счётчика; в `/metrics` они есть). Что видно в формате:

- `# HELP` — описание, `# TYPE` — тип метрики (`counter`, `histogram`, `gauge`, `summary`). Тип нужен серверу и клиентам, но в самих рядах он не хранится: Prometheus хранит только имя, метки и значение.
- Счётчик называется с суффиксом `_total`: `http_requests_total`. Метки (`method`, `route`, `status`) задают отдельные ряды, у одной метрики их может быть много.
- Гистограмма — это не один ряд, а семейство: `_bucket{le="..."}` (накопительные счётчики «значений не больше `le`»), `_sum` (сумма наблюдений) и `_count` (число наблюдений, равно `le="+Inf"`).
- Summary тут отдаёт только `_count` и `_sum`, без рядов с `quantile` (подробнее ниже).
- `up{job="payments"} = 1` — Prometheus успешно скрейпит цель.

Дальше: `/metrics` отдаёт значения на момент запроса, а не историю. Историю и вычисления (`rate`, квантили) делает сервер; об этом — [[PromQL на практике]].

## Counter, gauge, histogram, summary

| Тип | Что хранится | Когда брать | Агрегируется ли между репликами |
| --- | --- | --- | --- |
| Counter | одно число, которое только растёт (и обнуляется при рестарте процесса) | события: запросы, ошибки, байты, платежи | да: суммируй `rate` по репликам |
| Gauge | текущее значение, растёт и падает | состояние: запросы в обработке, размер очереди, память | да, смысл зависит от величины: сумма для «в обработке», максимум для «уровень» |
| Histogram | накопительные счётчики по бакетам (`_bucket{le}`), `_sum`, `_count` | распределение величины: длительность, размер; нужен квантиль по многим репликам | да: бакеты суммируются, квантиль считается после суммы (`histogram_quantile` — в [[PromQL на практике]]) |
| Summary | `_count`, `_sum` и (если клиент умеет) готовые квантили, посчитанные в самом процессе | среднее (`_sum / _count`), когда квантили не нужны | `_count` и `_sum` — да; готовые квантили — нет: квантиль квантилей не есть квантиль |

Что подтвердил стенд: `http_requests_total` — counter, `http_requests_in_flight` — gauge (в блоке выше `0.0`, значение на момент запроса), `http_request_duration_seconds` — histogram с рядами `_bucket`, `_sum`, `_count`, а `bank_call_duration_seconds` — summary, у которого в выводе нет ни одной строки с `quantile`. Это особенность Python-клиента: `Summary` в `prometheus_client` считает только `_count` и `_sum`, поэтому по нему доступна лишь средняя длительность (`rate(_sum) / rate(_count)`). Нужны квантили — берут histogram.

Правило выбора: если по метрике считают `rate` — это счётчик; если нужен квантиль по нескольким репликам — гистограмма, а не summary; если значение «сейчас» — gauge. Счётчик, который иногда уменьшают, ломает `rate`: уменьшение будет принято за рестарт.

## Бакеты

Бакеты гистограммы задаются в коде при объявлении метрики. В сервисе на стенде заданы границы 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0 секунды (видны в выводе выше). Что из этого следует:

- Квантиль считается по бакетам линейной интерполяцией внутри бакета, поэтому его точность не лучше ширины бакета, в который он попал. Подробный разбор с числами — в [[PromQL на практике]].
- Если у SLO есть порог (например, «99% платежей быстрее 300 мс»), этот порог должен быть границей бакета: тогда доля запросов быстрее порога берётся прямо из ряда `_bucket{le="0.3"}`, без интерполяции. В наших бакетах границ 0.25 и 0.5, а 0.3 нет: порог 300 мс пришлось бы оценивать интерполяцией между ними. Бакет добавляется в `buckets=(...)` при объявлении метрики.
- Каждый бакет — отдельный ряд на каждую комбинацию меток: в выводе выше у `POST /payments` одиннадцать рядов `_bucket` (десять границ и `+Inf`) плюс `_sum` и `_count`. Лишние бакеты умножают число рядов, поэтому «добавим ещё на всякий случай» стоит памяти Prometheus.

Native histograms (экспоненциальные бакеты, которые Prometheus подбирает сам по параметру `schema`, один ряд вместо десятка `_bucket`) на стенде не показаны, потому что `prometheus_client` 0.26 не умеет их создавать, а его экспериментальный вывод OpenMetrics 2.0 не разбирается Prometheus 3.16 (проверено в spike стенда: цель переходит в `down` с ошибкой разбора). Рабочий путь — клиент на Go или Java с `scrape_native_histograms: true` на стороне Prometheus; для Python-сервиса пока остаются классические бакеты.

## CPU и память

Процесс отдаёт про себя две метрики, которые есть почти у любого клиента. `process_cpu_seconds_total` — counter с накопленными секундами CPU процесса; `rate` по нему даёт число занятых ядер (1.0 — одно ядро целиком). `process_resident_memory_bytes` — gauge с резидентной памятью процесса.

```sh title="CPU процесса"
stand reset
trap 'stand reset' EXIT
stand load 50 payments
sleep 60
q 'rate(process_cpu_seconds_total{job="payments"}[30s])' --round 3
```

```text title="Вывод"
{instance="payments:8000", job="payments"} 0.042
```

При 50 запросах в секунду процесс занят около 0.04 ядра: запрос стоит меньше миллисекунды CPU (0.042 / 50), а основное время уходит на ожидание банка (задержка имитируется; в выводе «Выдача /metrics» `bank_call_duration_seconds_sum / _count` = 148.99 / 6071 ≈ 24.5 мс на вызов).

```sh title="Память процесса"
stand reset
trap 'stand reset' EXIT
stand load 50 payments
sleep 30
q 'process_resident_memory_bytes{job="payments"}'
```

```text title="Вывод"
{__name__="process_resident_memory_bytes", instance="payments:8000", job="payments"} 54763520
```

Резидентная память процесса (RSS) — около 55 МБ. Это память одного процесса по `/proc`, а не контейнера.

Про контейнер знает не процесс, а тот, кто смотрит в cgroup: на стенде это cAdvisor. Его метки имён сервиса приходят с префиксом `container_label_com_docker_compose_service`; значения по сервису `payments` суммируем, чтобы отбросить служебные метки.

```sh title="Working set и RSS"
stand reset
trap 'stand reset' EXIT
stand load 50 payments
sleep 40
S='container_label_com_docker_compose_service="payments"'
q "sum by (container_label_com_docker_compose_service) (container_memory_working_set_bytes{$S})"
q "sum by (container_label_com_docker_compose_service) (container_memory_rss{$S})"
q "sum by (container_label_com_docker_compose_service) (container_memory_usage_bytes{$S})"
q "sum by (container_label_com_docker_compose_service) (container_memory_total_inactive_file_bytes{$S})"
q "sum by (container_label_com_docker_compose_service) (container_spec_memory_limit_bytes{$S})"
```

```text title="Вывод"
{container_label_com_docker_compose_service="payments"} 42504192
{container_label_com_docker_compose_service="payments"} 41558016
{container_label_com_docker_compose_service="payments"} 42504192
{container_label_com_docker_compose_service="payments"} 0
{container_label_com_docker_compose_service="payments"} 268435456
```

Строки по порядку: `container_memory_working_set_bytes`, `container_memory_rss`, `container_memory_usage_bytes`, `container_memory_total_inactive_file_bytes`, `container_spec_memory_limit_bytes` (лимит `mem_limit: 256m` = 268435456 байт). Что видно:

- Working set контейнера (~42 МБ) и RSS по cgroup (~41,5 МБ) близки, но не равны RSS процесса из предыдущего блока (~55 МБ): это разные измерения. Не складывай и не сравнивай их без оговорок.
- По документации cAdvisor working set — это `usage` минус неактивный файловый кэш (`inactive_file`), и именно working set kubelet сравнивает с лимитом при решениях о вытеснении (а OOM-killer ядра смотрит на cgroup целиком). Расхождение такой формулы с выводом на стенде не проверить: `inactive_file` здесь равен 0, поэтому `usage` и working set совпали. Разница заметна у сервисов, которые много читают файлы (кэш страниц), у `payments` её нет.
- Лимит памяти виден как `container_spec_memory_limit_bytes`; у контейнеров без лимита значение 0. Алерт «память близко к лимиту» строится как отношение working set к этому лимиту. Как лимит превращается в OOM и вытеснение — в [[Ресурсы и остановка в Kubernetes]].

Троттлинг CPU — отдельная история. Лимит `cpus` ядро применяет через квоту на период (CFS): за каждый период, на стенде 100 мс, контейнер получает не больше `cpus × период` процессорного времени, и если исчерпал, ждёт следующего периода. Это не видно ни в средней загрузке, ни в `process_cpu_seconds_total`.

```sh title="Троттлинг CPU"
stand reset
trap 'stand reset' EXIT
stand load 50 payments
sleep 60
S='container_label_com_docker_compose_service="payments"'
q "sum(rate(container_cpu_cfs_throttled_periods_total{$S}[30s])) / sum(rate(container_cpu_cfs_periods_total{$S}[30s]))" --round 3
q "sum(container_spec_cpu_quota{$S}) / sum(container_spec_cpu_period{$S})"
```

```text title="Вывод"
{} 0.167
{} 0.25
```

Первая строка — доля периодов, в которых контейнер упирался в квоту: `rate(throttled_periods) / rate(periods)` (суммы по контейнеру, чтобы метки не мешали). Вторая — лимит из `container_spec_cpu_quota / container_spec_cpu_period`: 0.25 ядра. Средняя загрузка процесса — около 0.04 ядра, то есть 16% лимита, а в 17% периодов контейнер при этом упирается в квоту. Средняя загрузка в долях ядра этот упор не показывает, поэтому для алерта на лимит CPU смотрят на долю троттлинга, а не на `rate(process_cpu_seconds_total)`. Ряды `container_cpu_cfs_*` cAdvisor отдаёт только для контейнеров с лимитом CPU (так и было в spike: у контейнера без `cpus` их нет).

## Несколько воркеров: multiprocess

Клиент хранит метрики в памяти процесса. Если сервис запущен в нескольких процессах (`uvicorn --workers 4`, gunicorn), у каждого воркера свой набор счётчиков, а `/metrics` отвечает случайный из них, куда попал запрос. Prometheus видит не сумму по сервису, а значение одного воркера на каждом скрейпе.

```sh title="Счётчик прыгает"
stand reset
trap 'stand reset' EXIT
stand load 60 payments-multi-broken
sleep 5
for i in $(seq 12); do
  v=$(curl -s payments-multi-broken:8000/metrics | grep '^http_requests_total{method="POST",route="/payments",status="201"}' | awk '{print $2}')
  echo "${v:-нет ряда}"
  sleep 0.5
done
```

```text title="Вывод"
515.0
534.0
554.0
572.0
593.0
608.0
340.0
191.0
667.0
191.0
706.0
725.0
```

Каждая строка — один запрос к `/metrics` сервиса `payments-multi-broken` (4 воркера, без multiprocess). Нагрузка — 60 запросов в секунду, счётчик должен только расти, а значение скачет: 608, 340, 191, 667, 191, 706. Это не рестарты: падает значение, потому что на этом скрейпе ответил другой воркер со своим счётчиком. `rate` трактует падение счётчика как сброс, поэтому по такому ряду скорость считать нельзя.

Исправление в `prometheus_client`: переменная `PROMETHEUS_MULTIPROC_DIR` с каталогом, куда все воркеры пишут значения в файлы, а при скрейпе `MultiProcessCollector` складывает их. На стенде так запущен `payments-multi`.

```sh title="Multiprocess исправлен"
stand reset
trap 'stand reset' EXIT
stand load 60 payments-multi
sleep 5
for i in $(seq 12); do
  v=$(curl -s payments-multi:8000/metrics | grep '^http_requests_total{method="POST",route="/payments",status="201"}' | awk '{print $2}')
  echo "${v:-нет ряда}"
  sleep 0.5
done
echo '--- process_* и gauge'
echo "payments:       $(curl -s payments:8000/metrics | grep -c '^process_')"
echo "payments-multi: $(curl -s payments-multi:8000/metrics | grep -c '^process_')"
curl -s payments-multi:8000/metrics | grep '^http_requests_in_flight'
```

```text title="Вывод"
361.0
390.0
418.0
447.0
475.0
504.0
532.0
561.0
589.0
618.0
646.0
675.0
--- process_* и gauge
payments:       6
payments-multi: 0
http_requests_in_flight 0.0
```

Счётчик растёт монотонно, примерно на 28-29 за полсекунды, то есть около 60 запросов в секунду: сумма по четырём воркерам. Ограничения, которые видны или следуют из кода:

- Метрики `process_*` (CPU и память процесса) пропадают: в выводе для `payments-multi` их 0 рядов против 6 у одиночного `payments`. Они берутся из реестра процесса, а в multiprocess-режиме реестр только описывает метрики, значения идут из файлов. CPU и память таких сервисов смотрят через cAdvisor (см. выше).
- Gauge нужен режим агрегации по воркерам. В сервисе `http_requests_in_flight` объявлен с `multiprocess_mode="livesum"`: сумма по живым воркерам, и это единственный режим, который показан на стенде. Другие режимы (`all`, `liveall`, `min`, `livemin`, `max`, `livemax`, `sum`) перечислены в документации клиента и на стенде не проверялись.
- Каталог надо чистить при старте: иначе файлы прошлого запуска «воскресят» старые значения. В образе стенда это делает `entrypoint.sh`.

```sh title="Рестарт чистит каталог"
stand reset
trap 'stand reset' EXIT
stand restart payments-multi
stand load 20 payments-multi
sleep 5
echo "до рестарта:    $(curl -s payments-multi:8000/metrics | grep '^http_requests_total{method="POST",route="/payments",status="201"}' | awk '{print $2}')"
stand restart payments-multi
sleep 5
echo "после рестарта: $(curl -s payments-multi:8000/metrics | grep '^http_requests_total{method="POST",route="/payments",status="201"}' | awk '{print $2}')"
```

```text title="Вывод"
до рестарта:    86.0
после рестарта: 81.0
```

В начале блока, после `stand reset`, сервис перезапускается командой `stand restart payments-multi`, поэтому отсчёт известен: после этого нагрузка 20 запросов в секунду шла около 5 секунд и счётчик показал 86. Нагрузка не прекращалась, и за следующие 5 секунд (с учётом времени самого рестарта) без очистки каталога он продолжил бы с 86 и дошёл бы примерно до 186 (оценка: 86 + 20 запросов в секунду × около 5 секунд); после рестарта он показал 81, то есть отсчёт пошёл заново с нуля, как у обычного процесса. Каталог очищен, и `rate` воспринимает это как сброс счётчика. Побочный эффект очистки: на каждом выкате счётчики обнуляются, поэтому серверу нужен `rate`, а не сырое значение.

## Бизнес-кейс

Платёжный сервис отдаёт `http_requests_total{status}`, `http_request_duration_seconds` и `bank_call_duration_seconds{outcome}` (задержка и исход вызова банка). Типы выбраны по вопросам: «сколько платежей в секунду и какая доля 5xx» — counter, «сколько запросов в обработке» — gauge, «p99 создания платежа у всех подов вместе» — histogram (summary для этого непригоден: его квантили нельзя сложить по подам). Длительность вызова банка как summary на стенде даёт только среднее. Если банк отвечает в среднем быстро, но у 1% платежей по 3 секунды, среднее этого не покажет; для платёжного SLO нужна гистограмма с бакетом на пороге. Запуск с `--workers N` без `PROMETHEUS_MULTIPROC_DIR` даёт те самые прыгающие счётчики: ложные срабатывания алертов на «падение трафика» и неверные доли ошибок.

## Что спросят дальше

- Чем `rate` отличается от `irate` и `increase`, и как `rate` переживает рестарт процесса? Ответ — [[PromQL на практике]].
- Как посчитать p99 по десяти репликам? Суммировать бакеты по репликам и потом квантиль, а не усреднять p99 подов.
- Почему summary с квантилями нельзя агрегировать и когда он всё же уместен?
- Что будет с метрикой, если добавить метку `payment_id`? Рост числа рядов и памяти Prometheus; об этом [[Кардинальность метрик]].
- Чем working set отличается от RSS и что из них смотрит kubelet при вытеснении? См. [[Ресурсы и остановка в Kubernetes]].
- Как собирать метрики у короткоживущих задач (batch), которые успевают умереть между скрейпами? Pushgateway для заданий, не для долгоживущих сервисов.
