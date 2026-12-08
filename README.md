# Payment Retry System

A backend service that takes payments over a REST API and retries the ones that fail. A failed payment is retried after 10 minutes, 1 hour and 24 hours; if the fourth attempt also fails, it is moved to dead-letter for manual review.

The payment gateway is simulated (it declines 40% of attempts by default), so the whole retry flow can be run locally. A real provider plugs in behind one interface.

## Run it

Needs Docker.

```sh
git clone https://github.com/Giddywiddit/Payment-Retry-System.git
cd Payment-Retry-System
docker compose up --build
```

The API is at http://localhost:8000 and its interactive docs at http://localhost:8000/docs.

```sh
curl -X POST http://localhost:8000/api/v1/payments \
  -H "Content-Type: application/json" \
  -d '{"idempotency_key": "order-001", "amount": 2999, "currency": "EUR", "recipient": "merchant@example.com"}'
```

Tests need Python 3.11+ and no database or Redis:

```sh
pip install -r requirements-dev.txt
pytest
```

## Architecture

```
POST /payments
      │
      ▼
 FastAPI ── same idempotency_key? ──► return the original payment (200)
      │
      ▼
 PostgreSQL  (payment saved as pending)
      │
      ▼
 Celery worker  (queue in Redis)
      │
      ├── success ──────────────► success
      │
      └── failure
            ├── attempt 1 ──► retry in 10 min
            ├── attempt 2 ──► retry in 1 hour
            ├── attempt 3 ──► retry in 24 hours
            └── attempt 4 ──► dead_letter
```

| Path | What it does |
|---|---|
| `app/api/routes.py` | REST endpoints and the idempotency check. |
| `app/workers/tasks.py` | One payment attempt, and scheduling the next retry. |
| `app/gateways/` | The `PaymentGateway` interface and the simulated gateway. |
| `app/models/` | Database tables (`payments`, `retry_events`) and request/response schemas. |
| `app/core/` | Settings (from the environment or `.env`) and the database session. |

## Design decisions

- **Idempotency is enforced by the database, not only by a check.** The API looks up the key first, but two identical requests can both pass that check at once. The unique index on `idempotency_key` lets exactly one insert win; the other request gets the winner's payment back. Reusing a key for a different amount, currency or recipient returns 409 instead of silently returning the old payment.
- **A worker claims a payment before charging it.** One `UPDATE … WHERE status IN (pending, failed)` moves it to `processing`, so a task delivered twice (Celery redelivers after a worker crash, because of `acks_late`) cannot charge twice. Tradeoff: if a worker dies mid-charge, the payment stays in `processing` and needs a person, rather than risking a second charge.
- **The idempotency key is passed to the gateway.** When a charge times out, it may still have gone through. The retry sends the same key, which providers such as Stripe and Adyen use to avoid charging again, so any error is safe to retry.
- **The attempt is saved before the retry is scheduled**, so a retry never reads stale state. If Redis is down at that moment, the payment stays `failed` with no retry queued.
- **Every attempt is recorded** in `retry_events`, at `GET /api/v1/payments/{id}/events`.
- **Tables are created at startup**, which is enough for one table set. A schema that changes would need migrations (Alembic).

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | `postgresql+psycopg://user:password@db:5432/payments` | Database. |
| `REDIS_URL` | `redis://redis:6379/0` | Celery broker. |
| `RETRY_DELAYS` | `[600, 3600, 86400]` | Seconds before each retry; one retry per entry. |
| `GATEWAY` | `simulated` | Which gateway in `app/gateways` to use. |
| `SIMULATED_SUCCESS_RATE` | `0.6` | Share of simulated attempts that succeed. |

## Adding a real gateway

Write a class with `charge(*, idempotency_key, amount, currency, recipient)` that raises on failure, register it in `GATEWAYS` in `app/gateways/__init__.py`, and set `GATEWAY` to its name.

## API

| Method | Endpoint | Description |
|---|---|---|
| `POST` | `/api/v1/payments` | Create and queue a payment (201), or return the original for a repeated key (200). |
| `GET` | `/api/v1/payments` | List payments, optionally `?status=pending\|processing\|success\|failed\|dead_letter`. |
| `GET` | `/api/v1/payments/{id}` | One payment. |
| `GET` | `/api/v1/payments/{id}/events` | Every attempt, in order. |
| `GET` | `/health` | Health check. |
