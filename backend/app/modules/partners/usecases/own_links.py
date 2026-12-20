"""Partner self-service advertising links (cabinet sessions): create + list own with funnel stats."""

import secrets
import string
from dataclasses import dataclass
from typing import Optional

from loguru import logger

from app.core.actor import Actor
from app.core.db.uow import UnitOfWork
from app.core.error_codes import ErrorCode
from app.core.exceptions import NotFoundError, ValidationError
from app.core.security.permissions import Permission
from app.core.usecase import UseCase
from app.modules.advertising.dto import AdLinkDto, CreateAdLinkDto
from app.modules.advertising.repository import AdLinkRepository
from app.modules.partners.repository import PartnerRepository
from app.modules.transactions import TransactionRepository
from app.modules.users import UserRepository

_CODE_ALPHABET = string.ascii_letters + string.digits
_CODE_LENGTH = 12


@dataclass(frozen=True, kw_only=True)
class CreateOwnLinkDto:
    name: str


@dataclass(frozen=True, kw_only=True)
class OwnLinkDto:
    link: AdLinkDto
    signups: int
    trials: int
    paid: int


class CreateOwnPartnerLinkUseCase(UseCase[CreateOwnLinkDto, AdLinkDto]):
    required_permission = Permission.PUBLIC

    def __init__(
        self,
        partner_repository: PartnerRepository,
        ad_link_repository: AdLinkRepository,
        uow: UnitOfWork,
    ) -> None:
        self._partners = partner_repository
        self._links = ad_link_repository
        self._uow = uow

    async def _execute(self, actor: Actor, data: CreateOwnLinkDto) -> AdLinkDto:
        async with self._uow:
            partner = await self._partners.get_by_user_id(actor.id)
            if partner is None:
                raise NotFoundError("Not a partner", code=ErrorCode.PARTNER_NOT_FOUND)
            if not partner.is_active:
                raise ValidationError("Partner program is paused", code=ErrorCode.PARTNER_INACTIVE)
            name = data.name.strip()
            if not name:
                raise ValidationError("Link name is required", code=ErrorCode.PARTNER_LINK_NAME_INVALID)
            while True:
                code = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(_CODE_LENGTH))
                if await self._links.find_by_code(code) is None:
                    break
            link = await self._links.create(
                CreateAdLinkDto(
                    name=name[:255],
                    code=code,
                    created_by=actor.id,
                    owner_user_id=actor.id,
                )
            )
        logger.info(f"{actor.log} Partner {partner.id} created link '{link.code}'")
        return link


class ListOwnPartnerLinksUseCase(UseCase[None, list[OwnLinkDto]]):
    required_permission = Permission.PUBLIC

    def __init__(
        self,
        partner_repository: PartnerRepository,
        ad_link_repository: AdLinkRepository,
        transaction_repository: TransactionRepository,
        user_repository: UserRepository,
        uow: UnitOfWork,
    ) -> None:
        self._partners = partner_repository
        self._links = ad_link_repository
        self._transactions = transaction_repository
        self._users = user_repository
        self._uow = uow

    async def _execute(self, actor: Actor, data: None) -> list[OwnLinkDto]:
        async with self._uow:
            partner = await self._partners.get_by_user_id(actor.id)
            if partner is None:
                raise NotFoundError("Not a partner", code=ErrorCode.PARTNER_NOT_FOUND)
            links = await self._links.list_by_owner(actor.id)
            out: list[OwnLinkDto] = []
            for link in links:
                user_ids = await self._links.list_attributed_user_ids(link.id)
                paid_ids = await self._transactions.list_user_ids_with_paid_order(user_ids, trial=False)
                trials = await self._users.count_trial_spent(user_ids)
                out.append(
                    OwnLinkDto(
                        link=link,
                        signups=len(user_ids),
                        trials=trials,
                        paid=len(paid_ids),
                    )
                )
        return out