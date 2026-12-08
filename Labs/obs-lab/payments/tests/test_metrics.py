import pytest
from fastapi.testclient import TestClient
from prometheus_client import CollectorRegistry

from app.config import ConfigStore
from app.main import create_app
from app.metrics import build_metrics


@pytest.fixture
def registry() -> CollectorRegistry:
    return CollectorRegistry()


@pytest.fixture
def store() -> ConfigStore:
    return ConfigStore()


@pytest.fixture
def client(registry: CollectorRegistry, store: ConfigStore) -> TestClient:
    store.update(bank_delay_ms=0)
    return TestClient(create_app(store, build_metrics(registry)), raise_server_exceptions=False)


def test_route_label_uses_template(client: TestClient, registry: CollectorRegistry) -> None:
    client.get("/payments/abc")

    labels = {"method": "GET", "route": "/payments/{payment_id}", "status": "404"}
    assert registry.get_sample_value("http_requests_total", labels) == 1


def test_raw_label_mode_uses_path(client: TestClient, registry: CollectorRegistry) -> None:
    client.put("/admin/config", json={"label_mode": "raw"})
    client.get("/payments/a1")
    client.get("/payments/b2")

    for path in ("/payments/a1", "/payments/b2"):
        labels = {"method": "GET", "route": path, "status": "404"}
        assert registry.get_sample_value("http_requests_total", labels) == 1


def test_unmatched_path_single_series(client: TestClient, registry: CollectorRegistry) -> None:
    client.get("/nope/1")
    client.get("/nope/2")

    labels = {"method": "GET", "route": "<unmatched>", "status": "404"}
    assert registry.get_sample_value("http_requests_total", labels) == 2


def test_exception_counted_as_500_and_in_flight_restored(
    registry: CollectorRegistry, store: ConfigStore
) -> None:
    app = create_app(store, build_metrics(registry))

    async def boom() -> None:
        msg = "boom"
        raise RuntimeError(msg)

    app.add_api_route("/boom", boom)
    client = TestClient(app, raise_server_exceptions=False)

    response = client.get("/boom")

    assert response.status_code == 500
    labels = {"method": "GET", "route": "/boom", "status": "500"}
    assert registry.get_sample_value("http_requests_total", labels) == 1
    assert registry.get_sample_value("http_requests_in_flight") == 0


def test_histogram_observes_duration(client: TestClient, registry: CollectorRegistry) -> None:
    client.post("/payments", json={"amount": 100, "currency": "USD"})

    labels = {"method": "POST", "route": "/payments"}
    assert registry.get_sample_value("http_request_duration_seconds_count", labels) == 1


def test_bank_error_rate_one_gives_502(
    client: TestClient, registry: CollectorRegistry, store: ConfigStore
) -> None:
    store.update(bank_error_rate=1.0)

    response = client.post("/payments", json={"amount": 100, "currency": "USD"})

    assert response.status_code == 502
    assert response.json() == {"status": "bank_error"}
    assert registry.get_sample_value("bank_call_duration_seconds_count", {"outcome": "error"}) == 1


def test_admin_and_metrics_not_counted(client: TestClient, registry: CollectorRegistry) -> None:
    client.get("/metrics")
    client.get("/admin/config")

    routes = {
        sample.labels["route"]
        for metric in registry.collect()
        for sample in metric.samples
        if "route" in sample.labels
    }
    assert routes == set()


def test_create_payment_then_get(client: TestClient) -> None:
    created = client.post("/payments", json={"amount": 5, "currency": "EUR"})
    assert created.status_code == 201
    assert created.json()["status"] == "paid"

    assert client.get(f"/payments/{created.json()['id']}").status_code == 200


@pytest.mark.parametrize("path", ["/administrators", "/metrics-v2"])
def test_paths_sharing_ignored_prefix_text_are_still_counted(
    client: TestClient, registry: CollectorRegistry, path: str
) -> None:
    client.get(path)

    labels = {"method": "GET", "route": "<unmatched>", "status": "404"}
    assert registry.get_sample_value("http_requests_total", labels) == 1


def test_admin_and_metrics_paths_are_not_counted(
    client: TestClient, registry: CollectorRegistry
) -> None:
    client.get("/admin/config")
    client.get("/metrics")

    for route in ("/admin/config", "/metrics"):
        labels = {"method": "GET", "route": route, "status": "200"}
        assert registry.get_sample_value("http_requests_total", labels) is None
