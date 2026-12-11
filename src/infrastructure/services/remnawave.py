import asyncio
from dataclasses import fields, is_dataclass
from datetime import timedelta
from typing import Optional, Union
from uuid import UUID

import httpx
from loguru import logger
from packaging.version import Version
from remnapy import RemnawaveSDK
from remnapy.exceptions import (
    ApiErrorResponse,
    AuthenticationError,
    ConflictError,
    NotFoundError,
)
from remnapy.models import (
    CreateUserRequestDto,
    DeleteUserAllHwidDeviceRequestDto,
    DeleteUserHwidDeviceRequestDto,
    DropByUserIds,
    DropConnectionsRequestDto,
    GetMetadataResponseDto,
    TargetAllNodes,
    UpdateUserRequestDto,
    UserResponseDto,
)
from remnapy.models.hwid import HwidDeviceDto

from src.application.common import Remnawave
from src.application.common.dao import SubscriptionDao, UserDao
from src.application.common.remnawave import T
from src.application.dto import (
    PlanSnapshotDto,
    RemnaSubscriptionDto,
    SquadInfoDto,
    SubscriptionDto,
    UserDto,
)
from src.core.constants import REMNASHOP_PREFIX, REMNAWAVE_MIN_VERSION
from src.core.enums import SubscriptionStatus
from src.core.utils.converters import days_to_datetime, gb_to_bytes
from src.core.utils.time import datetime_now


class RemnawaveImpl(Remnawave):
    # Панель 3.x ищет юзеров по числовому id, а вызовы по-прежнему передают
    # локальный UUID подписки (user_remna_id). Кэш моста UUID -> panel id
    # общий на все экземпляры: сам сервис request-scoped из-за инжекта DAO.
    _panel_id_cache: dict[UUID, int] = {}

    def __init__(
        self,
        sdk: RemnawaveSDK,
        subscription_dao: SubscriptionDao,
        user_dao: UserDao,
    ) -> None:
        self.sdk = sdk
        self.subscription_dao = subscription_dao
        self.user_dao = user_dao

    async def try_connection(self) -> Version:
        for attempt in range(1, 4):
            try:
                metadata = await self.sdk.system.get_metadata()
                break
            except AuthenticationError as e:
                logger.error(f"Authentication failed when connecting to Remnawave panel: '{e}'")
                raise
            except Exception as e:
                if attempt < 3:
                    logger.warning(
                        f"Failed to connect to Remnawave panel (attempt {attempt}/3): '{e}', "
                        f"retrying in 5s..."
                    )
                    await asyncio.sleep(5)
                else:
                    logger.error(f"Failed to connect to Remnawave panel after 3 attempts: '{e}'")
                    raise

        if not isinstance(metadata, GetMetadataResponseDto):
            logger.error(f"Invalid response from Remnawave panel: '{metadata}'")
            raise ValueError(f"Invalid response from Remnawave panel: {metadata}")

        panel_version = Version(metadata.version)
        if panel_version < REMNAWAVE_MIN_VERSION:
            logger.error(
                f"Remnawave panel version '{panel_version}' is not compatible. "
                f"Minimum required version: '{REMNAWAVE_MIN_VERSION}'"
            )
            raise ValueError(
                f"Remnawave panel version '{panel_version}' is not compatible. "
                f"Minimum required version: '{REMNAWAVE_MIN_VERSION}'"
            )

        logger.info(f"Successfully connected to Remnawave panel (version: {panel_version})")
        return panel_version

    # Соединение с панелью не установилось — значит, запрос до неё не дошёл,
    # и повторить его безопасно, в том числе создание пользователя: дубля не
    # будет. Таймаут чтения сюда не входит: там запрос мог успеть примениться.
    #
    # Без повтора одна такая неудача посреди оплаты оставляла деньги
    # списанными, а подписку невыданной: 25.10 панель не ответила на продление
    # Family, клиент увидел ошибку и пошёл в поддержку, хотя соседние запросы к
    # панели проходили.
    _CONNECT_RETRY_DELAYS: tuple[float, ...] = (2.0, 5.0)

    async def _with_connect_retry(self, what: str, call):  # type: ignore[no-untyped-def]
        attempts = len(self._CONNECT_RETRY_DELAYS) + 1
        for attempt in range(1, attempts + 1):
            try:
                return await call()
            except (httpx.ConnectError, httpx.ConnectTimeout) as e:
                if attempt == attempts:
                    raise
                delay = self._CONNECT_RETRY_DELAYS[attempt - 1]
                logger.warning(
                    f"Remnawave unreachable on {what} (attempt {attempt}/{attempts}): "
                    f"{e!r}; retrying in {delay}s"
                )
                await asyncio.sleep(delay)

    async def _resolve_panel_id(self, uuid: UUID, *, prefer_username: bool = False) -> int:
        """
        Мост локальный UUID подписки -> числовой id юзера в панели 3.x.

        Порядок: кэш -> сохранённый user_remna_numeric_id -> поиск в панели
        по имени владельца (rs_<telegram_id>, для веб-юзеров rs_web_<id>).
        Найденный по имени id сохраняем в подписку, чтобы следующий резолв
        не ходил в панель. Если подписки нет вовсе — резолв невозможен.
        """
        if not prefer_username:
            cached = self._panel_id_cache.get(uuid)
            if cached is not None:
                return cached

        subscription = await self.subscription_dao.get_by_remna_id(uuid)

        if subscription and subscription.user_remna_numeric_id and not prefer_username:
            self._panel_id_cache[uuid] = subscription.user_remna_numeric_id
            return subscription.user_remna_numeric_id

        username: Optional[str] = None
        if subscription:
            owner = await self.user_dao.get_by_id(subscription.user_id)
            if owner:
                # remna_name учитывает веб-юзеров: rs_web_<local_id>.
                username = owner.remna_name
            elif subscription.user_telegram_id:
                username = f"{REMNASHOP_PREFIX}{subscription.user_telegram_id}"

        if not username:
            raise NotFoundError(
                status_code=404,
                error=ApiErrorResponse(
                    message=f"Cannot resolve panel user id for local UUID '{uuid}'"
                ),
            )

        remna_user = await self.sdk.users.get_user_by_username(username)
        self._panel_id_cache[uuid] = remna_user.id

        if subscription and subscription.user_remna_numeric_id != remna_user.id:
            subscription.user_remna_numeric_id = remna_user.id
            await self.subscription_dao.update(subscription)

        logger.debug(f"Resolved panel id '{remna_user.id}' for local UUID '{uuid}'")
        return remna_user.id

    async def _fetch_user(self, uuid: UUID) -> UserResponseDto:
        """Достаёт юзера панели по локальному UUID; переживает устаревший кэш."""
        panel_id = await self._resolve_panel_id(uuid)
        try:
            return await self.sdk.users.get_user_by_id(panel_id)
        except NotFoundError:
            # Кэш или сохранённый id могли устареть (аккаунт пересоздан).
            self._panel_id_cache.pop(uuid, None)
            fresh_id = await self._resolve_panel_id(uuid, prefer_username=True)
            if fresh_id == panel_id:
                raise
            return await self.sdk.users.get_user_by_id(fresh_id)

    async def create_user(
        self,
        user: UserDto,
        plan: Optional[PlanSnapshotDto] = None,
        subscription: Optional[SubscriptionDto] = None,
    ) -> UserResponseDto:
        request_dto = self._build_create_request(user, plan, subscription)

        try:
            remna_user = await self._with_connect_retry(
                "create_user", lambda: self.sdk.users.create_user(request_dto)
            )
            logger.info(
                f"RemnaUser '{remna_user.username}' created successfully. "
                f"Panel id: '{remna_user.id}', short_uuid: '{remna_user.short_uuid}', "
                f"telegram_id: '{remna_user.telegram_id}'"
            )
            if subscription:
                self._panel_id_cache[subscription.user_remna_id] = remna_user.id
            return remna_user
        except ConflictError:
            logger.warning(
                f"RemnaUser '{request_dto.username}' already exists in panel"
            )
            raise

    async def update_user(
        self,
        user: UserDto,
        uuid: UUID,
        plan: Optional[PlanSnapshotDto] = None,
        subscription: Optional[SubscriptionDto] = None,
        reset_traffic: bool = False,
    ) -> UserResponseDto:
        panel_id = await self._resolve_panel_id(uuid)
        request_dto = self._build_update_request(user, panel_id, plan, subscription)

        try:
            remna_user = await self._with_connect_retry(
                "update_user", lambda: self.sdk.users.update_user(request_dto)
            )
            logger.info(
                f"RemnaUser '{remna_user.username}' updated successfully. "
                f"Panel id: '{remna_user.id}', telegram_id: '{remna_user.telegram_id}'"
            )
        except NotFoundError:
            logger.warning(
                f"RemnaUser '{request_dto.username or request_dto.id}' not found"
            )
            raise

        if reset_traffic:
            await self.reset_traffic(uuid)

        return remna_user

    async def rename_user(self, user: UserDto, uuid: UUID) -> None:
        """
        Привести имя и telegram_id аккаунта в панели к текущему владельцу.

        Нужно после слияния: аккаунт заводился под псевдо-id сайта и остаётся
        с именем вида rs_-38, по которому его уже не найти. Трогаем только имя
        и telegram_id — срок, сквады и лимиты берутся из подписки и меняться
        здесь не должны.
        """
        panel_id = await self._resolve_panel_id(uuid)
        await self.sdk.users.update_user(
            UpdateUserRequestDto(
                id=panel_id,
                username=user.remna_name,
                telegram_id=user.telegram_id,
            )
        )
        logger.info(f"RemnaUser '{uuid}' renamed to '{user.remna_name}'")

    async def enable_user(self, uuid: UUID) -> None:
        try:
            panel_id = await self._resolve_panel_id(uuid)
            await self.sdk.users.enable_user(panel_id)
            logger.info(f"RemnaUser '{uuid}' enabled successfully")
        except NotFoundError:
            logger.debug(f"RemnaUser '{uuid}' not found in panel")
            raise

    async def disable_user(self, uuid: UUID) -> None:
        try:
            panel_id = await self._resolve_panel_id(uuid)
            await self.sdk.users.disable_user(panel_id)
            logger.info(f"RemnaUser '{uuid}' disabled successfully")
        except NotFoundError:
            logger.debug(f"RemnaUser '{uuid}' not found in panel")
            raise

    async def delete_user(self, uuid: UUID) -> bool:
        try:
            panel_id = await self._resolve_panel_id(uuid)
        except NotFoundError:
            logger.debug(f"RemnaUser '{uuid}' not found in panel")
            return False

        try:
            # Панель 3.x отвечает 204 без тела — успех это отсутствие ошибки.
            await self.sdk.users.delete_user(panel_id)
        except NotFoundError:
            logger.debug(f"RemnaUser '{uuid}' not found in panel")
            return False

        self._panel_id_cache.pop(uuid, None)
        logger.info(f"RemnaUser '{uuid}' deleted successfully")
        return True

    async def delete_user_by_panel_id(self, panel_id: int) -> bool:
        """Удаление по числовому id панели — когда локальной подписки нет."""
        try:
            await self.sdk.users.delete_user(panel_id)
        except NotFoundError:
            logger.debug(f"RemnaUser with panel id '{panel_id}' not found in panel")
            return False

        logger.info(f"RemnaUser with panel id '{panel_id}' deleted successfully")
        return True

    async def get_user_by_uuid(self, uuid: UUID) -> Optional[UserResponseDto]:
        try:
            remna_user = await self._fetch_user(uuid)
            logger.info(f"Fetched RemnaUser '{uuid}' from panel")
            return remna_user
        except NotFoundError:
            logger.debug(f"RemnaUser '{uuid}' not found in panel")
            return None

    async def get_users_by_telegram_id(self, telegram_id: int) -> list[UserResponseDto]:
        users = await self._collect_users_stream(telegram_id=str(telegram_id))
        logger.debug(f"Fetched {len(users)} RemnaUsers for telegram_id '{telegram_id}'")
        return users

    async def get_all_users(self, limit: int, offset: int) -> list[UserResponseDto]:
        response = await self.sdk.users.get_all_users(start=offset, size=limit)
        logger.debug(f"Fetched {len(response.users)} RemnaUsers (limit={limit}, offset={offset})")
        return response.users

    async def get_users_by_email(self, email: str) -> list[UserResponseDto]:
        users = await self._collect_users_stream(email=email)
        logger.debug(f"Fetched {len(users)} RemnaUsers for email '{email}'")
        return users

    async def _collect_users_stream(
        self,
        telegram_id: Optional[str] = None,
        email: Optional[str] = None,
    ) -> list[UserResponseDto]:
        # get_users_stream — курсорная пагинация; у юзера обычно 1-2 аккаунта,
        # но добираем страницы до конца, чтобы не потерять совпадения.
        users: list[UserResponseDto] = []
        cursor: Optional[int] = None
        while True:
            response = await self.sdk.users.get_users_stream(
                telegram_id=telegram_id,
                email=email,
                cursor=cursor,
            )
            users.extend(response.users)
            if not response.has_more or not response.next_cursor:
                return users
            cursor = int(response.next_cursor)

    async def get_devices(self, user_uuid: UUID) -> list[HwidDeviceDto]:
        panel_id = await self._resolve_panel_id(user_uuid)
        response = await self.sdk.hwid.get_hwid_user(panel_id)
        logger.debug(f"Fetched {response.total} devices for RemnaUser '{user_uuid}'")
        return response.devices if response.total else []

    async def delete_device(self, user_uuid: UUID, hwid_uuid: str) -> Optional[int]:
        try:
            panel_id = await self._resolve_panel_id(user_uuid)
            response = await self.sdk.hwid.delete_hwid_to_user(
                DeleteUserHwidDeviceRequestDto(user_id=panel_id, hwid=hwid_uuid)
            )
            logger.info(
                f"Deleted HWID device '{hwid_uuid}' for RemnaUser '{user_uuid}'. "
                f"Total devices now: {response.total}"
            )
        except NotFoundError:
            logger.debug(f"RemnaUser '{user_uuid}' not found in panel")
            return None

        return int(response.total)

    async def delete_all_devices(self, user_uuid: UUID) -> None:
        try:
            panel_id = await self._resolve_panel_id(user_uuid)
            result = await self.sdk.hwid.delete_all_hwid_user(
                DeleteUserAllHwidDeviceRequestDto(user_id=panel_id)
            )
        except NotFoundError:
            logger.debug(f"RemnaUser '{user_uuid}' not found in panel")
            return
        logger.info(f"Deleted all HWID devices ({result.total}) for RemnaUser '{user_uuid}'")

    async def drop_connections(self, user_uuid: UUID) -> None:
        try:
            panel_id = await self._resolve_panel_id(user_uuid)
            await self.sdk.connections.drop_connections(
                body=DropConnectionsRequestDto(
                    drop_by=DropByUserIds(user_ids=[panel_id]),
                    target_nodes=TargetAllNodes(),
                )
            )
            logger.info(f"Dropped connections for RemnaUser '{user_uuid}'")
        except Exception as e:
            logger.warning(f"Failed to drop connections for RemnaUser '{user_uuid}': {e}")

    async def reset_traffic(self, uuid: UUID) -> Optional[UserResponseDto]:
        try:
            panel_id = await self._resolve_panel_id(uuid)
            remna_user = await self.sdk.users.reset_user_traffic(panel_id)
            logger.info(f"Traffic for RemnaUser '{remna_user.username}' reset successfully")
            return remna_user
        except NotFoundError:
            logger.debug(f"RemnaUser '{uuid}' not found in panel")
            return None

    async def revoke_subscription(self, uuid: UUID) -> None:
        try:
            panel_id = await self._resolve_panel_id(uuid)
            await self.sdk.users.revoke_user_subscription(panel_id)
            logger.info(f"Subscription for RemnaUser '{uuid}' revoked successfully")
        except NotFoundError:
            logger.debug(f"RemnaUser '{uuid}' not found in panel")

    async def get_squads_available(self) -> bool:
        result = await self.sdk.internal_squads.get_internal_squads()
        return bool(result.internal_squads)

    async def get_internal_squads(self) -> list[SquadInfoDto]:
        result = await self.sdk.internal_squads.get_internal_squads()
        return [SquadInfoDto(uuid=s.uuid, name=s.name) for s in result.internal_squads]

    async def get_external_squads(self) -> list[SquadInfoDto]:
        result = await self.sdk.external_squads.get_external_squads()
        return [SquadInfoDto(uuid=s.uuid, name=s.name) for s in result.external_squads]

    async def update_user_squads(
        self,
        uuid: UUID,
        add_squad: Optional[UUID] = None,
        remove_squad: Optional[UUID] = None,
    ) -> None:
        remna_user = await self.get_user_by_uuid(uuid)
        if not remna_user:
            logger.warning(f"RemnaUser '{uuid}' not found, cannot update squads")
            return

        squads: list[UUID] = [s.uuid for s in (remna_user.active_internal_squads or [])]

        if add_squad and add_squad not in squads:
            squads.append(add_squad)
        if remove_squad and remove_squad in squads:
            squads.remove(remove_squad)

        await self.sdk.users.update_user(
            UpdateUserRequestDto(
                id=remna_user.id,
                telegram_id=remna_user.telegram_id,
                expire_at=remna_user.expire_at,
                status=remna_user.status,
                traffic_limit_strategy=remna_user.traffic_limit_strategy,
                traffic_limit_bytes=int(remna_user.traffic_limit_bytes),
                hwid_device_limit=remna_user.hwid_device_limit,
                description=remna_user.description,
                tag=remna_user.tag,
                active_internal_squads=squads,
                external_squad_uuid=remna_user.external_squad_uuid,
            )
        )
        action = "added" if add_squad else "removed"
        squad_id = add_squad or remove_squad
        logger.info(f"Squad '{squad_id}' {action} for RemnaUser '{uuid}'")

    def apply_sync(self, target: T, source: Union[SubscriptionDto, RemnaSubscriptionDto]) -> T:
        if not is_dataclass(target) or not is_dataclass(source):
            raise TypeError("Both target and source must be dataclasses")

        target_fields = {f.name for f in fields(target)}
        source_fields = {f.name for f in fields(source)}

        # В панели 3.x полного UUID нет: числовой id панели приезжает как
        # panel_id и ложится в user_remna_numeric_id. Локальный user_remna_id
        # не трогаем — он стабильный ключ подписки.
        field_map = {"user_remna_numeric_id": "panel_id"}

        for target_field, source_field in field_map.items():
            if target_field in target_fields and source_field in source_fields:
                old_value = getattr(target, target_field)
                new_value = getattr(source, source_field)

                if old_value != new_value:
                    logger.debug(
                        f"Field '{target_field}' changed from '{old_value}' to '{new_value}'"
                    )
                    setattr(target, target_field, new_value)

        common_fields = target_fields & source_fields

        for field_name in common_fields:
            old_value = getattr(target, field_name)
            new_value = getattr(source, field_name)

            if old_value != new_value:
                logger.debug(f"Field '{field_name}' changed from '{old_value}' to '{new_value}'")
                setattr(target, field_name, new_value)

        return target

    def _build_create_request(
        self,
        user: UserDto,
        plan: Optional[PlanSnapshotDto],
        subscription: Optional[SubscriptionDto],
    ) -> CreateUserRequestDto:
        if subscription:
            # Пересоздание существующей подписки: short_uuid выводим из
            # локального UUID, чтобы ссылка не зависела от генерации панели.
            return CreateUserRequestDto(
                short_uuid=subscription.user_remna_id.hex,
                username=user.remna_name,
                telegram_id=user.telegram_id,
                expire_at=subscription.expire_at,
                traffic_limit_strategy=subscription.traffic_limit_strategy,
                traffic_limit_bytes=gb_to_bytes(subscription.traffic_limit),
                hwid_device_limit=subscription.device_limit,
                description=user.remna_description,
                email=user.email,
                tag=subscription.tag,
                active_internal_squads=subscription.internal_squads,
                external_squad_uuid=subscription.external_squad,
            )

        if plan:
            return CreateUserRequestDto(
                username=user.remna_name,
                telegram_id=user.telegram_id,
                expire_at=days_to_datetime(plan.duration),
                traffic_limit_strategy=plan.traffic_limit_strategy,
                traffic_limit_bytes=gb_to_bytes(plan.traffic_limit),
                hwid_device_limit=plan.device_limit,
                description=user.remna_description,
                email=user.email,
                tag=plan.tag,
                active_internal_squads=plan.internal_squads,
                external_squad_uuid=plan.external_squad,
            )

        return CreateUserRequestDto(
            username=user.remna_name,
            telegram_id=user.telegram_id,
            expire_at=datetime_now() + timedelta(days=3650),
            description=user.remna_description,
            email=user.email,
        )

    def _build_update_request(
        self,
        user: UserDto,
        panel_id: int,
        plan: Optional[PlanSnapshotDto],
        subscription: Optional[SubscriptionDto],
    ) -> UpdateUserRequestDto:
        if subscription:
            return UpdateUserRequestDto(
                id=panel_id,
                telegram_id=user.telegram_id,
                expire_at=subscription.expire_at,
                status=(
                    SubscriptionStatus.DISABLED
                    if subscription.status == SubscriptionStatus.DISABLED
                    else SubscriptionStatus.ACTIVE
                ),
                traffic_limit_strategy=subscription.traffic_limit_strategy,
                traffic_limit_bytes=gb_to_bytes(subscription.traffic_limit),
                hwid_device_limit=subscription.device_limit,
                description=user.remna_description,
                email=user.email,
                tag=subscription.tag,
                active_internal_squads=subscription.internal_squads,
                external_squad_uuid=subscription.external_squad,
            )

        if plan:
            return UpdateUserRequestDto(
                id=panel_id,
                telegram_id=user.telegram_id,
                expire_at=days_to_datetime(plan.duration),
                status=SubscriptionStatus.ACTIVE,
                traffic_limit_strategy=plan.traffic_limit_strategy,
                traffic_limit_bytes=gb_to_bytes(plan.traffic_limit),
                hwid_device_limit=plan.device_limit,
                description=user.remna_description,
                email=user.email,
                tag=plan.tag,
                active_internal_squads=plan.internal_squads,
                external_squad_uuid=plan.external_squad,
            )

        raise ValueError("Either 'plan' or 'subscription' must be provided")
