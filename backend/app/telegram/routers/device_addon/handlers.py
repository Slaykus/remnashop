from aiogram.types import CallbackQuery
from aiogram_dialog import DialogManager
from aiogram_dialog.widgets.kbd import Button
from dishka import FromDishka
from dishka.integrations.aiogram_dialog import inject

from app.core.constants import USER_KEY
from app.core.enums import PaymentGatewayType, PurchaseChannel
from app.modules.transactions.usecases import AddonCheckoutUseCase
from app.modules.transactions.dto import AddonCheckoutDto
from app.modules.users import UserDto
from app.telegram.states import DeviceAddon, Subscriptions


@inject
async def on_gateway_select(
    callback: CallbackQuery,
    widget: Button,
    dialog_manager: DialogManager,
    create_addon_checkout: FromDishka[AddonCheckoutUseCase],
) -> None:
    user: UserDto = dialog_manager.middleware_data[USER_KEY]
    data = dialog_manager.dialog_data
    addon_id = data.get("addon_id")
    sub_id = data.get("sub_id")
    if addon_id is None or sub_id is None:
        return
    result = await create_addon_checkout(
        user,
        AddonCheckoutDto(
            addon_id=int(addon_id),
            target_subscription_id=int(sub_id),
            gateway_type=PaymentGatewayType(dialog_manager.item_id),
            channel=PurchaseChannel.BOT,
        ),
    )
    data["payment_url"] = result.confirmation_url
    await dialog_manager.switch_to(DeviceAddon.CONFIRM)


async def on_cancel(
    callback: CallbackQuery, widget: Button, dialog_manager: DialogManager
) -> None:
    await dialog_manager.switch_to(Subscriptions.DEVICES)