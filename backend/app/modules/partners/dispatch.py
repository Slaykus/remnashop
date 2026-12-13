from typing import Protocol


class AccruePartnerEarningDispatch(Protocol):
    async def kiq(self, *, user_id: int, payment_key: str) -> object: ...


class CancelPartnerEarningDispatch(Protocol):
    async def kiq(self, *, payment_key: str) -> object: ...


class MarkPartnerEarningsAvailableDispatch(Protocol):
    async def kiq(self) -> object: ...
