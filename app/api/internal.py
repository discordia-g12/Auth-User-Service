from fastapi import APIRouter

from app.api.deps import DbSession
from app.exceptions import NotFoundError
from app.repositories.user_repository import UserRepository
from app.schemas.internal import CanonicalUserResponse, RelationsResponse
from app.schemas.problem import ProblemDetails
from app.schemas.suspension import PlatformUserSummary
from app.services.social_service import SocialService
from app.services.suspension_service import to_summary

# Endpoints que consultan Chat y Notification-Audit-Metrics desde el nodo realtime. No cuelgan de /api/v1: Kong no
# los expone y por eso no piden identidad de usuario. Su acceso se limita por red (security group del puerto
# publicado).
router = APIRouter(prefix="/internal", tags=["Internal"])


@router.get(
    "/users/{user_id}/canonical",
    response_model=CanonicalUserResponse,
    responses={404: {"model": ProblemDetails, "description": "Unknown user or alias"}},
)
async def canonical_user(user_id: str, db: DbSession) -> CanonicalUserResponse:
    """Chat: pasa el `X-User-Id` (puede ser un alias de login federado) al id que guarda y compara."""
    return await SocialService(db).get_canonical(user_id)


@router.get("/relations", response_model=RelationsResponse)
async def relations(actor: str, other: str, db: DbSession) -> RelationsResponse:
    """Chat: si `actor` le puede escribir a `other`. Resuelve alias. `suspended` habla de `other`."""
    return await SocialService(db).get_relations(actor, other)


@router.get(
    "/users/{user_id}/account",
    response_model=PlatformUserSummary,
    responses={404: {"model": ProblemDetails, "description": "Unknown user or alias"}},
)
async def user_account(user_id: str, db: DbSession) -> PlatformUserSummary:
    """Notification-Audit-Metrics: la cuenta para el expediente de usuario del backoffice (estado, fecha de registro,
    suspensión). Solo la pide el agregador, que ya chequeó que quien consulta es staff (Gateway ADR-002)."""
    user = await UserRepository().resolve_canonical_user(db, user_id)
    if user is None:
        raise NotFoundError("User not found.")
    return to_summary(user)
