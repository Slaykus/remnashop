from typing import Final, Union, cast

from app.core.event_bus import EventBus
from app.core.events import StoredEvent
from app.modules.partners.dispatch import (
    AccruePartnerEarningDispatch,
    CancelPartnerEarningDispatch,
)
from app.modules.partners.tasks import (
    accrue_partner_earning_task,
    cancel_partner_earning_task,
)
from app.modules.subscriptions import (
    SubscriptionChangedEvent,
    SubscriptionPurchasedEvent,
    SubscriptionRenewedEvent,
)
from app.modules.transactions import TransactionRefundedEvent

_accrue: Final[AccruePartnerEarningDispatch] = cast(
    AccruePartnerEarningDispatch, accrue_partner_earning_task
)
_cancel: Final[CancelPartnerEarningDispatch] = cast(
    CancelPartnerEarningDispatch, cancel_partner_earning_task
)

_PaidEvent = Union[SubscriptionPurchasedEvent, SubscriptionRenewedEvent, SubscriptionChangedEvent]


async def _on_paid(event: _PaidEvent, entry: StoredEvent) -> None:
    if not event.payment_key:
        return  # trial/promocode/grant: only paid orders earn a partner share
    await _accrue.kiq(user_id=event.user.id, payment_key=event.payment_key)


async def _on_refunded(event: TransactionRefundedEvent, entry: StoredEvent) -> None:
    if not event.payment_key:
        return
    await _cancel.kiq(payment_key=event.payment_key)


def register_subscribers(bus: EventBus) -> None:
    bus.subscribe(SubscriptionPurchasedEvent, _on_paid)
    bus.subscribe(SubscriptionRenewedEvent, _on_paid)
    bus.subscribe(SubscriptionChangedEvent, _on_paid)
    bus.subscribe(TransactionRefundedEvent, _on_refunded)
