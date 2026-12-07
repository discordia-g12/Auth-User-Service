import httpx

from app.core.config import settings
from app.core.logger import get_logger
from app.exceptions import IdentityProviderUnavailableError, PasswordChangeThrottledError

logger = get_logger(__name__)


class Auth0PasswordResetClient:
    """Triggers Auth0's interactive password reset (POST /dbconnections/change_password).

    Auth0 sends the email with a single-use link and hosts the page where the new password is
    chosen, so Discordia never handles the password itself. Auth0 answers 200
    whether or not the email is registered, so this call cannot be used to enumerate accounts.
    """

    def __init__(
        self,
        domain: str,
        client_id: str,
        connection: str,
        timeout_seconds: float = 5.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self._domain = domain
        self._client_id = client_id
        self._connection = connection
        self._timeout = timeout_seconds
        self._transport = transport

    async def request_password_reset(self, email: str) -> None:
        if not self._domain or not self._client_id:
            logger.error("auth0_password_reset_misconfigured", missing="AUTH0_DOMAIN/AUTH0_CLIENT_ID")
            raise IdentityProviderUnavailableError()

        url = f"https://{self._domain}/dbconnections/change_password"
        payload = {"client_id": self._client_id, "email": email, "connection": self._connection}
        try:
            async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
                response = await client.post(url, json=payload)
        except httpx.HTTPError as exc:
            logger.error("auth0_password_reset_unreachable", error_type=type(exc).__name__)
            raise IdentityProviderUnavailableError() from exc

        if response.status_code >= 400:
            logger.error("auth0_password_reset_rejected", status_code=response.status_code)
            raise IdentityProviderUnavailableError()


class Auth0PasswordVerifier:
    """Checks a user's current password against the Auth0 database connection (password-realm grant).

    Unlike the 2FA check, this one fails closed: if Auth0 is not configured or cannot be reached it raises
    IdentityProviderUnavailableError, never "valid". Only a clear rejection (invalid_grant) is "wrong password".
    """

    def __init__(
        self,
        domain: str,
        client_id: str,
        connection: str,
        timeout_seconds: float = 5.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self._domain = domain
        self._client_id = client_id
        self._connection = connection
        self._timeout = timeout_seconds
        self._transport = transport

    async def verify(self, email: str, password: str) -> bool:
        if not self._domain or not self._client_id:
            logger.error("auth0_password_verify_misconfigured", missing="AUTH0_DOMAIN/AUTH0_CLIENT_ID")
            raise IdentityProviderUnavailableError()

        payload = {
            "grant_type": "http://auth0.com/oauth/grant-type/password-realm",
            "client_id": self._client_id,
            "username": email,
            "password": password,
            "realm": self._connection,
            "scope": "openid",
        }
        try:
            async with httpx.AsyncClient(timeout=self._timeout, transport=self._transport) as client:
                response = await client.post(f"https://{self._domain}/oauth/token", json=payload)
        except httpx.HTTPError as exc:
            logger.error("auth0_password_verify_unreachable", error_type=type(exc).__name__)
            raise IdentityProviderUnavailableError() from exc

        if response.status_code == 200:
            return True
        error = _error_code(response)
        if response.status_code == 429 or error == "too_many_attempts":
            raise PasswordChangeThrottledError(_retry_after(response))
        if response.status_code in (400, 401, 403) and error in ("invalid_grant", "access_denied", "unauthorized"):
            return False
        logger.error("auth0_password_verify_rejected", status_code=response.status_code, error=error)
        raise IdentityProviderUnavailableError()


def _error_code(response: httpx.Response) -> str | None:
    try:
        body = response.json()
    except ValueError:
        return None
    error = body.get("error") if isinstance(body, dict) else None
    return error if isinstance(error, str) else None


def _retry_after(response: httpx.Response, default: int = 60) -> int:
    value = response.headers.get("Retry-After", "")
    return int(value) if value.isdigit() and int(value) > 0 else default


def build_auth0_password_reset_client() -> Auth0PasswordResetClient:
    return Auth0PasswordResetClient(
        domain=settings.auth0_domain,
        client_id=settings.auth0_client_id,
        connection=settings.auth0_db_connection,
        timeout_seconds=settings.auth0_timeout_seconds,
    )


def build_auth0_password_verifier() -> Auth0PasswordVerifier:
    return Auth0PasswordVerifier(
        domain=settings.auth0_domain,
        client_id=settings.auth0_client_id,
        connection=settings.auth0_db_connection,
        timeout_seconds=settings.auth0_timeout_seconds,
    )
