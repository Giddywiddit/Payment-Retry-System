from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from typing import Optional
from app.core.database import get_db
from app.models.payment import Payment, PaymentStatus, RetryEvent
from app.models.schemas import PaymentCreate, PaymentResponse, RetryEventResponse
from app.workers.tasks import process_payment

router = APIRouter()


def _same_request(payment: Payment, payload: PaymentCreate) -> bool:
    return (payment.amount, payment.currency, payment.recipient) == (payload.amount, payload.currency, payload.recipient)


def _replay(payment: Payment, payload: PaymentCreate, response: Response) -> Payment:
    """A repeat of an earlier request: return the original payment, with 200 instead of 201."""
    if not _same_request(payment, payload):
        raise HTTPException(status_code=409, detail="This idempotency_key was already used for a different payment")
    response.status_code = 200
    return payment


@router.post("/payments", response_model=PaymentResponse, status_code=201)
def create_payment(
    payload: PaymentCreate,
    response: Response,
    db: Session = Depends(get_db)
):
    """
    Create and queue a new payment.
    Idempotency key prevents duplicate submissions: repeating a request with the same key
    returns the original payment (200) instead of creating a new one. Reusing a key for a
    different amount, currency or recipient is rejected (409).
    """
    existing = db.query(Payment).filter(Payment.idempotency_key == payload.idempotency_key).first()
    if existing:
        return _replay(existing, payload, response)

    payment = Payment(
        idempotency_key=payload.idempotency_key,
        amount=payload.amount,
        currency=payload.currency,
        recipient=payload.recipient,
        status=PaymentStatus.PENDING
    )
    db.add(payment)
    try:
        db.commit()
    except IntegrityError:
        # Another request with the same key was inserted between the check above and this
        # commit. The unique index on idempotency_key makes exactly one of them win.
        db.rollback()
        winner = db.query(Payment).filter(Payment.idempotency_key == payload.idempotency_key).one()
        return _replay(winner, payload, response)
    db.refresh(payment)

    # Dispatch to Celery worker queue immediately
    process_payment.delay(payment.id)

    return payment


@router.get("/payments/{payment_id}", response_model=PaymentResponse)
def get_payment(payment_id: str, db: Session = Depends(get_db)):
    """Retrieve a payment and its current status."""
    payment = db.query(Payment).filter(Payment.id == payment_id).first()
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")
    return payment


@router.get("/payments/{payment_id}/events", response_model=list[RetryEventResponse])
def get_payment_events(payment_id: str, db: Session = Depends(get_db)):
    """Retrieve the full retry event history for a payment."""
    payment = db.query(Payment).filter(Payment.id == payment_id).first()
    if not payment:
        raise HTTPException(status_code=404, detail="Payment not found")
    return payment.events


@router.get("/payments", response_model=list[PaymentResponse])
def list_payments(
    status: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """List all payments, optionally filtered by status."""
    query = db.query(Payment)
    if status:
        try:
            query = query.filter(Payment.status == PaymentStatus(status))
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid status: {status}")
    return query.order_by(Payment.created_at.desc()).all()
