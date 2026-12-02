"""Preview or backfill referral depth and paid-referral milestones.

Dry-run (default):
    python scripts/backfill_referral_milestones.py

Apply only after reviewing the report:
    python scripts/backfill_referral_milestones.py --apply

The script only updates referrals.level and users' paid_referrals_count /
personal_discount. It never writes referral_rewards, subscriptions, or payment rows.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote_plus

import sqlalchemy as sa
from sqlalchemy.ext.asyncio import create_async_engine

MAX_REFERRAL_LEVEL = 2


def milestone_discount(count: int) -> int:
    if count >= 10:
        return 25
    if count >= 5:
        return 15
    if count >= 3:
        return 10
    if count >= 1:
        return 5
    return 0


def calculate_referral_levels(referral_rows: Sequence[Any]) -> dict[int, int]:
    referrals_by_referred = {int(row["referred_id"]): row for row in referral_rows}
    computed_levels: dict[int, int] = {}
    errors: list[str] = []

    for row in referral_rows:
        current = int(row["referred_id"])
        parent_count = 0
        visited = {current}
        while current in referrals_by_referred:
            parent_referral = referrals_by_referred[current]
            current = int(parent_referral["referrer_id"])
            if current in visited:
                errors.append(f"cycle detected while walking referral id={row['id']}")
                break
            visited.add(current)
            parent_count += 1
        computed_levels[int(row["id"])] = min(max(parent_count, 1), MAX_REFERRAL_LEVEL)

    if errors:
        raise RuntimeError(
            "Refusing to apply because the referral graph is invalid: " + "; ".join(errors)
        )
    return computed_levels


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="write the reviewed referral depth and milestone changes (default is dry-run)",
    )
    return parser


def database_url() -> str:
    explicit = os.environ.get("DATABASE_URL")
    if explicit:
        if explicit.startswith("postgresql+asyncpg://"):
            return explicit
        return explicit.replace("postgresql://", "postgresql+asyncpg://", 1)

    host = os.environ.get("DATABASE_HOST", "remnashop-db")
    port = os.environ.get("DATABASE_PORT", "5432")
    name = os.environ.get("DATABASE_NAME", "remnashop")
    user = os.environ.get("DATABASE_USER", "remnashop")
    password = os.environ.get("DATABASE_PASSWORD", "")
    if not password:
        raise RuntimeError("DATABASE_PASSWORD or DATABASE_URL must be set")
    return (
        f"postgresql+asyncpg://{quote_plus(user)}:{quote_plus(password)}"
        f"@{host}:{port}/{name}"
    )


@dataclass(frozen=True)
class UserMilestoneChange:
    user_id: int
    telegram_id: int | None
    username: str | None
    old_count: int
    new_count: int
    old_discount: int
    new_discount: int


def summarize_rewards(reward_summary: Any) -> str:
    return (
        "rows={rows}, issued={issued}, issued amount={issued_amount}, "
        "pending={pending}, pending amount={pending_amount}"
    ).format(**reward_summary)


def build_report(
    apply: bool,
    referral_count: int,
    depth_counts: Counter[int],
    level_changes: list[tuple[int, int]],
    user_changes: list[UserMilestoneChange],
    reward_summary: Any,
) -> str:
    report = [
        "APPLY" if apply else "DRY RUN — no changes written",
        "=" * 100,
        f"Referral rows: {referral_count}",
        "Computed depth (capped to configured two levels): "
        f"level 1={depth_counts[1]}, level 2={depth_counts[2]}",
        f"Referral level rows to update: {len(level_changes)}",
        f"Users whose paid count/discount would change: {len(user_changes)}",
        "",
        "Referral level changes (id, new level):",
        *(f"  {referral_id}: {level}" for referral_id, level in level_changes),
        "",
        "User milestone changes (id, tg, username, old count, new count, old %, new %):",
        *(
            "  "
            + " | ".join(
                str(value)
                for value in (
                    change.user_id,
                    change.telegram_id,
                    change.username,
                    change.old_count,
                    change.new_count,
                    change.old_discount,
                    change.new_discount,
                )
            )
            for change in user_changes
        ),
        "",
        "Referral reward invariant before:",
        "  " + summarize_rewards(reward_summary),
    ]
    return "\n".join(report) + "\n"


async def main(apply: bool) -> None:
    engine = create_async_engine(database_url(), echo=False)
    try:
        async with engine.begin() as conn:
            if apply:
                await conn.execute(
                    sa.text(
                        "LOCK TABLE referrals, users, transactions, referral_rewards "
                        "IN SHARE ROW EXCLUSIVE MODE"
                    )
                )

            referral_rows = (
                await conn.execute(
                    sa.text(
                        "SELECT id, referrer_id, referred_id, level::text AS level "
                        "FROM referrals ORDER BY id"
                    )
                )
            ).mappings().all()

            user_rows = (
                await conn.execute(
                    sa.text(
                        "SELECT id, telegram_id, username, paid_referrals_count, "
                        "personal_discount FROM users ORDER BY id"
                    )
                )
            ).mappings().all()

            paid_rows = (
                await conn.execute(
                    sa.text(
                        "SELECT DISTINCT user_id FROM transactions "
                        "WHERE status::text = 'COMPLETED' "
                        "AND is_test IS FALSE AND is_gift IS FALSE "
                        "AND purchase_type::text IN ('NEW', 'RENEW', 'CHANGE') "
                        "AND COALESCE(plan_snapshot->>'is_trial', 'false') = 'false' "
                        "AND COALESCE((pricing->>'final_amount')::numeric, 0) > 0"
                    )
                )
            ).all()

            reward_before = (
                await conn.execute(
                    sa.text(
                        "SELECT count(*) AS rows, "
                        "count(*) FILTER (WHERE is_issued) AS issued, "
                        "COALESCE(sum(amount) FILTER (WHERE is_issued), 0) AS issued_amount, "
                        "count(*) FILTER (WHERE NOT is_issued) AS pending, "
                        "COALESCE(sum(amount) FILTER (WHERE NOT is_issued), 0) AS pending_amount "
                        "FROM referral_rewards"
                    )
                )
            ).mappings().one()

            computed_levels = calculate_referral_levels(referral_rows)

            paid_users = {row[0] for row in paid_rows}
            paid_direct_counts: Counter[int] = Counter()
            for row in referral_rows:
                if row["referred_id"] in paid_users:
                    paid_direct_counts[row["referrer_id"]] += 1

            depth_counts = Counter(computed_levels.values())
            level_changes = [
                (row["id"], computed_levels[row["id"]])
                for row in referral_rows
                if row["level"].upper()
                != ("FIRST" if computed_levels[row["id"]] == 1 else "SECOND")
            ]
            user_changes = []
            for user in user_rows:
                count = paid_direct_counts[user["id"]]
                old_discount = int(user["personal_discount"] or 0)
                target_discount = max(old_discount, milestone_discount(count))
                if (
                    count != int(user["paid_referrals_count"] or 0)
                    or target_discount != old_discount
                ):
                    user_changes.append(
                        UserMilestoneChange(
                            user_id=user["id"],
                            telegram_id=user["telegram_id"],
                            username=user["username"],
                            old_count=int(user["paid_referrals_count"] or 0),
                            new_count=count,
                            old_discount=old_discount,
                            new_discount=target_discount,
                        )
                    )

            sys.stdout.write(
                build_report(
                    apply,
                    len(referral_rows),
                    depth_counts,
                    level_changes,
                    user_changes,
                    reward_before,
                )
            )

            if not apply:
                sys.stdout.write(
                    "\nNo data has been changed. Review this report, "
                    "then run with --apply to write.\n"
                )
                return

            for referral_id, level in level_changes:
                await conn.execute(
                    sa.text(
                        "UPDATE referrals SET level = CAST(:level AS referral_level) WHERE id = :id"
                    ),
                    {
                        "id": referral_id,
                        "level": "FIRST" if level == 1 else "SECOND",
                    },
                )
            for change in user_changes:
                await conn.execute(
                    sa.text(
                        "UPDATE users SET paid_referrals_count = :count, "
                        "personal_discount = :discount WHERE id = :id"
                    ),
                    {
                        "id": change.user_id,
                        "count": change.new_count,
                        "discount": change.new_discount,
                    },
                )

            reward_after = (
                await conn.execute(
                    sa.text(
                        "SELECT count(*) AS rows, "
                        "count(*) FILTER (WHERE is_issued) AS issued, "
                        "COALESCE(sum(amount) FILTER (WHERE is_issued), 0) AS issued_amount, "
                        "count(*) FILTER (WHERE NOT is_issued) AS pending, "
                        "COALESCE(sum(amount) FILTER (WHERE NOT is_issued), 0) AS pending_amount "
                        "FROM referral_rewards"
                    )
                )
            ).mappings().one()
            if dict(reward_before) != dict(reward_after):
                raise RuntimeError(
                    "Referral rewards changed unexpectedly; rolling back transaction. "
                    f"before={dict(reward_before)}, after={dict(reward_after)}"
                )

            actual_depths = (
                await conn.execute(
                    sa.text(
                        "SELECT level::text AS level, count(*) AS count "
                        "FROM referrals GROUP BY level"
                    )
                )
            ).mappings().all()

            applied_report = [
                "",
                "Applied. Referral rewards are unchanged.",
                "Persisted levels:",
                *(f"  {row['level']}: {row['count']}" for row in actual_depths),
                "",
                "Reward snapshot after:",
                "  " + summarize_rewards(reward_after),
            ]
            sys.stdout.write("\n".join(applied_report) + "\n")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    args = build_parser().parse_args()
    try:
        asyncio.run(main(args.apply))
    except Exception as exc:
        sys.stderr.write(f"ERROR: {exc}\n")
        raise
