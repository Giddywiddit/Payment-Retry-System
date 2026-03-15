# Payment Retry System

A backend service that processes payment events and automatically retries failed transactions. When a payment fails, it is queued for retry using a stepped delay schedule. After all retries are exhausted, it is moved to a dead-letter state for manual review.

## Architecture

```
POST /payments
      │
      ▼
 FastAPI API  ──── idempotency check ────► return existing record
      │
      ▼
 PostgreSQL  (persist payment record)
      │
      ▼
 Celery Worker  (async job queue via Redis)
      │
      ├── Success ──────────────────────► status: success
      │
      └── Failure
            │
            ├── attempt 1 ──► retry in 10 min
            ├── attempt 2 ──► retry in 1 hour
            ├── attempt 3 ──► retry in 24 hours
            └── attempt 4 ──► status: dead_letter
```

## Tech Stack

| Layer | Technology |
|---|---|
| API | FastAPI |
| Database | PostgreSQL + SQLAlchemy |
| Job Queue | Celery + Redis |
| Containerisation | Docker + Docker Compose |
| Testing | Pytest |

## Key Concepts Implemented

- **Idempotency** — duplicate requests with the same `idempotency_key` return the original record, preventing double charges
- **Exponential backoff** — retries scheduled at 10 min → 1 hr → 24 hr intervals
- **Dead-letter queue** — payments that exhaust all retries are flagged for manual review
- **Async workers** — payment processing is decoupled from the API via Celery, so the API stays fast and non-blocking
- **Audit trail** — every attempt (success or failure) is logged to `retry_events` table

## Getting Started

### Prerequisites
- Docker & Docker Compose

### Run locally

```bash
# 1. Clone the repo
git clone https://github.com/Giddywiddit/payment-retry-system.git
cd payment-retry-system

# 2. Start all services (API, worker, PostgreSQL, Redis)
docker-compose up --build

# 3. API is live at http://localhost:8000
# 4. Interactive docs at http://localhost:8000/docs
```

### Run tests

```bash
python -m venv venv
source venv/bin/activate       # Windows: venv\Scripts\activate
pip install -r requirements.txt
pytest tests/ -v
```

## API Endpoints

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/v1/payments` | Create and queue a payment |
| `GET` | `/api/v1/payments` | List all payments (filter by `?status=`) |
| `GET` | `/api/v1/payments/{id}` | Get payment status |
| `GET` | `/api/v1/payments/{id}/events` | Get full retry history |
| `GET` | `/health` | Health check |

### Example request

```bash
curl -X POST http://localhost:8000/api/v1/payments \
  -H "Content-Type: application/json" \
  -d '{
    "idempotency_key": "order-xyz-001",
    "amount": 2999,
    "currency": "EUR",
    "recipient": "merchant@example.com"
  }'
```

### Example response

```json
{
  "id": "a3f1c2d4-...",
  "idempotency_key": "order-xyz-001",
  "amount": 2999,
  "currency": "EUR",
  "recipient": "merchant@example.com",
  "status": "pending",
  "retry_count": 0,
  "created_at": "2025-03-15T10:00:00",
  "updated_at": "2025-03-15T10:00:00"
}
```

## Payment Status Flow

```
pending → processing → success
                    └─► failed → (retry) → ... → dead_letter
```

## Project Structure

```
payment-retry-system/
├── app/
│   ├── api/
│   │   └── routes.py        # FastAPI route handlers
│   ├── core/
│   │   ├── config.py        # Settings & environment config
│   │   └── database.py      # SQLAlchemy engine & session
│   ├── models/
│   │   ├── payment.py       # ORM models
│   │   └── schemas.py       # Pydantic request/response schemas
│   ├── workers/
│   │   ├── celery_app.py    # Celery configuration
│   │   └── tasks.py         # Retry task logic
│   └── main.py              # FastAPI app entry point
├── tests/
│   └── test_payments.py     # API & idempotency tests
├── docker-compose.yml
├── Dockerfile
└── requirements.txt
```
