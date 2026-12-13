from dishka import Provider, Scope, alias, provide, provide_all

from app.modules.gifts.repository import GiftPaidMarkerAdapter, GiftRepository
from app.modules.gifts.usecases.gifts import (
    ClaimGiftUseCase,
    CreateGiftUseCase,
    GetGiftCodeUseCase,
    GetGiftUseCase,
)
from app.modules.subscriptions.ports import GiftPaidMarker


class GiftsProvider(Provider):
    scope = Scope.REQUEST

    gift_repository = provide(GiftRepository)
    gift_paid_marker_adapter = provide(GiftPaidMarkerAdapter)
    gift_paid_marker = alias(source=GiftPaidMarkerAdapter, provides=GiftPaidMarker)
    use_cases = provide_all(
        CreateGiftUseCase,
        GetGiftUseCase,
        GetGiftCodeUseCase,
        ClaimGiftUseCase,
    )


def get_gifts_providers() -> list[Provider]:
    return [GiftsProvider()]
