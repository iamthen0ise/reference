import pytest
from fastapi.testclient import TestClient
from prometheus_client import CollectorRegistry

from app.config import ConfigStore
from app.main import create_app
from app.metrics import build_metrics


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(ConfigStore(), build_metrics(CollectorRegistry())))


def test_defaults(client: TestClient) -> None:
    assert client.get("/admin/config").json() == {
        "bank_delay_ms": 20,
        "bank_error_rate": 0.0,
        "label_mode": "route",
    }


def test_partial_put_changes_only_given(client: TestClient) -> None:
    response = client.put("/admin/config", json={"bank_delay_ms": 300})

    assert response.json() == {"bank_delay_ms": 300, "bank_error_rate": 0.0, "label_mode": "route"}


@pytest.mark.parametrize(
    "body",
    [{"bank_error_rate": 1.5}, {"bank_delay_ms": -1}, {"bank_delay_ms": 5001}, {"label_mode": "x"}],
)
def test_invalid_values_give_422(client: TestClient, body: dict) -> None:
    assert client.put("/admin/config", json=body).status_code == 422


def test_reset_restores_defaults(client: TestClient) -> None:
    client.put("/admin/config", json={"bank_delay_ms": 300, "label_mode": "raw"})

    response = client.post("/admin/reset")

    assert response.json() == {"bank_delay_ms": 20, "bank_error_rate": 0.0, "label_mode": "route"}


def test_reset_clears_stored_payments(client: TestClient) -> None:
    payment_id = client.post("/payments", json={"amount": 100, "currency": "USD"}).json()["id"]
    assert client.get(f"/payments/{payment_id}").status_code == 200

    client.post("/admin/reset")

    assert client.get(f"/payments/{payment_id}").status_code == 404
