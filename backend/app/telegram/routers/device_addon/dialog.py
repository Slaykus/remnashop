from aiogram.enums import ButtonStyle
from aiogram_dialog import Dialog, Window
from aiogram_dialog.widgets.kbd import Button, Column, Row, Select, Url
from aiogram_dialog.widgets.media import DynamicMedia
from aiogram_dialog.widgets.style import Style
from aiogram_dialog.widgets.text import Format
from magic_filter import F

from app.core.enums import PaymentGatewayType
from app.telegram.banners import with_window_banner
from app.telegram.states import DeviceAddon

from .getters import addon_confirm_getter, addon_getter
from .handlers import on_cancel, on_gateway_select

main = Window(
    DynamicMedia("banner"),
    Format("{window_text}"),
    Column(
        Select(
            Format("{item[gateway_title]} — {item[amount]} {item[currency]}"),
            id="device_addon_gateway",
            item_id_getter=lambda item: item["gateway_type"],
            items="payment_methods",
            type_factory=PaymentGatewayType,
            on_click=on_gateway_select,
            style=Style(ButtonStyle.SUCCESS),
            when=F["can_pay"] == 1,
        ),
    ),
    Row(
        Button(Format("{cancel_text}"), id="device_addon_cancel", on_click=on_cancel),
    ),
    state=DeviceAddon.MAIN,
    getter=with_window_banner("menu.devices", addon_getter),
)

confirm = Window(
    DynamicMedia("banner"),
    Format("{window_text}"),
    Row(
        Url(
            Format("{pay_text}"),
            Format("{url}"),
            style=Style(ButtonStyle.SUCCESS),
            when=F["url"],
        ),
    ),
    Row(
        Button(Format("{cancel_text}"), id="device_addon_confirm_cancel", on_click=on_cancel),
    ),
    state=DeviceAddon.CONFIRM,
    getter=with_window_banner("menu.devices", addon_confirm_getter),
)

router = Dialog(main, confirm)