from dishka import Provider, Scope, provide, provide_all

from app.modules.gifts.repository import GiftRepository
from app.modules.gifts.usecases.gifts import (
    ClaimGiftUseCase,
    CreateGiftUseCase,
    GetGiftCodeUseCase,
    GetGiftUseCase,
)


class GiftsProvider(Provider):
    scope = Scope.REQUEST

    gift_repository = provide(GiftRepository)
    use_cases = provide_all(
        CreateGiftUseCase,
        GetGiftUseCase,
        GetGiftCodeUseCase,
        ClaimGiftUseCase,
    )


def get_gifts_providers() -> list[Provider]:
    return [GiftsProvider()]
