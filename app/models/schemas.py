from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime
from app.models.payment import PaymentStatus


class PaymentCreate(BaseModel):
    idempotency_key: str = Field(..., description="Unique key to prevent duplicate payments")
    amount: int = Field(..., gt=0, description="Amount in pence/cents")
    currency: str = Field(default="EUR", min_length=3, max_length=3)
    recipient: str = Field(..., description="Recipient identifier")


class PaymentResponse(BaseModel):
    id: str
    idempotency_key: str
    amount: int
    currency: str
    recipient: str
    status: PaymentStatus
    retry_count: int
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class RetryEventResponse(BaseModel):
    id: str
    payment_id: str
    attempt_number: int
    status: str
    error_message: Optional[str]
    attempted_at: datetime

    class Config:
        from_attributes = True
