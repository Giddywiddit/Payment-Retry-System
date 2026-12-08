import logging
from celery import Task
from sqlalchemy import update

from app.core.config import settings
from app.core.database import SessionLocal
from app.gateways import get_gateway
from app.models.payment import Payment, PaymentStatus, RetryEvent, utcnow
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(bind=True, name="process_payment")
def process_payment(self: Task, payment_id: str):
    """
    Attempt to process a payment. On failure, schedules the next retry after
    RETRY_DELAYS[n]. When every retry has failed, moves it to dead-letter.
    """
    db = SessionLocal()
    try:
        # Claim the payment: only one worker can move it from pending/failed to processing,
        # so a task delivered twice (task_acks_late redelivers after a worker crash) cannot
        # charge it twice. A claimed payment whose worker died stays in processing for review.
        claimed = db.execute(
            update(Payment)
            .where(Payment.id == payment_id, Payment.status.in_([PaymentStatus.PENDING, PaymentStatus.FAILED]))
            .values(status=PaymentStatus.PROCESSING, updated_at=utcnow())
        ).rowcount
        db.commit()
        if not claimed:
            logger.info(f"Payment {payment_id} not processed: missing, or already processing or finished")
            return

        payment = db.get(Payment, payment_id)
        attempt = payment.retry_count + 1
        logger.info(f"Processing payment {payment_id} - attempt {attempt}")

        try:
            get_gateway().charge(
                idempotency_key=payment.idempotency_key,
                amount=payment.amount,
                currency=payment.currency,
                recipient=payment.recipient,
            )
        # Any error counts as a failed attempt, including a timeout where the charge may have gone
        # through: the retry sends the same idempotency key, so the provider does not charge twice.
        except Exception as e:
            error_msg = str(e)
            logger.warning(f"Payment {payment_id} attempt {attempt} failed: {error_msg}")
            payment.retry_count = attempt
            payment.updated_at = utcnow()
            _log_event(db, payment_id, attempt, "failed", error_msg)

            if attempt > len(settings.RETRY_DELAYS):
                payment.status = PaymentStatus.DEAD_LETTER
                logger.warning(f"Payment {payment_id} moved to dead-letter after {attempt} attempts")
                db.commit()
            else:
                delay = settings.RETRY_DELAYS[attempt - 1]
                payment.status = PaymentStatus.FAILED
                # Commit before scheduling, so the retry never reads the payment before this attempt is saved.
                db.commit()
                process_payment.apply_async(args=[payment_id], countdown=delay)
                logger.info(f"Payment {payment_id} retry {attempt} scheduled in {delay}s")
            return

        payment.status = PaymentStatus.SUCCESS
        payment.updated_at = utcnow()
        _log_event(db, payment_id, attempt, "success")
        db.commit()
        logger.info(f"Payment {payment_id} succeeded on attempt {attempt}")

    finally:
        db.close()


def _log_event(db, payment_id: str, attempt: int, status: str, error: str = None):
    db.add(RetryEvent(
        payment_id=payment_id,
        attempt_number=attempt,
        status=status,
        error_message=error,
        attempted_at=utcnow()
    ))
