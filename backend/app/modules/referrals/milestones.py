"""Fork referral-milestone tiers: unique paid direct referrals -> personal discount.

The weather names double as the customer's gamification status.
"""

from typing import Final

# (referrals_needed, discount_percent, emoji, name)
MILESTONE_TIERS: Final[list[tuple[int, int, str, str]]] = [
    (10, 25, "⛈️", "Шторм"),
    (5, 15, "🌧️", "Дождь"),
    (3, 10, "☁️", "Облако"),
    (1, 5, "💧", "Капля"),
]

_DISCOUNTS: Final[list[int]] = [0, 5, 10, 15, 25]


def get_tier_for_count(count: int) -> int:
    if count >= 10:
        return 4
    if count >= 5:
        return 3
    if count >= 3:
        return 2
    if count >= 1:
        return 1
    return 0


def get_discount_for_tier(tier: int) -> int:
    return _DISCOUNTS[tier] if 0 <= tier < len(_DISCOUNTS) else 0


def get_tier_for_discount(discount_pct: int) -> int:
    if discount_pct >= 25:
        return 4
    if discount_pct >= 15:
        return 3
    if discount_pct >= 10:
        return 2
    if discount_pct >= 5:
        return 1
    return 0


def tier_name(tier: int) -> str:
    for needed, _pct, _emoji, name in MILESTONE_TIERS:
        if get_tier_for_count(needed) == tier:
            return name
    return ""
