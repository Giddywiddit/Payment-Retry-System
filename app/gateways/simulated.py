import random

from app.core.config import settings
from app.gateways.base import GatewayError


class SimulatedGateway:
    """Succeeds at random (SIMULATED_SUCCESS_RATE), so the retry flow can be seen without a real provider."""

    def charge(self, *, idempotency_key: str, amount: int, currency: str, recipient: str) -> None:
        if random.random() >= settings.SIMULATED_SUCCESS_RATE:
            raise GatewayError("Gateway declined: insufficient funds")
