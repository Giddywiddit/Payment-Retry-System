from app.core.config import settings
from app.gateways.base import GatewayError, PaymentGateway
from app.gateways.simulated import SimulatedGateway

# Add a real gateway by implementing PaymentGateway and registering it here.
GATEWAYS: dict[str, type[PaymentGateway]] = {
    "simulated": SimulatedGateway,
}


def get_gateway() -> PaymentGateway:
    try:
        return GATEWAYS[settings.GATEWAY]()
    except KeyError:
        raise ValueError(f"Unknown GATEWAY {settings.GATEWAY!r}; choose one of {sorted(GATEWAYS)}") from None


__all__ = ["GatewayError", "PaymentGateway", "get_gateway"]
