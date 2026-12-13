from datetime import datetime
from typing import Optional, Protocol

from app.core.enums import FulfillmentHold


class ReferrerLookup(Protocol):
    async def has_referrer(self, user_id: int) -> bool: ...


class OrderFailer(Protocol):
    async def fail_unpaid_free_order(self, idempotency_key: str) -> None:
        """Fails a paid free order left unissued and hands its one-shot discount back."""
        ...


class PaidOrderHold(Protocol):
    async def hold_paid_order(self, idempotency_key: str, hold: FulfillmentHold) -> bool:
        """Leaves a paid order to an admin; False when no paid order has the key."""
        ...


class OpenOrderCounter(Protocol):
    # NEW orders that can still become a subscription: unexpired PENDING or PAID-unlinked
    async def count_open_new_orders(
        self, user_id: int, now: datetime, *, exclude_key: Optional[str] = None
    ) -> int: ...


class RecurringPaymentCloser(Protocol):
    async def close_for_plan_change(self, subscription_id: int) -> None: ...


class GiftIssuer(Protocol):
    async def issue(self, idempotency_key: str) -> None:
        """Turns a paid gift order into its one-time subscription promocode."""
        ...


class GiftPromocodeCreator(Protocol):
    async def create_gift(
        self, code: str, plan_id: int, duration_days: int, expires_at: datetime
    ) -> None:
        """Issues the one-time SUBSCRIPTION promocode a paid gift redeem s to."""
        ...


class GiftPaidMarker(Protocol):
    async def mark_paid(self, order_id: int, code: str) -> None:
        """Marks the gift token behind a paid order as issued with its code."""
        ...


class PlanDiscountUsage(Protocol):
    # paid and still payable purchases at the plan's discount per plan, each counted
    # from its sale's start
    async def count_plan_discount_uses(
        self, user_id: int, since_by_plan: dict[int, Optional[datetime]], now: datetime
    ) -> dict[int, int]: ...
