from typing import Optional

from app.core.enums import Locale
from app.modules.auth import IssuedSession
from app.modules.cabinet_auth.sign_in import CabinetSignIn
from app.modules.users import UserDto


class PasswordSignInUseCase:
    def __init__(self, sign_in: CabinetSignIn) -> None:
        self._sign_in = sign_in

    async def execute(
        self,
        login: str,
        password: str,
        client_ip: str,
        user_agent: Optional[str],
        legal_locale: Optional[Locale] = None,
    ) -> tuple[UserDto, IssuedSession]:
        return await self._sign_in.password(
            login, password, client_ip, user_agent, legal_locale
        )
