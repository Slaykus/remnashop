"""Device add-on pricing (fork port): +1 device at a dynamic, prorated price.

The price is the marginal cost of raising the ceiling by one device, prorated to the
days left and discounted by the subscription term — not a fixed pack. Rates fall with
volume but stay near the per-seat Solo price while devices are few (anti group-buy).
"""

from decimal import ROUND_HALF_UP, Decimal
from typing import Final, Optional

BASE_DEVICES: Final[int] = 2
MAX_ADDON_DEVICES: Final[int] = 10

_RATES: Final[tuple[tuple[int, Decimal], ...]] = (
    (6, Decimal(80)),
    (10, Decimal(70)),
    (20, Decimal(60)),
    (10**6, Decimal(50)),
)

_TERM_FACTORS: Final[dict[int, Decimal]] = {
    30: Decimal("1.0"),
    90: Decimal("0.9"),
    180: Decimal("0.8"),
    365: Decimal("0.6904"),
}

_DAYS_IN_MONTH: Final[Decimal] = Decimal(30)


def monthly_rate(device_index: int) -> Decimal:
    if device_index <= BASE_DEVICES:
        return Decimal(0)
    for upper_bound, rate in _RATES:
        if device_index <= upper_bound:
            return rate
    return _RATES[-1][1]


def monthly_extra_price(total_devices: int) -> Decimal:
    if total_devices <= BASE_DEVICES:
        return Decimal(0)
    return sum(
        (monthly_rate(i) for i in range(BASE_DEVICES + 1, total_devices + 1)), Decimal(0)
    )


def term_factor(term_days: int) -> Decimal:
    return _TERM_FACTORS.get(term_days, Decimal("1.0"))


def _raw_extra_price(total_devices: int, term_days: int, days: int) -> Decimal:
    if days <= 0 or total_devices <= BASE_DEVICES:
        return Decimal(0)
    return (
        monthly_extra_price(total_devices)
        * term_factor(term_days)
        * Decimal(days)
        / _DAYS_IN_MONTH
    )


def extra_devices_price(total_devices: int, term_days: int, days: Optional[int] = None) -> Decimal:
    if days is None:
        days = term_days
    return _raw_extra_price(total_devices, term_days, days).quantize(
        Decimal("1"), rounding=ROUND_HALF_UP
    )


def one_more_device_price(
    current_devices: int, term_days: int, days: Optional[int] = None
) -> Decimal:
    if days is None:
        days = term_days
    delta = _raw_extra_price(current_devices + 1, term_days, days) - _raw_extra_price(
        current_devices, term_days, days
    )
    return max(Decimal(0), delta).quantize(Decimal("1"), rounding=ROUND_HALF_UP)