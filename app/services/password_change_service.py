import hashlib
import math
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Protocol

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logger import get_logger
from app.exceptions import (
    InvalidCurrentPasswordError,
    PasswordChangeNotAvailableError,
    PasswordChangeThrottledError,
    UnprocessableEntityError,
)
from app.repositories.password_reset_repository import PasswordResetRepository

logger = get_logger(__name__)

# Solo las cuentas de la base de datos de Auth0 tienen contraseña, las de Google (google-oauth2|...) no
DATABASE_USER_PREFIX = "auth0|"


class PasswordVerifier(Protocol):
    async def verify(self, email: str, password: str) -> bool: ...


class PasswordSetter(Protocol):
    async def set_password(self, user_id: str, password: str, connection: str) -> None: ...


def _utcnow() -> datetime:
    return datetime.now(UTC)


def attempts_key(user_id: str) -> str:
    return hashlib.sha256(f"password-change:{user_id}".encode()).hexdigest()


class PasswordChangeService:
    """Changes the password of the signed-in user: checks the current one with Auth0, then sets the new one.

    The passwords only travel from the request to Auth0 (which hashes them), they are not stored nor logged.
    Every attempt counts toward a per-account limit (failed ones included), so the endpoint cannot be used
    to guess the current password.
    """

    def __init__(
        self,
        verifier: PasswordVerifier,
        setter: PasswordSetter,
        connection: str,
        max_attempts: int,
        window_seconds: int,
        repository: PasswordResetRepository | None = None,
        clock: Callable[[], datetime] = _utcnow,
    ):
        self._verifier = verifier
        self._setter = setter
        self._connection = connection
        self._max_attempts = max_attempts
        self._window = timedelta(seconds=window_seconds)
        self._repository = repository or PasswordResetRepository()
        self._clock = clock

    async def change_password(
        self,
        session: AsyncSession,
        user_id: str,
        email: str | None,
        current_password: str,
        new_password: str,
    ) -> None:
        if not user_id.startswith(DATABASE_USER_PREFIX):
            raise PasswordChangeNotAvailableError()
        if not email:
            raise UnprocessableEntityError("The account has no email to verify the password with.")
        if new_password == current_password:
            raise UnprocessableEntityError("The new password must be different from the current one.")

        await self._register_attempt(session, user_id)

        if not await self._verifier.verify(email, current_password):
            logger.warning("password_change_wrong_current", user_id=user_id)
            raise InvalidCurrentPasswordError()

        await self._setter.set_password(user_id, new_password, self._connection)
        logger.info("password_changed", user_id=user_id)

    async def _register_attempt(self, session: AsyncSession, user_id: str) -> None:
        key = attempts_key(user_id)
        now = self._clock()
        window_start = now - self._window

        await self._repository.lock_key(session, key)
        await self._repository.purge_older_than(session, window_start)
        count, oldest = await self._repository.recent_requests(session, key, window_start)
        if count >= self._max_attempts:
            await session.commit()
            retry_after = 1
            if oldest is not None:
                oldest = oldest if oldest.tzinfo else oldest.replace(tzinfo=UTC)
                retry_after = max(1, math.ceil((oldest + self._window - now).total_seconds()))
            logger.warning("password_change_throttled", user_id=user_id, retry_after=retry_after)
            raise PasswordChangeThrottledError(retry_after)

        await self._repository.add(session, key, now)
        await session.commit()
