from dishka import Provider, Scope, provide, provide_all

from app.modules.cabinet_auth.deeplink_store import DeeplinkStore
from app.modules.cabinet_auth.devices import KnownDevices
from app.modules.cabinet_auth.email_codes import EmailCodeStore
from app.modules.cabinet_auth.legacy_password import LegacyPasswordRepository
from app.modules.cabinet_auth.sign_in import CabinetSignIn
from app.modules.cabinet_auth.usecases import (
    AnswerBotSignInUseCase,
    BotSignInUseCase,
    CabinetOAuthAuthorizeUseCase,
    CabinetOAuthCallbackUseCase,
    CheckBotSignInUseCase,
    DescribeBotSignInUseCase,
    GetCabinetMethodsUseCase,
    IssueBotSignInLinkUseCase,
    PasswordSignInUseCase,
    RequestDeeplinkUseCase,
    RequestEmailCodeUseCase,
    ReviewSignInUseCase,
    TelegramWebAppLoginUseCase,
    VerifyEmailCodeUseCase,
    ChangePasswordUseCase,
    RequestPasswordResetUseCase,
    ResetPasswordUseCase,
)


class CabinetAuthProvider(Provider):
    scope = Scope.REQUEST

    use_cases = provide_all(
        AnswerBotSignInUseCase,
        BotSignInUseCase,
        CheckBotSignInUseCase,
        DescribeBotSignInUseCase,
        IssueBotSignInLinkUseCase,
        CabinetOAuthAuthorizeUseCase,
        CabinetOAuthCallbackUseCase,
        RequestDeeplinkUseCase,
        ReviewSignInUseCase,
        GetCabinetMethodsUseCase,
        RequestEmailCodeUseCase,
        TelegramWebAppLoginUseCase,
        VerifyEmailCodeUseCase,
        PasswordSignInUseCase,
        ChangePasswordUseCase,
        RequestPasswordResetUseCase,
        ResetPasswordUseCase,
    )
    cabinet_sign_in = provide(CabinetSignIn)
    legacy_password_repository = provide(LegacyPasswordRepository)
    deeplink_store = provide(DeeplinkStore)
    known_devices = provide(KnownDevices)
    email_code_store = provide(EmailCodeStore)


def get_cabinet_auth_providers() -> list[Provider]:
    return [CabinetAuthProvider()]
