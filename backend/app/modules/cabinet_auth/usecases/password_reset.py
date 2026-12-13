"""Legacy web-cabinet password reset / change (fork parity).

Codes live in Redis with a TTL; the new hash is stored in the legacy sidecar
(the fork scrypt format), never in the staff password_hash column.
"""

import secrets
from typing import Final

from redis.asyncio import Redis

from app.core.actor import Actor
from app.core.config import AppConfig
from app.core.db.uow import UnitOfWork
from app.core.error_codes import ErrorCode
from app.core.exceptions import AuthenticationError, ValidationError
from app.core.security.fork_password import hash_fork_password, verify_fork_password
from app.core.usecase import UseCase
from app.modules.cabinet_auth.legacy_password import LegacyPasswordRepository
from app.modules.email.usecases.send_email import SendEmailUseCase
from app.modules.email.dto import EmailMessageDto
from app.modules.users import UserRepository

_RESET_TTL_S: Final[int] = 15 * 60
_KEY: Final[str] = "cabinet_pwreset:"


class RequestPasswordResetUseCase(UseCase[str, None]):
    required_permission = None

    def __init__(
        self,
        user_repository: UserRepository,
        legacy_password_repository: LegacyPasswordRepository,
        send_email: SendEmailUseCase,
        redis: Redis,
        uow: UnitOfWork,
    ) -> None:
        self._user_repository = user_repository
        self._legacy = legacy_password_repository
        self._send_email = send_email
        self._redis = redis
        self._uow = uow

    async def _execute(self, actor: Actor, data: str) -> None:
        async with self._uow:
            user = await self._user_repository.find_by_login(data)
            if user is None:
                user = await self._user_repository.find_by_email(data)
            if user is None or not user.email:
                # no enumeration: answer as if sent
                return
            has_password = await self._legacy.get_hash(user.id) is not None
        if not has_password:
            return
        code = f"{secrets.randbelow(1000000):06d}"
        await self._redis.set(f"{_KEY}{user.id}", code, ex=_RESET_TTL_S)
        await self._send_email.system(
            EmailMessageDto(
                to=user.email,
                subject="Password reset code",
                text=f"Your password reset code: {code}. It expires in 15 minutes.",
                html=f"<p>Your password reset code: <b>{code}</b>. It expires in 15 minutes.</p>",
            )
        )


class ResetPasswordUseCase(UseCase[None, None]):
    required_permission = None

    def __init__(
        self,
        user_repository: UserRepository,
        legacy_password_repository: LegacyPasswordRepository,
        config: AppConfig,
        redis: Redis,
        uow: UnitOfWork,
    ) -> None:
        self._user_repository = user_repository
        self._legacy = legacy_password_repository
        self._config = config
        self._redis = redis
        self._uow = uow
        self._login = ""
        self._code = ""
        self._new_password = ""

    def with_args(self, login: str, code: str, new_password: str) -> "ResetPasswordUseCase":
        self._login, self._code, self._new_password = login, code, new_password
        return self

    async def _execute(self, actor: Actor, data: None) -> None:
        async with self._uow:
            user = await self._user_repository.find_by_login(self._login)
            if user is None:
                user = await self._user_repository.find_by_email(self._login)
            if user is None:
                raise AuthenticationError("Invalid code", code=ErrorCode.INVALID_CREDENTIALS)
            stored = await self._redis.getdel(f"{_KEY}{user.id}")
            if stored is None or stored.decode() != self._code:
                raise AuthenticationError("Invalid code", code=ErrorCode.INVALID_CREDENTIALS)
            await self._legacy.set_hash(
                user.id,
                hash_fork_password(self._new_password, self._config.crypt_key.get_secret_value()),
            )


class ChangePasswordUseCase(UseCase[None, None]):
    required_permission = None

    def __init__(
        self,
        legacy_password_repository: LegacyPasswordRepository,
        config: AppConfig,
        uow: UnitOfWork,
    ) -> None:
        self._legacy = legacy_password_repository
        self._config = config
        self._uow = uow
        self._current = ""
        self._new = ""

    def with_args(self, current: str, new: str) -> "ChangePasswordUseCase":
        self._current, self._new = current, new
        return self

    async def _execute(self, actor: Actor, data: None) -> None:
        key = self._config.crypt_key.get_secret_value()
        async with self._uow:
            stored = await self._legacy.get_hash(actor.id)
            if stored is None or not verify_fork_password(self._current, stored, key):
                raise AuthenticationError(
                    "Invalid current password", code=ErrorCode.INVALID_CREDENTIALS
                )
            await self._legacy.set_hash(actor.id, hash_fork_password(self._new, key))
