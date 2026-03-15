import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.main import app
from app.core.database import Base, get_db
from unittest.mock import patch

# Use in-memory SQLite for tests — no files left behind after the suite runs
TEST_DATABASE_URL = "sqlite:///:memory:"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def override_get_db():
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()


app.dependency_overrides[get_db] = override_get_db


@pytest.fixture(autouse=True)
def setup_db():
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


client = TestClient(app)


@patch("app.api.routes.process_payment")
def test_create_payment(mock_task):
    mock_task.delay.return_value = None
    response = client.post("/api/v1/payments", json={
        "idempotency_key": "key-001",
        "amount": 1000,
        "currency": "EUR",
        "recipient": "alice@example.com"
    })
    assert response.status_code == 201
    data = response.json()
    assert data["idempotency_key"] == "key-001"
    assert data["status"] == "pending"
    assert data["amount"] == 1000


@patch("app.api.routes.process_payment")
def test_idempotency(mock_task):
    """Submitting the same idempotency key twice returns the original record."""
    mock_task.delay.return_value = None
    payload = {
        "idempotency_key": "key-002",
        "amount": 500,
        "currency": "EUR",
        "recipient": "bob@example.com"
    }
    r1 = client.post("/api/v1/payments", json=payload)
    r2 = client.post("/api/v1/payments", json=payload)

    assert r1.status_code == 201
    assert r2.status_code == 201
    assert r1.json()["id"] == r2.json()["id"]


@patch("app.api.routes.process_payment")
def test_get_payment(mock_task):
    mock_task.delay.return_value = None
    create = client.post("/api/v1/payments", json={
        "idempotency_key": "key-003",
        "amount": 200,
        "currency": "EUR",
        "recipient": "carol@example.com"
    })
    payment_id = create.json()["id"]
    response = client.get(f"/api/v1/payments/{payment_id}")
    assert response.status_code == 200
    assert response.json()["id"] == payment_id


def test_get_nonexistent_payment():
    response = client.get("/api/v1/payments/does-not-exist")
    assert response.status_code == 404


@patch("app.api.routes.process_payment")
def test_list_payments(mock_task):
    mock_task.delay.return_value = None
    for i in range(3):
        client.post("/api/v1/payments", json={
            "idempotency_key": f"key-list-{i}",
            "amount": 100 * (i + 1),
            "currency": "EUR",
            "recipient": f"user{i}@example.com"
        })
    response = client.get("/api/v1/payments")
    assert response.status_code == 200
    assert len(response.json()) == 3


@patch("app.api.routes.process_payment")
def test_list_payments_filter_by_status(mock_task):
    mock_task.delay.return_value = None
    client.post("/api/v1/payments", json={
        "idempotency_key": "key-filter-1",
        "amount": 300,
        "currency": "EUR",
        "recipient": "dave@example.com"
    })
    response = client.get("/api/v1/payments?status=pending")
    assert response.status_code == 200
    for p in response.json():
        assert p["status"] == "pending"
