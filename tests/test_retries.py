from unittest.mock import patch

import pytest

from app.core.config import settings
from app.gateways import GatewayError, get_gateway
from app.gateways.simulated import SimulatedGateway
from app.models.payment import Payment, PaymentStatus
from app.workers import tasks


class ScriptedGateway:
    """Fails the first `failures` charges, then succeeds. Records every call."""

    def __init__(self, failures, error=GatewayError("declined")):
        self.failures, self.error, self.calls = failures, error, []

    def charge(self, **kwargs):
        self.calls.append(kwargs)
        if len(self.calls) <= self.failures:
            raise self.error


@pytest.fixture
def payment(db):
    with db() as session:
        p = Payment(idempotency_key="k1", amount=500, currency="EUR", recipient="bob")
        session.add(p)
        session.commit()
        return p.id


def run(payment_id, gateway, times=10):
    """Runs the task, then each retry it schedules, as Celery would. Returns the delays used."""
    delays = []
    with patch.object(tasks, "get_gateway", return_value=gateway), \
            patch.object(tasks.process_payment, "apply_async", side_effect=lambda args, countdown: delays.append(countdown)):
        for _ in range(times):
            scheduled = len(delays)
            tasks.process_payment.run(payment_id)
            if len(delays) == scheduled:
                break
    return delays


def load(db, payment_id):
    with db() as session:
        p = session.get(Payment, payment_id)
        return p.status, p.retry_count, [(e.attempt_number, e.status) for e in p.events]


def test_success_first_time(db, payment):
    gateway = ScriptedGateway(failures=0)
    assert run(payment, gateway) == []
    assert load(db, payment) == (PaymentStatus.SUCCESS, 0, [(1, "success")])
    assert gateway.calls == [{"idempotency_key": "k1", "amount": 500, "currency": "EUR", "recipient": "bob"}]


def test_succeeds_on_a_retry(db, payment):
    assert run(payment, ScriptedGateway(failures=2)) == [600, 3600]
    assert load(db, payment) == (PaymentStatus.SUCCESS, 2, [(1, "failed"), (2, "failed"), (3, "success")])


def test_every_retry_runs_before_dead_letter(db, payment):
    """Three retries after 10 min, 1 hr and 24 hr: four attempts in all."""
    gateway = ScriptedGateway(failures=99)
    assert run(payment, gateway) == [600, 3600, 86400]
    status, retries, events = load(db, payment)
    assert (status, retries) == (PaymentStatus.DEAD_LETTER, 4)
    assert events == [(n, "failed") for n in (1, 2, 3, 4)]
    assert len(gateway.calls) == 4


def test_retry_schedule_follows_settings(db, payment, monkeypatch):
    monkeypatch.setattr(settings, "RETRY_DELAYS", [1])
    assert run(payment, ScriptedGateway(failures=99)) == [1]
    assert load(db, payment)[0] == PaymentStatus.DEAD_LETTER


def test_unexpected_error_counts_as_a_failed_attempt(db, payment):
    run(payment, ScriptedGateway(failures=1, error=TimeoutError("gateway timed out")))
    status, _, events = load(db, payment)
    assert status == PaymentStatus.SUCCESS
    assert events == [(1, "failed"), (2, "success")]


@pytest.mark.parametrize("state", [PaymentStatus.SUCCESS, PaymentStatus.DEAD_LETTER, PaymentStatus.PROCESSING])
def test_duplicate_delivery_does_not_charge_again(db, payment, state):
    with db() as session:
        session.get(Payment, payment).status = state
        session.commit()
    gateway = ScriptedGateway(failures=0)
    run(payment, gateway)
    assert gateway.calls == []
    assert load(db, payment) == (state, 0, [])


def test_missing_payment_is_ignored(db):
    gateway = ScriptedGateway(failures=0)
    run("no-such-id", gateway)
    assert gateway.calls == []


def test_simulated_gateway(monkeypatch):
    monkeypatch.setattr(settings, "SIMULATED_SUCCESS_RATE", 1.0)
    SimulatedGateway().charge(idempotency_key="k", amount=1, currency="EUR", recipient="r")
    monkeypatch.setattr(settings, "SIMULATED_SUCCESS_RATE", 0.0)
    with pytest.raises(GatewayError):
        SimulatedGateway().charge(idempotency_key="k", amount=1, currency="EUR", recipient="r")


def test_unknown_gateway_is_a_clear_error(monkeypatch):
    monkeypatch.setattr(settings, "GATEWAY", "stripe")
    with pytest.raises(ValueError, match="Unknown GATEWAY 'stripe'"):
        get_gateway()
