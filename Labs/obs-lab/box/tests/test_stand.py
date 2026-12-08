import json

import httpx
import pytest

from obsbox import stand

PROJECT = "obs-lab"
ID_A = "a" * 64
ID_B = "b" * 64


def _c(cid: str, service: str, project: str = PROJECT, state: str = "running") -> dict:
    return {
        "Id": cid,
        "State": state,
        "Status": "Up 3 seconds (healthy)" if state == "running" else "Exited (0)",
        "Labels": {
            "com.docker.compose.project": project,
            "com.docker.compose.service": service,
        },
    }


def test_select_container_finds_service() -> None:
    containers = [_c(ID_A, "payments"), _c(ID_B, "loadgen")]
    assert stand.select_container(containers, PROJECT, "loadgen") == ID_B


def test_select_container_rejects_foreign_project() -> None:
    containers = [_c(ID_A, "payments", project="other-lab")]
    with pytest.raises(LookupError):
        stand.select_container(containers, PROJECT, "payments")


@pytest.mark.parametrize("service", ["prometheus", "docker-proxy", "box", "../x", ""])
def test_select_container_rejects_not_allowlisted(service: str) -> None:
    containers = [_c(ID_A, service or "x")]
    with pytest.raises(LookupError):
        stand.select_container(containers, PROJECT, service)


def test_select_container_rejects_bad_id() -> None:
    with pytest.raises(LookupError):
        stand.select_container([_c("../../x", "payments")], PROJECT, "payments")


class FakeDocker:
    def __init__(self, containers: list[dict]) -> None:
        self.requests: list[tuple[str, str]] = []
        self.containers = containers
        self.client = httpx.Client(
            transport=httpx.MockTransport(self._handle), base_url="http://docker"
        )

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append((request.method, request.url.path))
        if request.method == "GET":
            return httpx.Response(200, json=self.containers)
        return httpx.Response(204)

    def posts(self) -> list[tuple[str, str]]:
        return [r for r in self.requests if r[0] == "POST"]


def test_stop_foreign_name_refused_without_any_request() -> None:
    fake = FakeDocker([_c(ID_A, "prometheus")])
    with pytest.raises(stand.StandError):
        stand.container_action(fake.client, PROJECT, "stop", "prometheus")
    assert fake.requests == []


def test_stop_other_project_container_refused_no_post() -> None:
    fake = FakeDocker([_c(ID_A, "payments", project="other-lab")])
    with pytest.raises(stand.StandError):
        stand.container_action(fake.client, PROJECT, "stop", "payments")
    assert fake.posts() == []


def test_stop_posts_to_id_from_listing() -> None:
    fake = FakeDocker([_c(ID_A, "payments")])
    stand.container_action(fake.client, PROJECT, "stop", "payments")
    assert fake.posts() == [("POST", f"/containers/{ID_A}/stop")]


def test_reset_starts_stopped_and_resets_admin() -> None:
    fake = FakeDocker(
        [
            _c(ID_A, "payments", state="exited"),
            _c(ID_B, "loadgen"),
            _c("c" * 64, "payments-multi"),
            _c("d" * 64, "payments-multi-broken"),
        ]
    )
    admin: list[str] = []

    def admin_handler(request: httpx.Request) -> httpx.Response:
        admin.append(f"{request.method} {request.url}")
        return httpx.Response(200, json={})

    http = httpx.Client(transport=httpx.MockTransport(admin_handler))

    def flip_running(*_: object) -> None:
        for c in fake.containers:
            c["State"], c["Status"] = "running", "Up 1 second (healthy)"

    # Старт остановленного контейнера «оживляет» его в списке.
    orig = fake._handle

    def handle(request: httpx.Request) -> httpx.Response:
        resp = orig(request)
        if request.method == "POST":
            flip_running()
        return resp

    fake.client = httpx.Client(transport=httpx.MockTransport(handle), base_url="http://docker")
    stand.reset(fake.client, http, PROJECT, sleep=lambda _: None, timeout_s=5)
    assert fake.posts() == [("POST", f"/containers/{ID_A}/start")]
    assert admin == [
        "POST http://payments:8000/admin/reset",
        "POST http://loadgen:8000/admin/reset",
    ]


def test_reset_fails_when_container_missing() -> None:
    fake = FakeDocker([_c(ID_A, "payments")])
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})))
    with pytest.raises(stand.StandError):
        stand.reset(fake.client, http, PROJECT, sleep=lambda _: None, timeout_s=1)


def test_reset_fails_when_never_healthy() -> None:
    containers = [_c(ID_A, s, state="running") for s in stand.ALLOWLIST]
    containers = [dict(c, Id=f"{i:012x}") for i, c in enumerate(containers, start=1)]
    containers[0]["Status"] = "Up 1 second (health: starting)"
    fake = FakeDocker(containers)
    http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={})))
    ticks = iter(range(1000))
    with pytest.raises(stand.StandError):
        stand.reset(
            fake.client, http, PROJECT, sleep=lambda _: None, timeout_s=3,
            clock=lambda: float(next(ticks)),
        )


def test_load_body_and_config_parse() -> None:
    assert stand.load_body(20, ["payments"]) == {"rps": 20, "targets": ["http://payments:8000"]}
    assert stand.parse_config(["bank_delay_ms=200", "bank_error_rate=0.5", "label_mode=raw"]) == {
        "bank_delay_ms": 200, "bank_error_rate": 0.5, "label_mode": "raw",
    }
    with pytest.raises(ValueError):
        stand.parse_config(["evil=1"])
    json.dumps(stand.load_body(0, ["payments"]))


def test_select_container_ignores_oneoff_containers() -> None:
    oneoff = _c("c" * 64, "payments")
    oneoff["Labels"]["com.docker.compose.oneoff"] = "True"
    regular = _c("a" * 64, "payments")
    regular["Labels"]["com.docker.compose.oneoff"] = "False"

    assert stand.select_container([oneoff, regular], PROJECT, "payments") == "a" * 64
