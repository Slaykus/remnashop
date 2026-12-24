from datetime import timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy import column, func, insert, select, table, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db.models.partner import Partner, PartnerEarning, PartnerPayout
from app.core.utils.time import datetime_now
from app.modules.partners.dto import (
    CreatePartnerDto,
    PartnerBalanceDto,
    PartnerDto,
    PartnerEarningDto,
    PartnerPayoutDto,
    UpdatePartnerDto,
)

# sidecar tables from migration 1085 (no ORM models): first-touch attribution
_AD_LINK_EXTRAS = table(
    "ad_link_extras",
    column("ad_link_id"),
    column("owner_user_id"),
)
_AD_LINK_CLICKS = table(
    "ad_link_clicks",
    column("ad_link_id"),
    column("user_id"),
    column("created_at"),
)

_CENT = Decimal("0.01")


class PartnerRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    def _partner_dto(self, row: Partner) -> PartnerDto:
        return PartnerDto(
            id=row.id,
            user_id=row.user_id,
            rate_pct=Decimal(row.rate_pct),
            hold_days=row.hold_days,
            min_payout=Decimal(row.min_payout),
            max_bonus_days=row.max_bonus_days,
            is_active=row.is_active,
            payout_details=row.payout_details,
            note=row.note,
            payout_requested_at=row.payout_requested_at,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    def _earning_dto(self, row: PartnerEarning) -> PartnerEarningDto:
        return PartnerEarningDto(
            id=row.id,
            partner_id=row.partner_id,
            transaction_id=row.transaction_id,
            referred_user_id=row.referred_user_id,
            amount=Decimal(row.amount),
            rate_pct=Decimal(row.rate_pct),
            payment_amount=Decimal(row.payment_amount),
            status=row.status,
            available_at=row.available_at,
            created_at=row.created_at,
            paid_at=row.paid_at,
            payout_id=row.payout_id,
        )

    def _payout_dto(self, row: PartnerPayout) -> PartnerPayoutDto:
        return PartnerPayoutDto(
            id=row.id,
            partner_id=row.partner_id,
            amount=Decimal(row.amount),
            note=row.note,
            created_at=row.created_at,
            confirmed_at=row.confirmed_at,
            created_by=row.created_by,
        )

    async def get_by_id(self, partner_id: int) -> Optional[PartnerDto]:
        row = await self.session.get(Partner, partner_id)
        return self._partner_dto(row) if row else None

    async def get_by_user_id(self, user_id: int) -> Optional[PartnerDto]:
        row = (
            await self.session.execute(select(Partner).where(Partner.user_id == user_id))
        ).scalar_one_or_none()
        return self._partner_dto(row) if row else None

    async def get_all(self) -> list[PartnerDto]:
        rows = (await self.session.execute(select(Partner).order_by(Partner.id))).scalars().all()
        return [self._partner_dto(r) for r in rows]

    async def create(self, data: CreatePartnerDto) -> PartnerDto:
        now = datetime_now()
        row = Partner(
            user_id=data.user_id,
            rate_pct=data.rate_pct,
            hold_days=data.hold_days,
            min_payout=data.min_payout,
            max_bonus_days=data.max_bonus_days,
            payout_details=data.payout_details,
            note=data.note,
            created_at=now,
            updated_at=now,
        )
        self.session.add(row)
        await self.session.flush()
        return self._partner_dto(row)

    async def update(self, partner_id: int, data: UpdatePartnerDto) -> Optional[PartnerDto]:
        values = {
            k: v
            for k, v in {
                "rate_pct": data.rate_pct,
                "hold_days": data.hold_days,
                "min_payout": data.min_payout,
                "max_bonus_days": data.max_bonus_days,
                "is_active": data.is_active,
                "payout_details": data.payout_details,
                "note": data.note,
            }.items()
            if v is not None
        }
        if values:
            values["updated_at"] = datetime_now()
            await self.session.execute(
                update(Partner).where(Partner.id == partner_id).values(**values)
            )
        return await self.get_by_id(partner_id)

    async def first_touch_partner(self, user_id: int) -> Optional[Partner]:
        """Earliest partner-link click by this customer; a partner never earns on itself."""
        return (
            await self.session.execute(
                select(Partner)
                .join(_AD_LINK_EXTRAS, _AD_LINK_EXTRAS.c.owner_user_id == Partner.user_id)
                .join(_AD_LINK_CLICKS, _AD_LINK_CLICKS.c.ad_link_id == _AD_LINK_EXTRAS.c.ad_link_id)
                .where(_AD_LINK_CLICKS.c.user_id == user_id)
                .where(Partner.user_id != user_id)
                .order_by(_AD_LINK_CLICKS.c.created_at.asc())
                .limit(1)
            )
        ).scalar_one_or_none()

    async def accrue_for_payment(
        self, transaction_id: int, user_id: int, payment_amount: Decimal
    ) -> Optional[PartnerEarningDto]:
        if payment_amount is None or payment_amount <= 0:
            return None
        partner = await self.first_touch_partner(user_id)
        if partner is None or not partner.is_active:
            return None
        now = datetime_now()
        rate = Decimal(partner.rate_pct)
        amount = (Decimal(payment_amount) * rate / Decimal(100)).quantize(_CENT)
        if amount <= 0:
            return None
        stmt = (
            insert(PartnerEarning)
            .values(
                partner_id=partner.id,
                transaction_id=transaction_id,
                referred_user_id=user_id,
                amount=amount,
                rate_pct=rate,
                payment_amount=Decimal(payment_amount),
                status="pending",
                available_at=now + timedelta(days=partner.hold_days),
                created_at=now,
            )
            .on_conflict_do_nothing(constraint="uq_partner_earnings_transaction")
            .returning(PartnerEarning)
        )
        created = (await self.session.execute(stmt)).scalar_one_or_none()
        return self._earning_dto(created) if created else None

    async def mark_available(self) -> int:
        result = await self.session.execute(
            update(PartnerEarning)
            .where(PartnerEarning.status == "pending", PartnerEarning.available_at <= datetime_now())
            .values(status="available")
        )
        return int(result.rowcount or 0)

    async def cancel_for_transaction(self, transaction_id: int) -> int:
        result = await self.session.execute(
            update(PartnerEarning)
            .where(
                PartnerEarning.transaction_id == transaction_id,
                PartnerEarning.status.in_(("pending", "available")),
            )
            .values(status="canceled")
        )
        return int(result.rowcount or 0)

    async def get_balance(self, partner_id: int) -> PartnerBalanceDto:
        now = datetime_now()
        row = (
            await self.session.execute(
                select(
                    func.coalesce(
                        func.sum(PartnerEarning.amount).filter(
                            PartnerEarning.status == "pending", PartnerEarning.available_at > now
                        ),
                        0,
                    ),
                    func.coalesce(
                        func.sum(PartnerEarning.amount).filter(
                            PartnerEarning.status.in_(("pending", "available")),
                            PartnerEarning.available_at <= now,
                        ),
                        0,
                    ),
                    func.coalesce(
                        func.sum(PartnerEarning.amount).filter(PartnerEarning.status == "paid"), 0
                    ),
                    func.coalesce(
                        func.sum(PartnerEarning.amount).filter(PartnerEarning.status != "canceled"),
                        0,
                    ),
                    func.count(PartnerEarning.id).filter(PartnerEarning.status != "canceled"),
                ).where(PartnerEarning.partner_id == partner_id)
            )
        ).one()
        return PartnerBalanceDto(
            pending=Decimal(row[0]),
            available=Decimal(row[1]),
            paid=Decimal(row[2]),
            total=Decimal(row[3]),
            payments_count=int(row[4]),
        )

    async def get_earnings(self, partner_id: int, limit: int = 50) -> list[PartnerEarningDto]:
        rows = (
            (
                await self.session.execute(
                    select(PartnerEarning)
                    .where(PartnerEarning.partner_id == partner_id)
                    .order_by(PartnerEarning.created_at.desc())
                    .limit(limit)
                )
            )
            .scalars()
            .all()
        )
        return [self._earning_dto(r) for r in rows]

    async def get_payouts(self, partner_id: int, limit: int = 20) -> list[PartnerPayoutDto]:
        rows = (
            (
                await self.session.execute(
                    select(PartnerPayout)
                    .where(PartnerPayout.partner_id == partner_id)
                    .order_by(PartnerPayout.created_at.desc())
                    .limit(limit)
                )
            )
            .scalars()
            .all()
        )
        return [self._payout_dto(r) for r in rows]

    async def request_payout(self, partner_id: int) -> None:
        await self.session.execute(
            update(Partner).where(Partner.id == partner_id).values(payout_requested_at=datetime_now())
        )

    async def create_payout(
        self, partner_id: int, amount: Decimal, note: Optional[str], created_by: Optional[int]
    ) -> PartnerPayoutDto:
        now = datetime_now()
        payout = PartnerPayout(
            partner_id=partner_id, amount=amount, note=note, created_at=now, created_by=created_by
        )
        self.session.add(payout)
        await self.session.flush()
        # mark the available accruals paid, oldest first, up to the payout amount
        rows = (
            (
                await self.session.execute(
                    select(PartnerEarning)
                    .where(
                        PartnerEarning.partner_id == partner_id,
                        PartnerEarning.status == "available",
                    )
                    .order_by(PartnerEarning.created_at.asc())
                )
            )
            .scalars()
            .all()
        )
        remaining = amount
        for row in rows:
            if remaining <= 0:
                break
            row.status = "paid"
            row.paid_at = now
            row.payout_id = payout.id
            remaining -= Decimal(row.amount)
        await self.session.execute(
            update(Partner).where(Partner.id == partner_id).values(payout_requested_at=None)
        )
        await self.session.flush()
        return self._payout_dto(payout)
