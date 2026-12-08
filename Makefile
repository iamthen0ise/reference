.PHONY: init run build check test pglab-up pglab-down kafkalab-up kafkalab-down kafkalab-test kafkalab-run obslab-up obslab-down obslab-block obslab-shell obslab-verify obslab-test check-vault check-dist check-browser init-browser sql-up sql-run sql-block sql-bg sql-psql sql-down sql-test linux-up linux-block linux-shell linux-down linux-test k8s-up k8s-block k8s-down k8s-test

PREVIEW_PORT ?= 4329
PLAYWRIGHT_INSTALL_FLAGS ?=

init:
	cd .site && npm ci
	$(MAKE) init-browser

init-browser:
	cd .site && npx playwright install $(PLAYWRIGHT_INSTALL_FLAGS) chromium

run:
	cd .site && npm run dev

build:
	cd .site && npm run build

check: check-vault build check-dist

test:
	node --test '.site/scripts/*.test.mjs' '.site/src/plugins/*.test.mjs'

check-vault:
	node .site/scripts/check-vault.mjs .

check-dist:
	node .site/scripts/check-dist.mjs .site/dist --base /reference --vault .

# Нужна готовая сборка (make build). Превью поднимается и гасится скриптом.
check-browser:
	cd .site && sh scripts/check-browser.sh $(PREVIEW_PORT)

# Прогон SQL на PostgreSQL 17 в Docker (схема и данные — со страницы «Схема библиотеки»).
SEED ?= small

sql-up:
	bash .site/scripts/sql-pg.sh up $(SEED)

sql-run:
	bash .site/scripts/sql-pg.sh run "$(FILE)"

sql-block:
	bash .site/scripts/sql-pg.sh block "$(PAGE)" "$(TITLE)"

sql-bg:
	bash .site/scripts/sql-pg.sh bg "$(PAGE)" "$(TITLE)"

sql-psql:
	docker exec -it $${SQL_PG_CONTAINER:-reference-pg} psql -U postgres -d library

sql-down:
	bash .site/scripts/sql-pg.sh down

sql-test:
	bash .site/scripts/sql-pg.test.sh

# Стенд репликации PostgreSQL (страница «Стенд репликации PostgreSQL» в Labs): primary, три реплики, нагрузка, дашборд на :8088.
pglab-up:
	cd Labs/pg-replication-lab && docker compose up -d --build

pglab-down:
	cd Labs/pg-replication-lab && docker compose down -v

# Стенд репликации Kafka: контроллер KRaft, три брокера, kafka-ui на :8089.
kafkalab-up:
	cd Labs/kafka-lab && docker compose up -d --build --wait

kafkalab-down:
	cd Labs/kafka-lab && docker compose down -v

# Тесты стенда Kafka: агент обрывов (stdlib, на хосте) и раннер (pytest в образе).
kafkalab-test:
	cd Labs/kafka-lab/netem && python3 -m unittest -q
	cd Labs/kafka-lab && docker compose build runner && docker compose run --rm --no-deps runner python -m pytest -q

# Прогон сценария стенда Kafka: make kafkalab-run S=smoke ARGS="--set producer.acks=1".
kafkalab-run:
	@test -n "$(S)" || { echo "usage: make kafkalab-run S=<сценарий> [ARGS=\"--set k=v\"]" >&2; exit 2; }
	cd Labs/kafka-lab && docker compose up -d --build --no-deps --wait runner >/dev/null
	Labs/kafka-lab/lab run $(S) $(ARGS)

# Стенд наблюдаемости: payments, loadgen, Prometheus :19090, cAdvisor, Grafana :13000.
obslab-up:
	docker compose -p obs-lab -f Labs/obs-lab/compose.yaml up -d --build --wait

obslab-down:
	docker compose -p obs-lab -f Labs/obs-lab/compose.yaml down -v

# Блок страницы — в боксе стенда; verify сверяет синтетические `PromQL: *` с блоками «Вывод».
obslab-block:
	@test -n "$(PAGE)" -a -n "$(TITLE)" || { echo "usage: make obslab-block PAGE=\"Бэкенд/Observability/<page>.md\" TITLE=\"<name>\"" >&2; exit 2; }
	bash .site/scripts/obs-box.sh block "$(PAGE)" "$(TITLE)"

obslab-shell:
	bash .site/scripts/obs-box.sh shell

obslab-verify:
	@test -n "$(PAGE)" || { echo "usage: make obslab-verify PAGE=\"Бэкенд/Observability/<page>.md\"" >&2; exit 2; }
	bash .site/scripts/obs-box.sh verify "$(PAGE)"

# Тесты payments и бокса в их образах, затем obs-box.test.sh (сам поднимает и гасит стенд).
obslab-test:
	docker compose -p obs-lab -f Labs/obs-lab/compose.yaml run --rm --build --no-deps payments python -m pytest -q
	docker compose -p obs-lab -f Labs/obs-lab/compose.yaml run --rm --build --no-deps box python -m pytest -q
	bash .site/scripts/obs-box.test.sh

# Прогон демонстраций страниц «Linux» в контейнере с Debian (образ из .site/linux-box).
linux-up:
	bash .site/scripts/linux-box.sh up

linux-block:
	@test -n "$(PAGE)" -a -n "$(TITLE)" || { echo "usage: make linux-block PAGE=\"Linux/<page>.md\" TITLE=\"<name>\"" >&2; exit 2; }
	bash .site/scripts/linux-box.sh block "$(PAGE)" "$(TITLE)"

linux-shell:
	bash .site/scripts/linux-box.sh shell

linux-down:
	bash .site/scripts/linux-box.sh down

linux-test:
	bash .site/scripts/linux-box.test.sh

# Прогон демонстраций страниц «Docker и Kubernetes» в кластере kind (docker + kubectl, kubeconfig — .site/k8s-box/kubeconfig).
k8s-up:
	bash .site/scripts/k8s-box.sh up

k8s-block:
	@test -n "$(PAGE)" -a -n "$(TITLE)" || { echo "usage: make k8s-block PAGE=\"Kubernetes/<page>.md\" TITLE=\"<name>\"" >&2; exit 2; }
	bash .site/scripts/k8s-box.sh block "$(PAGE)" "$(TITLE)"

k8s-down:
	bash .site/scripts/k8s-box.sh down

k8s-test:
	bash .site/scripts/k8s-box.test.sh
