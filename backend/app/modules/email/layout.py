import html
import re
from typing import Final, Optional, Protocol

from app.core.exceptions import NotFoundError
from app.core.utils.telegram_text import premium_emoji_glyphs
from app.modules.email.dto import EmailBrandDto
from app.modules.settings import (
    AppearanceImageDto,
    AppearanceImageKind,
    AppearanceSettingsDto,
    AppearanceTarget,
    GetPublicAppearanceImageUseCase,
)

_COLOR: Final[re.Pattern[str]] = re.compile(r"^#[0-9a-fA-F]{6}$")
_DEFAULT_COLOR: Final[str] = "#4fc3f7"
_DEFAULT_BRAND: Final[str] = "remnashop"


class _AppearanceSource(Protocol):
    async def get_appearance_settings(self, target: AppearanceTarget) -> AppearanceSettingsDto: ...


# emails go to customers: the cabinet's appearance
async def load_email_brand(settings_repository: _AppearanceSource) -> EmailBrandDto:
    cabinet = await settings_repository.get_appearance_settings(AppearanceTarget.CABINET)
    return EmailBrandDto(
        brand=cabinet.brand_name or _DEFAULT_BRAND,
        color=cabinet.primary_color,
        has_logo=cabinet.has_logo,
    )


async def load_email_logo_image(
    appearance: GetPublicAppearanceImageUseCase,
) -> Optional[AppearanceImageDto]:
    try:
        return await appearance.execute(AppearanceTarget.CABINET, AppearanceImageKind.LOGO)
    except NotFoundError:
        return None


def brand_accent(color: Optional[str]) -> str:
    return color if color and _COLOR.fullmatch(color) else _DEFAULT_COLOR


def render_email_html(
    *, brand: str, color: Optional[str], has_logo: bool, body_html: str, footer_html: str = ""
) -> str:
    logo = (
        '<img src="cid:logo" alt="" width="120" height="120" '
        'style="display:block;margin:0 auto 20px">'
        if has_logo
        else ""
    )
    # one flat brand background: the card is the same colour as the canvas, no visible box
    footer = (
        '<p style="font-size:12px;color:#8b93b8;margin:32px 0 0;text-align:center;'
        'letter-spacing:0.4px">'
        f"{footer_html}</p>"
        if footer_html
        else ""
    )
    return (
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
        'style="background:#0f1115;padding:32px 0"><tr><td align="center">'
        '<table role="presentation" width="480" cellpadding="0" cellspacing="0" '
        'style="background:#0f1115;border-radius:20px;padding:36px 32px;'
        'font-family:Arial,Helvetica,sans-serif;color:#e8eaf0">'
        f"<tr><td>{logo}{body_html}{footer}"
        "</td></tr></table></td></tr></table>"
    )


def render_email(
    *,
    brand: str,
    color: Optional[str],
    has_logo: bool,
    title: str,
    body: str,
    cabinet_url: Optional[str],
    button: Optional[str],
) -> tuple[str, str]:
    title, body = premium_emoji_glyphs(title), premium_emoji_glyphs(body)
    button = premium_emoji_glyphs(button) if button else button
    accent = brand_accent(color)
    safe_body = "<br>".join(html.escape(line) for line in body.split("\n"))
    action = ""
    if cabinet_url and button:
        action = (
            f'<p style="margin:24px 0 0"><a href="{html.escape(cabinet_url, quote=True)}" '
            f'style="background:{accent};color:#06202e;padding:12px 24px;border-radius:999px;'
            f'text-decoration:none;display:inline-block;font-weight:bold">{html.escape(button)}</a></p>'
        )
    safe_title = html.escape(title)
    # the one-time code reads as the focal point: brand accent, monospace, spaced
    safe_title = re.sub(
        r"\b(\d{6})\b",
        rf'<span style="color:{accent};font-family:Consolas,Menlo,monospace;letter-spacing:2px">\1</span>',
        safe_title,
    )
    body_html = (
        '<div style="text-align:center">'
        f'<h1 style="font-size:20px;margin:0 0 16px;color:#e8eaf0">{safe_title}</h1>'
        f'<p style="font-size:15px;line-height:1.6;margin:0;color:#b6bfd0">{safe_body}</p>{action}</div>'
    )
    page = render_email_html(brand=brand, color=color, has_logo=has_logo, body_html=body_html)
    text = "\n\n".join(part for part in (title, body, cabinet_url or "") if part)
    return text, page
