"""Fork sidecar transfer: custom tables the vanilla converter does not carry.

Partners (program/earnings/payouts), node quota, ad-link bonus/promo extras,
per-user milestone counters and the ad-click history. Tables are created by
migration 1085; ids are preserved so the feature port can attach to them.
"""

from collections.abc import Mapping, Sequence
from typing import Any, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    Text,
    insert,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncConnection

from app.cli.legacy.report import MigrationReport

_META = MetaData()

partners = Table(
    "partners",
    _META,
    Column("id", Integer, primary_key=True),
    Column("user_id", Integer, nullable=False),
    Column("rate_pct", Numeric(5, 2), nullable=False),
    Column("hold_days", Integer, nullable=False),
    Column("min_payout", Numeric(12, 2), nullable=False),
    Column("max_bonus_days", Integer, nullable=False),
    Column("is_active", Boolean, nullable=False),
    Column("payout_details", Text),
    Column("note", Text),
    Column("payout_requested_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True)),
    Column("updated_at", DateTime(timezone=True)),
)

partner_payouts = Table(
    "partner_payouts",
    _META,
    Column("id", Integer, primary_key=True),
    Column("partner_id", Integer, nullable=False),
    Column("amount", Numeric(12, 2), nullable=False),
    Column("note", Text),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("confirmed_at", DateTime(timezone=True)),
    Column("created_by", Integer),
)

partner_earnings = Table(
    "partner_earnings",
    _META,
    Column("id", Integer, primary_key=True),
    Column("partner_id", Integer, nullable=False),
    Column("transaction_id", Integer, nullable=False),
    Column("referred_user_id", Integer),
    Column("amount", Numeric(12, 2), nullable=False),
    Column("rate_pct", Numeric(5, 2), nullable=False),
    Column("payment_amount", Numeric(12, 2), nullable=False),
    Column("status", String(16), nullable=False),
    Column("available_at", DateTime(timezone=True), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("paid_at", DateTime(timezone=True)),
    Column("payout_id", Integer),
)

user_node_quota = Table(
    "user_node_quota",
    _META,
    Column("id", Integer, primary_key=True),
    Column("user_id", Integer, nullable=False),
    Column("is_restricted", Boolean, nullable=False),
    Column("period_start", DateTime(timezone=True), nullable=False),
    Column("used_bytes", BigInteger, nullable=False),
    Column("reset_baseline_bytes", BigInteger, nullable=False),
    Column("last_checked_at", DateTime(timezone=True)),
    Column("warned_at", DateTime(timezone=True)),
    Column("restricted_at", DateTime(timezone=True)),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
)

ad_link_extras = Table(
    "ad_link_extras",
    _META,
    Column("ad_link_id", Integer, primary_key=True),
    Column("bonus_points", Integer, nullable=False),
    Column("bonus_days", Integer, nullable=False),
    Column("bonus_discount_pct", Integer, nullable=False),
    Column("bonus_discount_once_pct", Integer, nullable=False),
    Column("clicks_count", Integer, nullable=False),
    Column("promo_text", Text),
    Column("promo_photo_id", Text),
    Column("promo_media_type", String(16)),
    Column("promo_format", String(16)),
    Column("promo_buttons", JSONB, nullable=False),
    Column("owner_user_id", Integer),
)

user_extras = Table(
    "user_extras",
    _META,
    Column("user_id", Integer, primary_key=True),
    Column("paid_referrals_count", Integer, nullable=False),
    Column("purchase_discount_expires_at", DateTime(timezone=True)),
)

ad_link_clicks = Table(
    "ad_link_clicks",
    _META,
    Column("id", Integer, primary_key=True),
    Column("ad_link_id", Integer, nullable=False),
    Column("user_id", Integer),
    Column("user_telegram_id", BigInteger, nullable=False),
    Column("bonus_issued", Boolean, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
)

user_password_legacy = Table(
    "user_password_legacy",
    _META,
    Column("user_id", Integer, primary_key=True),
    Column("password_hash", String(512), nullable=False),
)


async def _read(connection: AsyncConnection, table: str) -> list[dict[str, Any]]:
    result = await connection.execute(text(f"SELECT * FROM legacy.{table} ORDER BY id"))
    return [dict(row) for row in result.mappings()]


async def _insert(
    connection: AsyncConnection, table: Table, rows: Sequence[Mapping[str, Any]]
) -> None:
    batches: dict[frozenset[str], list[Mapping[str, Any]]] = {}
    for row in rows:
        batches.setdefault(frozenset(row), []).append(row)
    for batch in batches.values():
        await connection.execute(insert(table), batch)


def _kept(
    rows: Sequence[Mapping[str, Any]], table: str, predicate: Any, report: MigrationReport
) -> list[dict[str, Any]]:
    kept = []
    for row in rows:
        if predicate(row):
            kept.append(dict(row))
        else:
            report.skip(table, str(row["id"]), "parent row not migrated")
    return kept


async def transfer_fork_sidecars(
    connection: AsyncConnection,
    *,
    user_ids: set[int],
    transaction_ids: set[int],
    ad_link_ids: set[int],
    report: MigrationReport,
) -> None:
    # telegram_id -> users.id, including the fork's web pseudo-ids (-user.id)
    tg_map: dict[int, int] = {}
    for user in await _read(connection, "users"):
        if user["telegram_id"] is not None:
            tg_map[int(user["telegram_id"])] = int(user["id"])

    legacy_partners = await _read(connection, "partners")
    partner_rows = _kept(
        legacy_partners, "partners", lambda r: int(r["user_id"]) in user_ids, report
    )
    partner_ids = {int(r["id"]) for r in partner_rows}
    await _insert(connection, partners, partner_rows)
    report.count("partners", len(legacy_partners), len(partner_rows))

    legacy_payouts = await _read(connection, "partner_payouts")
    payout_rows = _kept(
        legacy_payouts, "partner_payouts", lambda r: int(r["partner_id"]) in partner_ids, report
    )
    for row in payout_rows:
        if row["created_by"] is not None and int(row["created_by"]) not in user_ids:
            row["created_by"] = None
    payout_ids = {int(r["id"]) for r in payout_rows}
    await _insert(connection, partner_payouts, payout_rows)
    report.count("partner_payouts", len(legacy_payouts), len(payout_rows))

    legacy_earnings = await _read(connection, "partner_earnings")
    earning_rows = _kept(
        legacy_earnings,
        "partner_earnings",
        lambda r: int(r["partner_id"]) in partner_ids
        and int(r["transaction_id"]) in transaction_ids,
        report,
    )
    for row in earning_rows:
        if row["referred_user_id"] is not None and int(row["referred_user_id"]) not in user_ids:
            row["referred_user_id"] = None
        if row["payout_id"] is not None and int(row["payout_id"]) not in payout_ids:
            row["payout_id"] = None
    await _insert(connection, partner_earnings, earning_rows)
    report.count("partner_earnings", len(legacy_earnings), len(earning_rows))

    legacy_quota = await _read(connection, "user_node_quota")
    quota_rows: list[dict[str, Any]] = []
    for row in legacy_quota:
        user_id = tg_map.get(int(row["user_telegram_id"]))
        if user_id is None or user_id not in user_ids:
            report.skip(
                "user_node_quota", str(row["id"]), f"telegram_id {row['user_telegram_id']} unmapped"
            )
            continue
        item = {k: v for k, v in row.items() if k != "user_telegram_id"}
        item["user_id"] = user_id
        quota_rows.append(item)
    await _insert(connection, user_node_quota, quota_rows)
    report.count("user_node_quota", len(legacy_quota), len(quota_rows))

    legacy_links = await _read(connection, "ad_links")
    extra_rows: list[dict[str, Any]] = []
    for row in legacy_links:
        if int(row["id"]) not in ad_link_ids:
            continue
        owner = row.get("owner_user_id")
        extra_rows.append(
            {
                "ad_link_id": int(row["id"]),
                "bonus_points": int(row.get("bonus_points") or 0),
                "bonus_days": int(row.get("bonus_days") or 0),
                "bonus_discount_pct": int(row.get("bonus_discount_pct") or 0),
                "bonus_discount_once_pct": int(row.get("bonus_discount_once_pct") or 0),
                "clicks_count": int(row.get("clicks_count") or 0),
                "promo_text": row.get("promo_text"),
                "promo_photo_id": row.get("promo_photo_id"),
                "promo_media_type": (
                    str(row["promo_media_type"]) if row.get("promo_media_type") else None
                ),
                "promo_format": str(row["promo_format"]) if row.get("promo_format") else None,
                "promo_buttons": row.get("promo_buttons") or [],
                "owner_user_id": (
                    int(owner) if owner is not None and int(owner) in user_ids else None
                ),
            }
        )
    await _insert(connection, ad_link_extras, extra_rows)
    report.count("ad_link_extras", len(ad_link_ids), len(extra_rows))

    legacy_users = await _read(connection, "users")
    user_extra_rows = [
        {
            "user_id": int(row["id"]),
            "paid_referrals_count": int(row.get("paid_referrals_count") or 0),
            "purchase_discount_expires_at": row.get("purchase_discount_expires_at"),
        }
        for row in legacy_users
        if int(row["id"]) in user_ids
    ]
    await _insert(connection, user_extras, user_extra_rows)
    report.count("user_extras", len(user_extra_rows), len(user_extra_rows))

    legacy_clicks = await _read(connection, "ad_link_users")
    click_rows: list[dict[str, Any]] = []
    for row in legacy_clicks:
        if int(row["ad_link_id"]) not in ad_link_ids:
            report.skip("ad_link_clicks", str(row["id"]), "ad link not migrated")
            continue
        tg = int(row["user_telegram_id"])
        click_rows.append(
            {
                "id": int(row["id"]),
                "ad_link_id": int(row["ad_link_id"]),
                "user_id": tg_map.get(tg) if tg_map.get(tg) in user_ids else None,
                "user_telegram_id": tg,
                "bonus_issued": bool(row.get("bonus_issued")),
                "created_at": row["created_at"],
            }
        )
    await _insert(connection, ad_link_clicks, click_rows)
    report.count("ad_link_clicks", len(legacy_clicks), len(click_rows))

    # fork cabinet password hashes, verbatim, for the ported dual-format verifier
    password_rows = [
        {"user_id": int(row["id"]), "password_hash": row["password_hash"]}
        for row in legacy_users
        if int(row["id"]) in user_ids and row.get("password_hash")
    ]
    await _insert(connection, user_password_legacy, password_rows)
    report.count("user_password_legacy", len(password_rows), len(password_rows))

    # owed ad bonuses: clicks registered but the bonus never issued
    owed = sum(
        1
        for row in legacy_clicks
        if not row.get("bonus_issued") and int(row["ad_link_id"]) in ad_link_ids
    )
    if owed:
        report.notes.append(
            f"ad_link_clicks: {owed} clicks with an unissued link bonus — owed on activation"
        )
