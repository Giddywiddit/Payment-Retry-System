from typing import Protocol


class GatewayError(Exception):
    """The gateway declined or could not process the charge. The payment is retried."""


class PaymentGateway(Protocol):
    def charge(self, *, idempotency_key: str, amount: int, currency: str, recipient: str) -> None:
        """
        Charge the payment, or raise GatewayError.

        Pass idempotency_key to the provider (Stripe and Adyen both accept one), so a
        retry of a charge that actually went through is not charged twice.
        """
        ...
