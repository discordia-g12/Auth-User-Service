from datetime import datetime

from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.password_reset_request import PasswordResetRequest


def advisory_lock_id(key: str) -> int:
    """64-bit signed id (what pg_advisory_xact_lock takes) derived from the first 8 bytes of a hex hash."""
    return int.from_bytes(bytes.fromhex(key)[:8], "big", signed=True)


class PasswordResetRepository:
    async def lock_key(self, session: AsyncSession, key: str) -> None:
        """Serializes the transactions that work on the same key until the next commit or rollback.

        Without it two simultaneous requests can both read "4 attempts" and both insert, going over the limit.
        The lock is per key, so other accounts do not wait. Only PostgreSQL has advisory locks (tests use SQLite,
        where writes are already serialized).
        """
        if session.get_bind().dialect.name != "postgresql":
            return
        await session.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": advisory_lock_id(key)})

    async def purge_older_than(self, session: AsyncSession, cutoff: datetime) -> None:
        await session.execute(delete(PasswordResetRequest).where(PasswordResetRequest.requested_at < cutoff))

    async def recent_requests(
        self, session: AsyncSession, email_hash: str, since: datetime
    ) -> tuple[int, datetime | None]:
        """Returns how many requests the email made since `since`, and when the oldest of them was."""
        stmt = select(func.count(PasswordResetRequest.id), func.min(PasswordResetRequest.requested_at)).where(
            PasswordResetRequest.email_hash == email_hash,
            PasswordResetRequest.requested_at >= since,
        )
        count, oldest = (await session.execute(stmt)).one()
        return count, oldest

    async def add(self, session: AsyncSession, email_hash: str, requested_at: datetime) -> None:
        session.add(PasswordResetRequest(email_hash=email_hash, requested_at=requested_at))
