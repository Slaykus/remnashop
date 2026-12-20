from typing import Any
from decimal import Decimal

from aiogram_dialog import DialogManager
from dishka import FromDishka
from dishka.integrations.aiogram_dialog import inject
from fluentogram import TranslatorHub

from app.core.constants import USER_KEY
from app.core.utils.time import datetime_now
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
    list_payment_methods: FromDishka[ListPaymentMethodsUseCase],
    **kwargs: Any,
) -> dict[str, Any]:
    from app.modules.subscriptions.device_pricing import MAX_ADDON_DEVICES, one_more_device_price

    user: UserDto = dialog_manager.middleware_data[USER_KEY]
    runner = get_translator(i18n, user)
    subs = await subscription_repository.get_active_by_user(user.id)
    sub = next((s for s in subs if not s.is_trial), subs[0] if subs else None)

    current_limit = sub.effective_device_limit if sub else 0
    new_total = current_limit + 1
    days_left = max(0, (sub.expire_at - datetime_now()).days) if sub else 0
    amount = (
        one_more_device_price(current_limit, sub.plan_snapshot.duration_days, days_left)
        if sub
        else Decimal(0)
    )
    methods = (
        await list_payment_methods(user, ListPaymentMethodsDto(in_telegram=True))
        if sub is not None and current_limit > 0 and days_left > 0
        else []
    )
    payment_methods = [
        {
            "gateway_type": m.gateway_type.value,
            "gateway_title": m.name,
            "amount": str(amount),
            "currency": "RUB",
        }
        for m in methods
    ]
    if sub is not None:
        dialog_manager.dialog_data["sub_id"] = sub.id
    dialog_manager.dialog_data["new_total"] = new_total
    dialog_manager.dialog_data["amount"] = str(amount)
    dialog_manager.dialog_data["currency"] = "RUB"

    if sub is None:
        state = "no_sub"
    elif current_limit <= 0:
        state = "unlimited"
    elif new_total > MAX_ADDON_DEVICES:
        state = "ceiling"
    elif days_left <= 0 or amount <= 0:
        state = "nothing_to_pay"
    elif not payment_methods:
        state = "no_methods"
    else:
        state = "ok"
    window_text = render_window_text(
        runner,
        "msg-device-addon",
        addon_state=state,
        current_limit=current_limit,
        new_total=new_total,
        amount=str(amount),
        days_left=days_left,
        expire_at=sub.expire_at.strftime("%d.%m.%Y") if sub else "—",
        price=str(amount),
    )
    return {
        "addon_state": state,
        "current_limit": current_limit,
        "new_total": new_total,
        "amount": str(amount),
        "days_left": days_left,
        "expire_at": sub.expire_at.strftime("%d.%m.%Y") if sub else "—",
        "price": str(amount),
        "payment_methods": payment_methods,
        "can_pay": int(state == "ok"),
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