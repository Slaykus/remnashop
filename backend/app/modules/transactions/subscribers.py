from typing import Final, Union, cast

from app.core.event_bus import EventBus
from app.core.events import StoredEvent
from app.modules.settings import AccessSettingsChangedEvent
from app.modules.subscriptions import (
    SubscriptionAddOnGrantedEvent,
    SubscriptionChangedEvent,
    SubscriptionEditedEvent,
    SubscriptionPurchasedEvent,
    SubscriptionRenewedEvent,
)
from app.modules.transactions.dispatch import (
    CreateMoyNalogReceiptDispatch,
    MarkOrderFulfilledDispatch,
    NotifyPaymentWaitlistDispatch,
)
from app.modules.transactions.tasks import (
    create_moy_nalog_receipt_task,
    mark_order_fulfilled_task,
    notify_payment_waitlist_task,
)

_notify_payment_waitlist: Final[NotifyPaymentWaitlistDispatch] = cast(
    NotifyPaymentWaitlistDispatch, notify_payment_waitlist_task
)
_mark_order_fulfilled: Final[MarkOrderFulfilledDispatch] = cast(
    MarkOrderFulfilledDispatch, mark_order_fulfilled_task
)
_queue_receipt: Final[CreateMoyNalogReceiptDispatch] = cast(
    CreateMoyNalogReceiptDispatch, create_moy_nalog_receipt_task
)


async def _notify_waitlist(event: AccessSettingsChangedEvent, entry: StoredEvent) -> None:
    if event.payments_reenabled:
        await _notify_payment_waitlist.kiq(outbox_id=entry.outbox_id)


async def _mark_fulfilled(
    event: Union[
        SubscriptionPurchasedEvent,
        SubscriptionRenewedEvent,
        SubscriptionChangedEvent,
        SubscriptionAddOnGrantedEvent,
        SubscriptionEditedEvent,
    ],
    entry: StoredEvent,
) -> None:
    if event.payment_key is not None:
        await _mark_order_fulfilled.kiq(
            payment_key=event.payment_key,
            subscription_id=event.subscription_id,
            added_days=getattr(event, "added_days", None),
        )
        await _queue_receipt.kiq(payment_key=event.payment_key)


def register_subscribers(bus: EventBus) -> None:
    bus.subscribe(AccessSettingsChangedEvent, _notify_waitlist)
    bus.subscribe(SubscriptionPurchasedEvent, _mark_fulfilled)
    bus.subscribe(SubscriptionRenewedEvent, _mark_fulfilled)
    bus.subscribe(SubscriptionChangedEvent, _mark_fulfilled)
    # a bought device/traffic add-on or a paid traffic reset fulfills its order too;
    # promocode grants and admin edits carry no payment_key and are skipped above
    bus.subscribe(SubscriptionAddOnGrantedEvent, _mark_fulfilled)
    bus.subscribe(SubscriptionEditedEvent, _mark_fulfilled)
