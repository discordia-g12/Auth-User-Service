import json
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import pytest_asyncio
from httpx import AsyncClient

from app.api.v1.password_change import get_password_change_service
from app.clients.auth0 import Auth0PasswordVerifier
from app.clients.auth0_management import Auth0ManagementClient
from app.exceptions import (
    IdentityProviderUnavailableError,
    PasswordChangeThrottledError,
    PasswordRejectedError,
)
from app.main import app as fastapi_app
from app.services.password_change_service import PasswordChangeService

URL = "/api/v1/users/me/password"
MAX_ATTEMPTS = 3
WINDOW_SECONDS = 900
CURRENT = "Contraseña-actual-1"
NEW = "Contraseña-nueva-2"


class FakeVerifier:
    def __init__(self):
        self.calls: list[tuple[str, str]] = []
        self.valid = {CURRENT}
        self.error: Exception | None = None

    async def verify(self, email: str, password: str) -> bool:
        self.calls.append((email, password))
        if self.error:
            raise self.error
        return password in self.valid


class FakeSetter:
    def __init__(self):
        self.calls: list[tuple[str, str, str]] = []
        self.error: Exception | None = None

    async def set_password(self, user_id: str, password: str, connection: str) -> None:
        if self.error:
            raise self.error
        self.calls.append((user_id, password, connection))


class FakeClock:
    def __init__(self):
        self.now = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: int) -> None:
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def verifier() -> FakeVerifier:
    return FakeVerifier()


@pytest.fixture
def setter() -> FakeSetter:
    return FakeSetter()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest_asyncio.fixture
async def change_client(
    client: AsyncClient, verifier: FakeVerifier, setter: FakeSetter, clock: FakeClock
) -> AsyncGenerator[AsyncClient]:
    def service_override() -> PasswordChangeService:
        return PasswordChangeService(
            verifier=verifier,
            setter=setter,
            connection="Username-Password-Authentication",
            max_attempts=MAX_ATTEMPTS,
            window_seconds=WINDOW_SECONDS,
            clock=clock,
        )

    fastapi_app.dependency_overrides[get_password_change_service] = service_override
    yield client


def body(current: str = CURRENT, new: str = NEW) -> dict[str, str]:
    return {"current_password": current, "new_password": new}

@pytest.mark.asyncio
async def test_changes_the_password(change_client, auth_headers, verifier, setter):
    res = await change_client.post(URL, json=body(), headers=auth_headers)

    assert res.status_code == 204
    assert res.content == b""
    assert verifier.calls == [("tester@discordia.com", CURRENT)]
    assert setter.calls == [("auth0|test-user-123456", NEW, "Username-Password-Authentication")]


@pytest.mark.asyncio
async def test_requires_authentication(change_client, setter):
    res = await change_client.post(URL, json=body())

    assert res.status_code == 401
    assert setter.calls == []


@pytest.mark.asyncio
async def test_wrong_current_password_is_400_and_changes_nothing(change_client, auth_headers, setter):
    res = await change_client.post(URL, json=body(current="otra-contraseña"), headers=auth_headers)

    assert res.status_code == 400
    assert res.json()["type"] == "https://discordia.app/problems/invalid-current-password"
    assert setter.calls == []


@pytest.mark.asyncio
async def test_new_password_must_be_different(change_client, auth_headers, verifier, setter):
    res = await change_client.post(URL, json=body(new=CURRENT), headers=auth_headers)

    assert res.status_code == 422
    assert verifier.calls == []
    assert setter.calls == []


@pytest.mark.asyncio
async def test_short_new_password_is_rejected_without_echoing_it(change_client, auth_headers, setter):
    res = await change_client.post(URL, json=body(new="corta1"), headers=auth_headers)

    assert res.status_code == 422
    assert res.json()["invalid_params"][0]["name"] == "new_password"
    assert "corta1" not in res.text
    assert setter.calls == []


@pytest.mark.asyncio
async def test_google_accounts_have_no_password_to_change(change_client, auth_headers, verifier, setter):
    headers = {**auth_headers, "X-User-Id": "google-oauth2|1234567890"}

    res = await change_client.post(URL, json=body(), headers=headers)

    assert res.status_code == 422
    assert res.json()["type"] == "https://discordia.app/problems/password-change-not-available"
    assert verifier.calls == []
    assert setter.calls == []


@pytest.mark.asyncio
async def test_policy_rejection_is_422(change_client, auth_headers, setter):
    setter.error = PasswordRejectedError()

    res = await change_client.post(URL, json=body(), headers=auth_headers)

    assert res.status_code == 422
    assert res.json()["type"] == "https://discordia.app/problems/password-rejected"


@pytest.mark.asyncio
async def test_identity_provider_down_is_503_and_never_leaks_the_passwords(
    change_client, auth_headers, verifier, setter
):
    verifier.error = IdentityProviderUnavailableError()

    res = await change_client.post(URL, json=body(), headers=auth_headers)

    assert res.status_code == 503
    assert CURRENT not in res.text and NEW not in res.text
    assert setter.calls == []


@pytest.mark.asyncio
async def test_attempts_are_limited_per_account_and_failed_ones_count(change_client, auth_headers, setter, clock):
    for _ in range(MAX_ATTEMPTS):
        res = await change_client.post(URL, json=body(current="mal"), headers=auth_headers)
        assert res.status_code == 400

    blocked = await change_client.post(URL, json=body(), headers=auth_headers)
    assert blocked.status_code == 429
    assert blocked.json()["type"] == "https://discordia.app/problems/password-change-throttled"
    assert int(blocked.headers["Retry-After"]) == WINDOW_SECONDS
    assert setter.calls == []

    other = {**auth_headers, "X-User-Id": "auth0|otra-cuenta", "X-User-Email": "otra@discordia.com"}
    assert (await change_client.post(URL, json=body(), headers=other)).status_code == 204

    clock.advance(WINDOW_SECONDS + 1)
    assert (await change_client.post(URL, json=body(), headers=auth_headers)).status_code == 204


def _verifier(handler, domain: str = "tenant.auth0.com", client_id: str = "app") -> Auth0PasswordVerifier:
    return Auth0PasswordVerifier(
        domain=domain,
        client_id=client_id,
        connection="Username-Password-Authentication",
        transport=httpx.MockTransport(handler),
    )


@pytest.mark.asyncio
async def test_verifier_sends_password_realm_grant_and_accepts_200():
    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"access_token": "x"})

    assert await _verifier(handler).verify("ana@discordia.com", "pw") is True

    assert sent == [
        {
            "grant_type": "http://auth0.com/oauth/grant-type/password-realm",
            "client_id": "app",
            "username": "ana@discordia.com",
            "password": "pw",
            "realm": "Username-Password-Authentication",
            "scope": "openid",
        }
    ]


@pytest.mark.asyncio
async def test_verifier_invalid_grant_is_a_wrong_password():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"error": "invalid_grant", "error_description": "Wrong email or password."})

    assert await _verifier(handler).verify("ana@discordia.com", "mal") is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(429, headers={"Retry-After": "42"}, json={"error": "too_many_requests"}),
        httpx.Response(403, json={"error": "too_many_attempts"}),
    ],
)
async def test_verifier_auth0_rate_limit_is_throttled(response):
    with pytest.raises(PasswordChangeThrottledError) as exc:
        await _verifier(lambda request: response).verify("ana@discordia.com", "pw")

    assert exc.value.retry_after_seconds == int(response.headers.get("Retry-After", 60))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(500, json={}),
        httpx.Response(401, json={"error": "invalid_client"}),
        httpx.Response(200 + 302, text="<html>"),
    ],
)
async def test_verifier_fails_closed_on_any_other_answer(response):
    with pytest.raises(IdentityProviderUnavailableError):
        await _verifier(lambda request: response).verify("ana@discordia.com", "pw")


@pytest.mark.asyncio
async def test_verifier_fails_closed_when_unreachable_or_unconfigured():
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    with pytest.raises(IdentityProviderUnavailableError):
        await _verifier(boom).verify("ana@discordia.com", "pw")

    with pytest.raises(IdentityProviderUnavailableError):
        await _verifier(lambda request: httpx.Response(200, json={}), domain="").verify("ana@discordia.com", "pw")


class MgmtStub:
    def __init__(self, patch_status: int = 200):
        self.patch_status = patch_status
        self.patches: list[tuple[str, dict, str]] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/oauth/token":
            return httpx.Response(200, json={"access_token": "mgmt-token", "expires_in": 3600})
        self.patches.append(
            (request.url.raw_path.decode(), json.loads(request.content), request.headers["Authorization"])
        )
        return httpx.Response(self.patch_status, json={"message": "PasswordStrengthError: Password is too weak"})


def _mgmt(stub: MgmtStub) -> Auth0ManagementClient:
    return Auth0ManagementClient(
        domain="tenant.auth0.com", client_id="m2m", client_secret="s3cret", transport=httpx.MockTransport(stub)
    )


@pytest.mark.asyncio
async def test_set_password_patches_the_user_in_the_database_connection():
    stub = MgmtStub()

    await _mgmt(stub).set_password("auth0|abc", NEW, "Username-Password-Authentication")

    [(path, payload, auth)] = stub.patches
    assert path == "/api/v2/users/auth0%7Cabc"
    assert payload == {"password": NEW, "connection": "Username-Password-Authentication"}
    assert auth == "Bearer mgmt-token"


@pytest.mark.asyncio
async def test_set_password_policy_rejection_is_password_rejected_without_leaking_auth0_detail():
    with pytest.raises(PasswordRejectedError) as exc:
        await _mgmt(MgmtStub(patch_status=400)).set_password("auth0|abc", NEW, "conn")

    assert "PasswordStrengthError" not in exc.value.detail
    assert NEW not in exc.value.detail


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [401, 403, 404, 500])
async def test_set_password_other_errors_are_unavailable(status):
    with pytest.raises(IdentityProviderUnavailableError):
        await _mgmt(MgmtStub(patch_status=status)).set_password("auth0|abc", NEW, "conn")


class _FakeDialect:
    def __init__(self, name: str):
        self.name = name


class _FakeBind:
    def __init__(self, name: str):
        self.dialect = _FakeDialect(name)


class _RecordingSession:
    def __init__(self, dialect: str):
        self._bind = _FakeBind(dialect)
        self.statements: list[tuple[str, dict | None]] = []

    def get_bind(self):
        return self._bind

    async def execute(self, statement, params=None):
        self.statements.append((str(statement), params))


async def test_postgres_takes_an_advisory_lock_per_account_before_counting():
    from app.repositories.password_reset_repository import PasswordResetRepository, advisory_lock_id
    from app.services.password_change_service import attempts_key

    session = _RecordingSession("postgresql")
    key = attempts_key("auth0|1")
    await PasswordResetRepository().lock_key(session, key)

    assert len(session.statements) == 1
    sql, params = session.statements[0]
    assert "pg_advisory_xact_lock" in sql
    assert params == {"id": advisory_lock_id(key)}


async def test_other_databases_take_no_lock():
    from app.repositories.password_reset_repository import PasswordResetRepository

    session = _RecordingSession("sqlite")
    await PasswordResetRepository().lock_key(session, "ab" * 32)
    assert session.statements == []


def test_advisory_lock_id_fits_in_a_bigint_and_differs_between_accounts():
    from app.repositories.password_reset_repository import advisory_lock_id
    from app.services.password_change_service import attempts_key

    ids = {advisory_lock_id(attempts_key(f"auth0|{n}")) for n in range(50)}
    assert len(ids) == 50
    assert all(-(2**63) <= i < 2**63 for i in ids)


async def test_the_lock_is_taken_before_the_attempts_are_counted():
    from app.services.password_change_service import PasswordChangeService

    order: list[str] = []

    class Repo:
        async def lock_key(self, session, key):
            order.append("lock")

        async def purge_older_than(self, session, cutoff):
            order.append("purge")

        async def recent_requests(self, session, key, since):
            order.append("count")
            return 0, None

        async def add(self, session, key, at):
            order.append("add")

    class Session:
        async def commit(self):
            order.append("commit")

    service = PasswordChangeService(FakeVerifier(), FakeSetter(), "db", 3, 900, repository=Repo())
    await service._register_attempt(Session(), "auth0|1")

    assert order == ["lock", "purge", "count", "add", "commit"]
