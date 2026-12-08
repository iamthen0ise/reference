import pytest
from fastapi.testclient import TestClient

from app.loadgen import create_app, plan_requests


def test_rps_above_limit_gives_422() -> None:
    client = TestClient(create_app())

    assert client.put("/admin/load", json={"rps": 600, "targets": ["http://a"]}).status_code == 422


def test_reset_restores_defaults() -> None:
    client = TestClient(create_app())
    client.put("/admin/load", json={"rps": 50, "targets": ["http://a"]})

    response = client.post("/admin/reset")

    assert response.json() == {"rps": 0, "targets": ["http://payments:8000"]}
    assert client.get("/admin/load").json() == response.json()


def test_plan_splits_evenly_between_targets() -> None:
    requests = plan_requests(100, ["http://a", "http://b"], 1.0)

    assert len(requests) == 100
    per_target = {t: sum(r.url.startswith(t) for r in requests) for t in ("http://a", "http://b")}
    assert per_target == {"http://a": 50, "http://b": 50}


def test_plan_has_about_five_percent_missing_gets() -> None:
    requests = plan_requests(200, ["http://a"], 1.0)

    missing = [r for r in requests if r.method == "GET"]
    assert len(missing) == 10
    assert all(r.url.startswith("http://a/payments/") for r in missing)


def test_plan_zero_rps_is_empty() -> None:
    assert plan_requests(0, ["http://a"], 0.1) == []


def test_plan_over_many_low_rps_ticks_keeps_miss_rate_and_split() -> None:
    targets = ["http://a", "http://b"]
    planned = []
    seq = 0
    for _ in range(20):  # 2 секунды тиков по 0.1 с при 50 rps: по 5 запросов в тике
        tick = plan_requests(50, targets, 0.1, seq)
        seq += len(tick)
        planned += tick

    assert len(planned) == 100
    assert sum(r.method == "GET" for r in planned) == 5
    assert sum(r.url.startswith("http://a/") for r in planned) == 50


def test_non_url_target_gives_422() -> None:
    client = TestClient(create_app())

    assert client.put("/admin/load", json={"targets": ["not a url"]}).status_code == 422
    assert client.put("/admin/load", json={"targets": ["ftp://x"]}).status_code == 422


def test_target_trailing_slash_is_stripped() -> None:
    client = TestClient(create_app())

    response = client.put("/admin/load", json={"targets": ["http://a:8000/"]})

    assert response.json()["targets"] == ["http://a:8000"]


@pytest.mark.parametrize("target_count", [2, 4])
def test_plan_spreads_misses_across_targets(target_count: int) -> None:
    targets = [f"http://t{n}" for n in range(target_count)]

    planned = plan_requests(400, targets, 1.0)

    for target in targets:
        own = [r for r in planned if r.url.startswith(target + "/")]
        misses = [r for r in own if r.method == "GET"]
        assert len(own) == 400 // target_count
        assert len(misses) == 20 // target_count
