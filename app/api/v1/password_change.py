from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import AuthenticatedIdentity, get_authenticated_identity
from app.clients.auth0 import build_auth0_password_verifier
from app.clients.auth0_management import get_auth0_management_client
from app.core.config import settings
from app.db.session import get_db
from app.models.user import User
from app.schemas.password_change import PasswordChangeRequest
from app.schemas.problem import ProblemDetails
from app.services.password_change_service import PasswordChangeService

router = APIRouter(prefix="/users/me", tags=["Password"])


def get_password_change_service() -> PasswordChangeService:
    return PasswordChangeService(
        verifier=build_auth0_password_verifier(),
        setter=get_auth0_management_client(),
        connection=settings.auth0_db_connection,
        max_attempts=settings.password_change_max_attempts,
        window_seconds=settings.password_change_window_seconds,
    )


@router.post(
    "/password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Change the password of the authenticated user",
    description=(
        "Checks the current password with Auth0 and sets the new one. Only for accounts with a Discordia "
        "password (not Google). Every attempt counts toward a per-account limit."
    ),
    responses={
        status.HTTP_400_BAD_REQUEST: {"model": ProblemDetails, "description": "The current password is wrong"},
        status.HTTP_422_UNPROCESSABLE_ENTITY: {
            "model": ProblemDetails,
            "description": "New password refused by the policy, same as the current one, or account without password",
        },
        status.HTTP_429_TOO_MANY_REQUESTS: {
            "model": ProblemDetails,
            "description": "Too many attempts for this account (see Retry-After)",
        },
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ProblemDetails, "description": "Identity provider unavailable"},
    },
)
async def change_password(
    payload: PasswordChangeRequest,
    identity: Annotated[AuthenticatedIdentity, Depends(get_authenticated_identity)],
    db: Annotated[AsyncSession, Depends(get_db)],
    service: Annotated[PasswordChangeService, Depends(get_password_change_service)],
) -> Response:
    email = identity.email
    if not email:
        user = await db.get(User, identity.user_id)
        email = user.email if user else None
    await service.change_password(db, identity.user_id, email, payload.current_password, payload.new_password)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
