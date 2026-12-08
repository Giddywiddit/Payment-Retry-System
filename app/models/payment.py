import enum
import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Integer, DateTime, Enum, ForeignKey, Text
from sqlalchemy.orm import relationship
from app.core.database import Base


def utcnow() -> datetime:
    """The current UTC time, without a timezone, as the DateTime columns store it."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class PaymentStatus(str, enum.Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    SUCCESS = "success"
    FAILED = "failed"
    DEAD_LETTER = "dead_letter"


class Payment(Base):
    __tablename__ = "payments"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    idempotency_key = Column(String, unique=True, nullable=False, index=True)
    amount = Column(Integer, nullable=False)          # in pence/cents
    currency = Column(String(3), default="EUR")
    recipient = Column(String, nullable=False)
    status = Column(Enum(PaymentStatus), default=PaymentStatus.PENDING)
    retry_count = Column(Integer, default=0)
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)

    events = relationship("RetryEvent", back_populates="payment", order_by="RetryEvent.attempt_number")


class RetryEvent(Base):
    __tablename__ = "retry_events"

    id = Column(String, primary_key=True, default=lambda: str(uuid.uuid4()))
    payment_id = Column(String, ForeignKey("payments.id"), nullable=False)
    attempt_number = Column(Integer, nullable=False)
    status = Column(String, nullable=False)           # success / failed
    error_message = Column(Text, nullable=True)
    attempted_at = Column(DateTime, default=utcnow)

    payment = relationship("Payment", back_populates="events")
