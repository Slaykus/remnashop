"""
Мост между локальным UUID подписки и числовым id юзера панели 3.x.

Панель 3.x больше не знает полных UUID: вызовы по-прежнему передают
user_remna_id, а сервис резолвит его в числовой id — через сохранённый
user_remna_numeric_id или по имени владельца (rs_<tg>, для веб-юзеров
rs_web_<id>). Здесь проверяются резолв, кэш, удаление (204 без тела)
и синхронизация panel_id в подписку.
"""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from remnapy.exceptions import ApiErrorResponse, NotFoundError
from remnapy.models import DropByUserIds
from remnapy.models.webhook import HwidUserDeviceDto

# Побочный эффект импорта: ослабляет модели remnapy под реальные payload'ы.
import src.infrastructure.remnapy_compat  # noqa: F401
from src.application.dto import PlanSnapshotDto, RemnaSubscriptionDto, SubscriptionDto, UserDto
from src.application.services.remnawave import RemnaWebhookService
from src.core.enums import SubscriptionStatus
from src.infrastructure.services.remnawave import RemnawaveImpl

NOW = datetime.now(timezone.utc)


def _not_found() -> NotFoundError:
    return NotFoundError(status_code=404, error=ApiErrorResponse(message="not found"))


def _sub(remna_id, numeric_id=None, user_id=44, tg=700000044):
    return SubscriptionDto(
        id=687,
        user_id=user_id,
        user_remna_id=remna_id,
        user_remna_numeric_id=numeric_id,
        user_telegram_id=tg,
        traffic_limit=0,
        device_limit=5,
        traffic_limit_strategy="NO_RESET",
        expire_at=NOW + timedelta(days=10),
        url="https://example.invalid/sub",
        plan_snapshot=PlanSnapshotDto.test(),
    )


@pytest.fixture(autouse=True)
def _clear_cache():
    RemnawaveImpl._panel_id_cache.clear()
    yield
    RemnawaveImpl._panel_id_cache.clear()


def _impl(*, subscription=None, owner=None, panel_user=None, delete_result=None):
    calls: list = []

    async def get_by_remna_id(remna_id):
        calls.append(("get_by_remna_id", remna_id))
        return subscription

    async def get_by_id(user_id):
        return owner

    async def sub_update(sub):
        calls.append(("sub_update", sub.user_remna_numeric_id))
        return sub

    async def get_by_username(username):
        calls.append(("get_by_username", username))
        if panel_user is None:
            raise _not_found()
        return panel_user

    async def delete_user(user_id):
        calls.append(("delete_user", user_id))
        if delete_result is not None:
            raise delete_result
        return None  # панель 3.x отвечает 204 без тела

    impl = RemnawaveImpl.__new__(RemnawaveImpl)
    impl.sdk = SimpleNamespace(
        users=SimpleNamespace(get_user_by_username=get_by_username, delete_user=delete_user)
    )
    impl.subscription_dao = SimpleNamespace(get_by_remna_id=get_by_remna_id, update=sub_update)
    impl.user_dao = SimpleNamespace(get_by_id=get_by_id)
    return impl, calls


async def test_resolve_uses_stored_numeric_id_without_panel_call() -> None:
    remna_id = uuid4()
    impl, calls = _impl(subscription=_sub(remna_id, numeric_id=9001))

    assert await impl._resolve_panel_id(remna_id) == 9001
    assert calls == [("get_by_remna_id", remna_id)]
    # Второй резолв идёт из кэша — даже без похода в базу.
    assert await impl._resolve_panel_id(remna_id) == 9001
    assert len(calls) == 1


async def test_resolve_falls_back_to_username_and_backfills_subscription() -> None:
    remna_id = uuid4()
    sub = _sub(remna_id, numeric_id=None)
    owner = UserDto(id=44, telegram_id=700000044, name="client")
    impl, calls = _impl(
        subscription=sub, owner=owner, panel_user=SimpleNamespace(id=9001)
    )

    assert await impl._resolve_panel_id(remna_id) == 9001
    assert ("get_by_username", "rs_700000044") in calls
    # Найденный id сохранён в подписку — следующий резолв не пойдёт в панель.
    assert sub.user_remna_numeric_id == 9001
    assert ("sub_update", 9001) in calls


async def test_resolve_web_user_uses_rs_web_name() -> None:
    remna_id = uuid4()
    sub = _sub(remna_id, numeric_id=None, tg=-38)
    # Веб-юзер: telegram_id псевдоотрицательный, имя rs_web_<local_id>.
    owner = UserDto(id=38, telegram_id=None, name="web client")
    impl, calls = _impl(
        subscription=sub, owner=owner, panel_user=SimpleNamespace(id=9002)
    )

    assert await impl._resolve_panel_id(remna_id) == 9002
    assert ("get_by_username", "rs_web_38") in calls


async def test_resolve_without_subscription_raises_not_found() -> None:
    impl, _ = _impl(subscription=None)
    with pytest.raises(NotFoundError):
        await impl._resolve_panel_id(uuid4())


async def test_delete_user_treats_204_as_success_and_evicts_cache() -> None:
    remna_id = uuid4()
    impl, calls = _impl(subscription=_sub(remna_id, numeric_id=9001))

    assert await impl.delete_user(remna_id) is True
    assert ("delete_user", 9001) in calls
    assert remna_id not in RemnawaveImpl._panel_id_cache


async def test_delete_user_returns_false_when_missing() -> None:
    remna_id = uuid4()
    impl, _ = _impl(subscription=_sub(remna_id, numeric_id=9001), delete_result=_not_found())
    assert await impl.delete_user(remna_id) is False


async def test_get_user_by_uuid_returns_none_when_missing() -> None:
    remna_id = uuid4()
    impl, _ = _impl(subscription=None)
    assert await impl.get_user_by_uuid(remna_id) is None


def test_apply_sync_maps_panel_id_to_numeric_id_and_keeps_local_uuid() -> None:
    remna_id = uuid4()
    target = _sub(remna_id, numeric_id=None)
    source = RemnaSubscriptionDto(
        panel_id=9001,
        short_uuid="sub9001key",
        status=SubscriptionStatus.ACTIVE,
        expire_at=target.expire_at,
        url=target.url,
        traffic_limit=target.traffic_limit,
        device_limit=target.device_limit,
        traffic_limit_strategy=target.traffic_limit_strategy,
    )

    impl = RemnawaveImpl.__new__(RemnawaveImpl)
    result = impl.apply_sync(target, source)

    assert result.user_remna_numeric_id == 9001
    assert result.user_remna_id == remna_id  # локальный ключ не трогаем


def test_create_request_has_no_uuid_and_derives_short_uuid_from_local_id() -> None:
    remna_id = uuid4()
    sub = _sub(remna_id, numeric_id=9001)
    user = UserDto(id=44, telegram_id=700000044, name="client")

    impl = RemnawaveImpl.__new__(RemnawaveImpl)
    request = impl._build_create_request(user, None, sub)

    assert not hasattr(request, "uuid")
    assert request.short_uuid == remna_id.hex
    assert request.username == "rs_700000044"


async def test_drop_connections_targets_resolved_numeric_id() -> None:
    remna_id = uuid4()
    impl, _ = _impl(subscription=_sub(remna_id, numeric_id=9001))
    dropped: list = []

    async def drop(body):
        dropped.append(body)

    impl.sdk.connections = SimpleNamespace(drop_connections=drop)

    await impl.drop_connections(remna_id)

    [body] = dropped
    assert isinstance(body.drop_by, DropByUserIds)
    assert body.drop_by.user_ids == [9001]


async def test_webhook_finds_user_by_numeric_id_then_telegram_fallback() -> None:
    remna_id = uuid4()
    sub = _sub(remna_id, numeric_id=9001)
    owner = UserDto(id=44, telegram_id=700000044, name="client")

    async def by_numeric(panel_id):
        return sub if panel_id == 9001 else None

    async def by_id(user_id):
        return owner if user_id == 44 else None

    async def by_tg(tg):
        return owner if tg == 700000044 else None

    service = RemnaWebhookService.__new__(RemnaWebhookService)
    service.subscription_dao = SimpleNamespace(get_by_remna_numeric_id=by_numeric)
    service.user_dao = SimpleNamespace(get_by_id=by_id, get_by_telegram_id=by_tg)

    panel_user = SimpleNamespace(id=9001, telegram_id=None, username="rs_700000044")
    assert await service._find_local_user(panel_user) is owner

    # Подписка ещё не знает свой panel id — фолбэк по telegram_id.
    panel_user = SimpleNamespace(id=9999, telegram_id=700000044, username="rs_700000044")
    assert await service._find_local_user(panel_user) is owner


def test_compat_makes_hwid_event_user_id_optional() -> None:
    device = HwidUserDeviceDto(
        hwid="abc",
        platform=None,
        os_version=None,
        device_model=None,
        user_agent=None,
        request_ip=None,
        created_at=NOW,
        updated_at=NOW,
    )
    assert device.user_id is None
