from unittest.mock import patch

import pytest
from sqlalchemy.orm import Query

from app.models.payment import Payment

PAYMENT = {"idempotency_key": "key-001", "amount": 1000, "currency": "EUR", "recipient": "alice@example.com"}


@pytest.fixture(autouse=True)
def queued():
    """The Celery task, so creating a payment does not need Redis."""
    with patch("app.api.routes.process_payment") as task:
        yield task


def test_create_payment(client, queued):
    response = client.post("/api/v1/payments", json=PAYMENT)
    assert response.status_code == 201
    data = response.json()
    assert data["idempotency_key"] == "key-001"
    assert data["status"] == "pending"
    assert data["amount"] == 1000
    assert data["retry_count"] == 0
    queued.delay.assert_called_once_with(data["id"])


def test_repeat_request_returns_original_and_queues_once(client, queued):
    r1 = client.post("/api/v1/payments", json=PAYMENT)
    r2 = client.post("/api/v1/payments", json=PAYMENT)
    assert (r1.status_code, r2.status_code) == (201, 200)
    assert r1.json()["id"] == r2.json()["id"]
    assert queued.delay.call_count == 1


@pytest.mark.parametrize("change", [{"amount": 2000}, {"currency": "GBP"}, {"recipient": "mallory@example.com"}])
def test_key_reused_for_a_different_payment_is_rejected(client, change):
    client.post("/api/v1/payments", json=PAYMENT)
    response = client.post("/api/v1/payments", json={**PAYMENT, **change})
    assert response.status_code == 409


def test_concurrent_duplicate_returns_the_winner(client, db, queued):
    """Two requests pass the duplicate check before either commits: the unique index decides, no 500."""
    with db() as session:
        session.add(Payment(**PAYMENT))
        session.commit()
        winner = session.query(Payment).one().id

    real_first = Query.first
    calls = []

    def first_misses_once(self):
        calls.append(1)
        return None if len(calls) == 1 else real_first(self)

    with patch.object(Query, "first", first_misses_once):
        response = client.post("/api/v1/payments", json=PAYMENT)
    assert response.status_code == 200
    assert response.json()["id"] == winner
    queued.delay.assert_not_called()


@pytest.mark.parametrize("bad", [
    {"amount": 0}, {"amount": -5}, {"currency": "eu"}, {"currency": "eur"}, {"currency": "EURO"},
    {"idempotency_key": ""}, {"recipient": ""},
])
def test_invalid_payment_is_rejected(client, bad):
    assert client.post("/api/v1/payments", json={**PAYMENT, **bad}).status_code == 422


def test_get_payment(client):
    payment_id = client.post("/api/v1/payments", json=PAYMENT).json()["id"]
    response = client.get(f"/api/v1/payments/{payment_id}")
    assert response.status_code == 200
    assert response.json()["id"] == payment_id


def test_get_nonexistent_payment(client):
    assert client.get("/api/v1/payments/does-not-exist").status_code == 404
    assert client.get("/api/v1/payments/does-not-exist/events").status_code == 404


def test_list_payments(client):
    for i in range(3):
        client.post("/api/v1/payments", json={**PAYMENT, "idempotency_key": f"key-list-{i}", "amount": 100 * (i + 1)})
    response = client.get("/api/v1/payments")
    assert response.status_code == 200
    assert len(response.json()) == 3


def test_list_payments_filter_by_status(client, db):
    client.post("/api/v1/payments", json=PAYMENT)
    with db() as session:
        session.add(Payment(idempotency_key="done", amount=1, recipient="r", status="success"))
        session.commit()
    assert [p["idempotency_key"] for p in client.get("/api/v1/payments?status=pending").json()] == ["key-001"]
    assert [p["idempotency_key"] for p in client.get("/api/v1/payments?status=success").json()] == ["done"]
    assert client.get("/api/v1/payments?status=nonsense").status_code == 400


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}
