from typing import Any

from aiogram_dialog import DialogManager
from dishka import FromDishka
from dishka.integrations.aiogram_dialog import inject
from fluentogram import TranslatorHub

from app.core.constants import USER_KEY
from app.core.enums import AddOnType
from app.core.utils.time import datetime_now
from app.modules.plans.addon_repository import AddOnRepository
from app.modules.subscriptions.repository import SubscriptionRepository
from app.modules.transactions import ListPaymentMethodsUseCase
from app.modules.transactions.dto import ListPaymentMethodsDto
from app.modules.users import UserDto
from app.telegram.dialogs.rendering import label_with_icon, render_window_text
from app.telegram.i18n import get_translator


@inject
async def addon_getter(
    dialog_manager: DialogManager,
    i18n: FromDishka[TranslatorHub],
    subscription_repository: FromDishka[SubscriptionRepository],
    addon_repository: FromDishka[AddOnRepository],
    list_payment_methods: FromDishka[ListPaymentMethodsUseCase],
    **kwargs: Any,
) -> dict[str, Any]:
    user: UserDto = dialog_manager.middleware_data[USER_KEY]
    runner = get_translator(i18n, user)
    subs = await subscription_repository.get_active_by_user(user.id)
    sub = next((s for s in subs if not s.is_trial), subs[0] if subs else None)
    addons = [
        a for a in await addon_repository.list_all() if a.type is AddOnType.DEVICES and a.is_active
    ]
    addon = addons[0] if addons else None

    current_limit = getattr(sub, "effective_device_limit", None) if sub else None
    if current_limit is None and sub is not None:
        current_limit = sub.plan_snapshot.device_limit
    current_limit = int(current_limit or 0)
    amount = addon.amount if addon else 0
    new_total = current_limit + amount
    days_left = max(0, (sub.expire_at - datetime_now()).days) if sub else 0
    expire_at = sub.expire_at.strftime("%d.%m.%Y") if sub else "—"

    methods = (
        await list_payment_methods(user, ListPaymentMethodsDto(in_telegram=True))
        if sub is not None and addon is not None
        else []
    )
    price = str(addon.base_price) if addon else "0"
    payment_methods = [
        {
            "gateway_type": m.gateway_type.value,
            "gateway_title": m.name,
            "amount": price,
            "currency": "RUB",
        }
        for m in methods
    ]
    if sub is not None:
        dialog_manager.dialog_data["sub_id"] = sub.id
    if addon is not None:
        dialog_manager.dialog_data["addon_id"] = addon.id
    dialog_manager.dialog_data["new_total"] = new_total
    dialog_manager.dialog_data["amount"] = price
    dialog_manager.dialog_data["currency"] = "RUB"

    state = "ok" if (sub is not None and addon is not None) else ("no_sub" if sub is None else "no_addon")
    window_text = render_window_text(
        runner,
        "msg-device-addon",
        addon_state=state,
        current_limit=current_limit,
        new_total=new_total,
        amount=amount,
        days_left=days_left,
        expire_at=expire_at,
        price=price,
    )
    return {
        "addon_state": state,
        "current_limit": current_limit,
        "new_total": new_total,
        "amount": amount,
        "days_left": days_left,
        "expire_at": expire_at,
        "price": price,
        "payment_methods": payment_methods,
        "can_pay": int(bool(payment_methods)),
        "window_text": window_text,
        "cancel_text": label_with_icon(runner, "btn-device-addon.cancel"),
    }


@inject
async def addon_confirm_getter(
    dialog_manager: DialogManager,
    i18n: FromDishka[TranslatorHub],
    **kwargs: Any,
) -> dict[str, Any]:
    user: UserDto = dialog_manager.middleware_data[USER_KEY]
    runner = get_translator(i18n, user)
    data = dialog_manager.dialog_data
    window_text = render_window_text(
        runner,
        "msg-device-addon-confirm",
        new_total=data.get("new_total", 0),
        amount=data.get("amount", "0"),
        currency=data.get("currency", "RUB"),
    )
    return {
        "new_total": data.get("new_total", 0),
        "amount": data.get("amount", "0"),
        "currency": data.get("currency", "RUB"),
        "url": data.get("payment_url"),
        "window_text": window_text,
        "pay_text": label_with_icon(runner, "btn-device-addon.pay"),
        "cancel_text": label_with_icon(runner, "btn-device-addon.cancel"),
    }