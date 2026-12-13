"""Fork reactivation campaign: mail lapsed / trial-unused customers once per step.

Steps grant a one-shot purchase discount on first touch (never lowering a bigger
live one); later reminders quote the live discount and skip if it burned out.
Dedup via user_notification_log. Off / dry-run by default (env), as in the fork.
"""

import os
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Final, Optional

from loguru import logger
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.actor import Actor
from app.core.db.models.subscription import Subscription
from app.core.db.models.user import User
from app.core.db.models.user_extras import UserExtras
from app.core.db.models.user_notification_log import UserNotificationLog
from app.core.db.uow import UnitOfWork
from app.core.enums import SubscriptionStatus
from app.core.usecase import UseCase
from app.core.utils.time import datetime_now
from app.modules.notifications.sources import BotTokenSource
from app.modules.notifications.telegram import send_telegram_text
from app.modules.users import UserRepository

DISCOUNT_DAYS: Final[int] = 3


@dataclass(frozen=True, kw_only=True)
class ReactivationStep:
    kind: str
    segment: str
    day: int
    grant: int = 0
    quotes_discount: bool = False
    text: str = ""


REACTIVATION_STEPS: Final[tuple[ReactivationStep, ...]] = (
    ReactivationStep(
        kind="TRIAL_UNUSED_D2", segment="never", day=2,
        text="Вы ещё не забрали бесплатную пробную неделю. Она ждёт вас в меню — нажмите /start.",
    ),
    ReactivationStep(
        kind="TRIAL_UNUSED_D7", segment="never", day=7,
        text="Бесплатная пробная неделя всё ещё доступна. Заберите её в меню — /start.",
    ),
    ReactivationStep(
        kind="TRIAL_EXPIRED_D3", segment="trial", day=3, grant=20, quotes_discount=True,
        text="Пробный период закончился. Вернитесь со скидкой {discount}% — она действует {days} дня. Оформите подписку в меню.",
    ),
    ReactivationStep(
        kind="TRIAL_EXPIRED_D5", segment="trial", day=5, quotes_discount=True,
        text="Скидка {discount}% заканчивается завтра. Успейте оформить подписку со скидкой.",
    ),
    ReactivationStep(
        kind="PAID_EXPIRED_D3", segment="paid", day=3, grant=30, quotes_discount=True,
        text="Подписка истекла. Продлите со скидкой {discount}% — она действует {days} дня. Если что-то не так, поддержка поможет.",
    ),
    ReactivationStep(
        kind="PAID_EXPIRED_D5", segment="paid", day=5, quotes_discount=True,
        text="Скидка {discount}% на продление заканчивается завтра. Продлите подписку со скидкой.",
    ),
)


def _enabled() -> bool:
    return os.environ.get("REACTIVATION_ENABLED", "").strip().lower() == "true"


def _dry_run() -> bool:
    return os.environ.get("REACTIVATION_DRY_RUN", "true").strip().lower() != "false"


class ReactivationRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def candidates(self) -> list[dict[str, Any]]:
        rows = (
            await self.session.execute(
                select(
                    User.id,
                    User.telegram_id,
                    User.purchase_discount,
                    User.is_trial_available,
                    User.created_at,
                    Subscription.is_trial,
                    Subscription.expire_at,
                    Subscription.status,
                ).outerjoin(
                    Subscription,
                    Subscription.id
                    == (
                        select(Subscription.id)
                        .where(Subscription.user_id == User.id)
                        .order_by(Subscription.id.desc())
                        .limit(1)
                        .scalar_subquery()
                    ),
                )
            )
        ).all()
        now = datetime_now()
        out: list[dict[str, Any]] = []
        for r in rows:
            if r.telegram_id is None:
                continue
            if r.status is None:
                if r.is_trial_available:
                    out.append(
                        {"id": r.id, "segment": "never", "days": (now - r.created_at).days}
                    )
            elif r.status is SubscriptionStatus.EXPIRED:
                seg = "trial" if r.is_trial else "paid"
                out.append({"id": r.id, "segment": seg, "days": (now - r.expire_at).days})
        return out

    async def sent_user_ids(self, kind: str) -> set[int]:
        rows = await self.session.execute(
            select(UserNotificationLog.user_id).where(UserNotificationLog.kind == kind)
        )
        return {int(r[0]) for r in rows}

    async def mark_sent(self, user_id: int, kind: str, details: Optional[dict]) -> bool:
        result = await self.session.execute(
            insert(UserNotificationLog)
            .values(user_id=user_id, kind=kind, details=details, sent_at=datetime_now())
            .on_conflict_do_nothing(constraint="uq_user_notification_log")
            .returning(UserNotificationLog.id)
        )
        return result.scalar_one_or_none() is not None

    async def live_discount(self, user_id: int) -> int:
        row = (
            await self.session.execute(
                select(User.purchase_discount, UserExtras.purchase_discount_expires_at)
                .outerjoin(UserExtras, UserExtras.user_id == User.id)
                .where(User.id == user_id)
            )
        ).one_or_none()
        if row is None:
            return 0
        discount, expires = int(row[0] or 0), row[1]
        if discount <= 0:
            return 0
        if expires is not None and expires <= datetime_now():
            return 0
        return discount

    async def grant(self, user_id: int, discount: int) -> None:
        live = await self.live_discount(user_id)
        new = max(live, discount)
        await self.session.execute(
            update(User).where(User.id == user_id).values(purchase_discount=new)
        )
        await self.session.execute(
            insert(UserExtras)
            .values(
                user_id=user_id,
                purchase_discount_expires_at=datetime_now() + timedelta(days=DISCOUNT_DAYS),
            )
            .on_conflict_do_update(
                index_elements=[UserExtras.user_id],
                set_={
                    "purchase_discount_expires_at": datetime_now()
                    + timedelta(days=DISCOUNT_DAYS)
                },
            )
        )


class SendReactivationNotificationsUseCase(UseCase[None, dict]):
    required_permission = None

    def __init__(
        self,
        reactivation_repository: ReactivationRepository,
        user_repository: UserRepository,
        token_source: BotTokenSource,
        uow: UnitOfWork,
    ) -> None:
        self._repo = reactivation_repository
        self._user_repository = user_repository
        self._token_source = token_source
        self._uow = uow

    async def _execute(self, actor: Actor, data: None) -> dict:
        if not _enabled():
            return {"dry_run": True, "enabled": False}
        dry_run = _dry_run()
        report: dict[str, Any] = {"dry_run": dry_run, "considered": 0, "sent": 0, "planned": {}}
        async with self._uow:
            candidates = await self._repo.candidates()
        report["considered"] = len(candidates)
        token, proxy = await self._token_source.get_bot_token()
        for step in REACTIVATION_STEPS:
            async with self._uow:
                already = await self._repo.sent_user_ids(step.kind)
            matched = [
                c
                for c in candidates
                if c["segment"] == step.segment
                and step.day <= c["days"] <= step.day + 1
                and c["id"] not in already
            ]
            report["planned"][step.kind] = len(matched)
            for row in matched:
                if dry_run:
                    logger.info(f"[Reactivation] DRY RUN: {step.kind} -> user {row['id']}")
                    continue
                async with self._uow:
                    if step.quotes_discount and not step.grant:
                        if await self._repo.live_discount(row["id"]) == 0:
                            await self._repo.mark_sent(
                                row["id"], step.kind, {"skipped": "no_live_discount"}
                            )
                            continue
                    if not await self._repo.mark_sent(
                        row["id"], step.kind, {"grant": step.grant} if step.grant else None
                    ):
                        continue
                    if step.grant:
                        await self._repo.grant(row["id"], step.grant)
                    shown = await self._repo.live_discount(row["id"])
                user = await self._user_repository.find_by_id(row["id"])
                if user is None or user.telegram_id is None or token is None:
                    continue
                text = step.text.format(discount=shown, days=DISCOUNT_DAYS)
                await send_telegram_text(token, proxy, user.telegram_id, text, html=False)
                report["sent"] += 1
                logger.info(f"[Reactivation] Sent {step.kind} to user {row['id']}")
        return report
