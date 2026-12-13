"""Issues the one-time SUBSCRIPTION promocode a paid gift redeems to (fork parity)."""

from datetime import datetime

from loguru import logger

from app.core.enums import PromocodeAvailability, PromocodeRewardType
from app.core.exceptions import ConflictError
from app.modules.promocodes.dto import CreatePromocodeDto
from app.modules.promocodes.usecases.create_promocode import CreatePromocodeUseCase


class GiftPromocodeCreatorAdapter:
    def __init__(self, use_case: CreatePromocodeUseCase) -> None:
        self._use_case = use_case

    async def create_gift(
        self, code: str, plan_id: int, duration_days: int, expires_at: datetime
    ) -> None:
        try:
            await self._use_case.system(
                CreatePromocodeDto(
                    code=code,
                    reward_type=PromocodeRewardType.SUBSCRIPTION,
                    reward_plan_id=plan_id,
                    reward_duration_days=duration_days,
                    availability=PromocodeAvailability.ALL,
                    expires_at=expires_at,
                    max_activations=1,
                    is_reusable=False,
                )
            )
        except ConflictError:
            # a redelivered webhook derives the same code: the gift is already issued
            logger.info(f"Gift promocode '{code}' already issued, skipping")
