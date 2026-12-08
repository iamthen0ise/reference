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
