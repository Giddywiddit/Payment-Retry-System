import random
import logging
from datetime import datetime
from celery import Task
from app.workers.celery_app import celery_app
from app.core.database import SessionLocal
from app.core.config import settings
from app.models.payment import Payment, PaymentStatus, RetryEvent

logger = logging.getLogger(__name__)


def _simulate_payment_gateway(payment: Payment) -> bool:
    """
    Simulates an external payment gateway call.
    In production, replace with a real gateway SDK (Stripe, Adyen, etc.)
    Returns True on success, raises on failure.
    """
    # Simulate ~60% success rate for demo purposes
    if random.random() < 0.6:
        return True
    raise Exception("Gateway declined: insufficient funds")


@celery_app.task(bind=True, name="process_payment")
def process_payment(self: Task, payment_id: str):
    """
    Attempt to process a payment. On failure, schedules the next retry
    using exponential backoff. After MAX_RETRIES, moves to dead-letter.
    """
    db = SessionLocal()
    try:
        payment = db.query(Payment).filter(Payment.id == payment_id).first()
        if not payment:
            logger.error(f"Payment {payment_id} not found")
            return

        if payment.status in (PaymentStatus.SUCCESS, PaymentStatus.DEAD_LETTER):
            logger.info(f"Payment {payment_id} already in terminal state: {payment.status}")
            return

        payment.status = PaymentStatus.PROCESSING
        payment.updated_at = datetime.utcnow()
        db.commit()

        attempt = payment.retry_count + 1
        logger.info(f"Processing payment {payment_id} - attempt {attempt}")

        try:
            _simulate_payment_gateway(payment)

            # Success path
            payment.status = PaymentStatus.SUCCESS
            payment.updated_at = datetime.utcnow()
            _log_event(db, payment_id, attempt, "success")
            logger.info(f"Payment {payment_id} succeeded on attempt {attempt}")

        except Exception as e:
            error_msg = str(e)
            logger.warning(f"Payment {payment_id} attempt {attempt} failed: {error_msg}")
            payment.retry_count = attempt
            _log_event(db, payment_id, attempt, "failed", error_msg)

            if attempt >= settings.MAX_RETRIES:
                # Dead-letter: no more retries
                payment.status = PaymentStatus.DEAD_LETTER
                payment.updated_at = datetime.utcnow()
                logger.warning(f"Payment {payment_id} moved to dead-letter after {attempt} attempts")
            else:
                # Schedule next retry with backoff delay
                delay = settings.RETRY_DELAYS[attempt - 1]
                payment.status = PaymentStatus.FAILED
                payment.updated_at = datetime.utcnow()
                process_payment.apply_async(
                    args=[payment_id],
                    countdown=delay
                )
                logger.info(f"Payment {payment_id} retry {attempt + 1} scheduled in {delay}s")

        db.commit()

    finally:
        db.close()


def _log_event(db, payment_id: str, attempt: int, status: str, error: str = None):
    event = RetryEvent(
        payment_id=payment_id,
        attempt_number=attempt,
        status=status,
        error_message=error,
        attempted_at=datetime.utcnow()
    )
    db.add(event)
