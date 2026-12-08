from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models.payment import PaymentStatus


class PaymentCreate(BaseModel):
    idempotency_key: str = Field(..., min_length=1, max_length=255, description="Unique key to prevent duplicate payments")
    amount: int = Field(..., gt=0, description="Amount in pence/cents")
    currency: str = Field(default="EUR", pattern="^[A-Z]{3}$", description="ISO 4217 code, such as EUR")
    recipient: str = Field(..., min_length=1, description="Recipient identifier")


class PaymentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    idempotency_key: str
    amount: int
    currency: str
    recipient: str
    status: PaymentStatus
    retry_count: int
    created_at: datetime
    updated_at: datetime


class RetryEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    payment_id: str
    attempt_number: int
    status: str
    error_message: Optional[str]
    attempted_at: datetime
