"""stand: управление стендом из бокса — остановка контейнеров, сброс, нагрузка, настройки payments.

Docker API — только через docker-proxy. Имя сервиса проверяется по allowlist до любого запроса,
id контейнера берётся из /containers/json по меткам проекта и сервиса, а не из ввода пользователя.
"""

import argparse
import json
import os
import re
import sys
import time
from collections.abc import Callable
from http import HTTPStatus

import httpx

ALLOWLIST = ("payments", "payments-multi", "payments-multi-broken", "loadgen")
TARGETS = ("payments", "payments-multi", "payments-multi-broken")
ACTIONS = ("stop", "start", "restart")
ADMIN_RESET = ("payments", "loadgen")
PROJECT_LABEL = "com.docker.compose.project"
SERVICE_LABEL = "com.docker.compose.service"
ONEOFF_LABEL = "com.docker.compose.oneoff"
CONTAINER_ID = re.compile(r"[0-9a-f]{12,64}")
STOP_TIMEOUT_SEC = 10
HTTP_TIMEOUT_S = 30.0
HEALTHY_TIMEOUT_S = 90.0
SCRAPE_TIMEOUT_S = 60.0
CONFIG_KEYS: dict[str, Callable[[str], object]] = {
    "bank_delay_ms": int,
    "bank_error_rate": float,
    "label_mode": str,
}


class StandError(Exception):
    pass


def select_container(containers: list[dict], project: str, service: str) -> str:
    """Id контейнера сервиса из списка Docker; LookupError — не в allowlist, не найден или неоднозначен."""
    if service not in ALLOWLIST:
        raise LookupError(f"сервис {service!r} не в списке разрешённых: {', '.join(ALLOWLIST)}")
    matches = [
        c for c in containers
        if isinstance(c.get("Labels"), dict)
        and c["Labels"].get(PROJECT_LABEL) == project
        and c["Labels"].get(SERVICE_LABEL) == service
        and c["Labels"].get(ONEOFF_LABEL) != "True"  # забытый `compose run` не считается
    ]
    if len(matches) != 1:
        raise LookupError(f"контейнеров сервиса {service} в проекте {project}: {len(matches)}, нужен один")
    container_id = matches[0].get("Id")
    if not isinstance(container_id, str) or not CONTAINER_ID.fullmatch(container_id):
        raise LookupError(f"Docker вернул неожиданный id контейнера сервиса {service}")
    return container_id


def list_containers(docker: httpx.Client, project: str, service: str | None = None) -> list[dict]:
    labels = [f"{PROJECT_LABEL}={project}"]
    if service is not None:
        labels.append(f"{SERVICE_LABEL}={service}")
    try:
        response = docker.get(
            "/containers/json", params={"all": "1", "filters": json.dumps({"label": labels})}
        )
    except httpx.HTTPError as exc:
        raise StandError(f"Docker-прокси недоступен: {exc}") from exc
    data = response.json() if response.status_code == HTTPStatus.OK else None
    if not isinstance(data, list):
        raise StandError(f"список контейнеров: HTTP {response.status_code}")
    return data


def _post_action(docker: httpx.Client, container_id: str, action: str) -> None:
    query = {"t": STOP_TIMEOUT_SEC} if action in ("stop", "restart") else {}
    try:
        response = docker.post(f"/containers/{container_id}/{action}", params=query)
    except httpx.HTTPError as exc:
        raise StandError(f"Docker-прокси недоступен: {exc}") from exc
    ok = response.is_success or response.status_code == HTTPStatus.NOT_MODIFIED
    if not ok:
        raise StandError(f"{action}: HTTP {response.status_code}")


def container_action(docker: httpx.Client, project: str, action: str, service: str) -> None:
    if action not in ACTIONS:
        raise StandError(f"неизвестное действие: {action}")
    if service not in ALLOWLIST:
        raise StandError(f"сервис {service!r} не в списке разрешённых: {', '.join(ALLOWLIST)}")
    containers = list_containers(docker, project, service)
    try:
        container_id = select_container(containers, project, service)
    except LookupError as exc:
        raise StandError(str(exc)) from exc
    _post_action(docker, container_id, action)


def _is_healthy(container: dict) -> bool:
    return container.get("State") == "running" and "(healthy)" in str(container.get("Status", ""))


def reset(
    docker: httpx.Client,
    http: httpx.Client,
    project: str,
    sleep: Callable[[float], None] = time.sleep,
    timeout_s: float = HEALTHY_TIMEOUT_S,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Запускает остановленные allowlist-контейнеры, ждёт healthy, сбрасывает payments и loadgen."""
    containers = list_containers(docker, project)
    try:
        ids = {s: select_container(containers, project, s) for s in ALLOWLIST}
    except LookupError as exc:
        raise StandError(f"reset: {exc}") from exc
    for service in ALLOWLIST:
        current = next(c for c in containers if c["Id"] == ids[service])
        if current.get("State") != "running":
            _post_action(docker, ids[service], "start")
    deadline = clock() + timeout_s
    while True:
        by_service = {}
        for service in ALLOWLIST:
            found = [c for c in list_containers(docker, project, service)
                     if c.get("Id") == ids[service]]
            by_service[service] = found[0] if found else {}
        waiting = [s for s, c in by_service.items() if not _is_healthy(c)]
        if not waiting:
            break
        if clock() >= deadline:
            raise StandError(f"reset: не стали healthy за {timeout_s:.0f} с: {', '.join(waiting)}")
        sleep(1.0)
    for service in ADMIN_RESET:
        try:
            response = http.post(f"http://{service}:8000/admin/reset")
        except httpx.HTTPError as exc:
            raise StandError(f"reset: {service} недоступен: {exc}") from exc
        if not response.is_success:
            raise StandError(f"reset: {service} /admin/reset вернул HTTP {response.status_code}")


def load_body(rps: int, targets: list[str]) -> dict:
    return {"rps": rps, "targets": [f"http://{name}:8000" for name in targets]}


def parse_config(pairs: list[str]) -> dict:
    result: dict[str, object] = {}
    for pair in pairs:
        key, sep, value = pair.partition("=")
        if not sep or key not in CONFIG_KEYS:
            raise ValueError(f"ожидается key=value, key из: {', '.join(CONFIG_KEYS)} (получено {pair!r})")
        try:
            result[key] = CONFIG_KEYS[key](value)
        except ValueError as exc:
            raise ValueError(f"{key}: неверное значение {value!r}") from exc
    return result


def wait_scrape(
    prom: httpx.Client,
    started_at: float,
    sleep: Callable[[float], None] = time.sleep,
    timeout_s: float = SCRAPE_TIMEOUT_S,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Ждёт, пока timestamp(up) у всех рядов станет позже started_at (unix-время)."""
    deadline = clock() + timeout_s
    while True:
        try:
            response = prom.get("/api/v1/query", params={"query": "timestamp(up)"})
            result = response.json()["data"]["result"]
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            raise StandError(f"wait-scrape: Prometheus недоступен: {exc}") from exc
        if result and all(float(item["value"][1]) > started_at for item in result):
            return
        if clock() >= deadline:
            raise StandError(f"wait-scrape: скрейп не обновился за {timeout_s:.0f} с")
        sleep(1.0)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="stand")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("reset")
    sub.add_parser("wait-scrape")
    for action in ACTIONS:
        sub.add_parser(action).add_argument("service")
    load = sub.add_parser("load")
    load.add_argument("rps", type=int)
    load.add_argument("targets", nargs="*", choices=TARGETS)
    sub.add_parser("config").add_argument("pairs", nargs="+")
    return parser


def run(argv: list[str]) -> int:
    args = build_parser().parse_args(argv)
    project = os.environ.get("COMPOSE_PROJECT", "obs-lab")
    docker_url = os.environ.get("DOCKER_PROXY_URL", "http://docker-proxy:2375")
    prom_url = os.environ.get("PROM_URL", "http://prometheus:9090")
    started_at = time.time()
    try:
        with (
            httpx.Client(base_url=docker_url, timeout=HTTP_TIMEOUT_S) as docker,
            httpx.Client(timeout=HTTP_TIMEOUT_S) as http,
            httpx.Client(base_url=prom_url, timeout=HTTP_TIMEOUT_S) as prom,
        ):
            if args.command == "reset":
                reset(docker, http, project)
            elif args.command in ACTIONS:
                container_action(docker, project, args.command, args.service)
            elif args.command == "wait-scrape":
                wait_scrape(prom, started_at)
            elif args.command == "load":
                if not 0 <= args.rps <= 500:  # noqa: PLR2004
                    raise StandError("rps должен быть от 0 до 500")
                body = load_body(args.rps, args.targets or ["payments"])
                _put(http, "http://loadgen:8000/admin/load", body)
            elif args.command == "config":
                _put(http, "http://payments:8000/admin/config", parse_config(args.pairs))
    except (StandError, ValueError) as exc:
        print(f"stand: {exc}", file=sys.stderr)
        return 1
    return 0


def _put(http: httpx.Client, url: str, body: dict) -> None:
    try:
        response = http.put(url, json=body)
    except httpx.HTTPError as exc:
        raise StandError(f"{url}: {exc}") from exc
    if not response.is_success:
        raise StandError(f"{url}: HTTP {response.status_code} {response.text[:200]}")


def main() -> None:
    sys.exit(run(sys.argv[1:]))
