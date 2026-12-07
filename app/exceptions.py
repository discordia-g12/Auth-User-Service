from typing import Any

PROBLEM_TYPE_BASE = "https://discordia.app/problems"


class AppException(Exception):
    status_code: int = 500
    title: str = "Internal Server Error"
    type: str = "about:blank"

    def __init__(
        self,
        detail: str,
        status_code: int | None = None,
        title: str | None = None,
        invalid_params: list[dict[str, Any]] | None = None,
        headers: dict[str, str] | None = None,
    ):
        super().__init__(detail)
        self.detail = detail
        if status_code is not None:
            self.status_code = status_code
        if title is not None:
            self.title = title
        self.invalid_params = invalid_params
        self.headers = headers


class BadRequestError(AppException):
    status_code = 400
    title = "Bad Request"


class UnauthorizedError(AppException):
    status_code = 401
    title = "Unauthorized"

    def __init__(self, detail: str = "Unauthenticated user identity. Gateway token verification is required."):
        super().__init__(detail)


class ForbiddenError(AppException):
    status_code = 403
    title = "Forbidden"

    def __init__(self, detail: str = "Forbidden access."):
        super().__init__(detail)


class NotFoundError(AppException):
    status_code = 404
    title = "Not Found"

    def __init__(self, detail: str = "Resource not found."):
        super().__init__(detail)


class ConflictError(AppException):
    status_code = 409
    title = "Conflict"

    def __init__(self, detail: str = "Resource conflict."):
        super().__init__(detail)


class UnprocessableEntityError(AppException):
    status_code = 422
    title = "Validation Error"


# Domain-Specific Exceptions
class UserAlreadyExistsError(ConflictError):
    def __init__(self, detail: str = "User already has a registered profile on the platform."):
        super().__init__(detail)


class UsernameConflictError(ConflictError):
    def __init__(self, username: str):
        super().__init__(f"Username '{username}' is already in use.")


class UsernameTakenError(ConflictError):
    def __init__(self, username: str | None = None):
        detail = f"Username '{username}' is already taken." if username else "Username is already taken."
        super().__init__(detail)


class EmailNotVerifiedError(ForbiddenError):
    type = f"{PROBLEM_TYPE_BASE}/email-not-verified"

    def __init__(
        self,
        detail: str = "Email address must be verified before registering in Discordia. Check your inbox.",
    ):
        super().__init__(detail)


class UserProfileNotFoundError(NotFoundError):
    def __init__(self, detail: str = "User profile has not been initialized."):
        super().__init__(detail)


class ProfileNotAvailableError(NotFoundError):
    """Unknown or suspended: the two look the same on purpose."""

    def __init__(self, detail: str = "Profile not available."):
        super().__init__(detail)


class FriendRequestNotFoundError(NotFoundError):
    def __init__(self, detail: str = "Friend request not found."):
        super().__init__(detail)


class AlreadyFriendsError(ConflictError):
    def __init__(self, detail: str = "You are already friends with this user."):
        super().__init__(detail)


class FriendRequestAlreadyPendingError(ConflictError):
    def __init__(self, detail: str = "A friend request to this user is already pending."):
        super().__init__(detail)


class SelfRelationError(UnprocessableEntityError):
    def __init__(self, detail: str = "This action cannot target your own account."):
        super().__init__(detail)


class PasswordResetThrottledError(AppException):
    """Too many reset requests for one email. Applies to any email, so it does not reveal registration."""

    status_code = 429
    title = "Too Many Requests"
    type = f"{PROBLEM_TYPE_BASE}/password-reset-throttled"

    def __init__(self, retry_after_seconds: int):
        self.retry_after_seconds = retry_after_seconds
        super().__init__(
            "Too many password reset requests for this email. Try again later.",
            headers={"Retry-After": str(retry_after_seconds)},
        )


class InvalidCurrentPasswordError(BadRequestError):
    """The current password sent to change it is wrong. 400 and not 401 (401 makes the clients sign out)."""

    type = f"{PROBLEM_TYPE_BASE}/invalid-current-password"

    def __init__(self, detail: str = "The current password is incorrect."):
        super().__init__(detail)


class PasswordRejectedError(UnprocessableEntityError):
    """Auth0's password policy refused the new password (too weak, used before, common, contains the user's data)."""

    type = f"{PROBLEM_TYPE_BASE}/password-rejected"

    def __init__(self, detail: str = "The new password does not meet the password policy."):
        super().__init__(detail)


class PasswordChangeNotAvailableError(UnprocessableEntityError):
    """Accounts that sign in with Google (or another provider) have no Discordia password to change."""

    type = f"{PROBLEM_TYPE_BASE}/password-change-not-available"

    def __init__(self, detail: str = "This account signs in with an external provider and has no password to change."):
        super().__init__(detail)


class PasswordChangeThrottledError(AppException):
    """Too many password change attempts for this account."""

    status_code = 429
    title = "Too Many Requests"
    type = f"{PROBLEM_TYPE_BASE}/password-change-throttled"

    def __init__(self, retry_after_seconds: int):
        self.retry_after_seconds = retry_after_seconds
        super().__init__(
            "Too many password change attempts. Try again later.",
            headers={"Retry-After": str(retry_after_seconds)},
        )


class IdentityProviderUnavailableError(AppException):
    """The identity provider could not process the request. The cause is logged, never returned."""

    status_code = 503
    title = "Service Unavailable"

    def __init__(self, detail: str = "The request could not be processed right now. Try again later."):
        super().__init__(detail)


class StaffOnlyError(ForbiddenError):
    """Second barrier for staff endpoints. The first one is validate("staff") in Kong (Gateway ADR-002)."""

    type = f"{PROBLEM_TYPE_BASE}/staff-only"

    def __init__(self, detail: str = "Only platform staff can perform this action."):
        super().__init__(detail)


class AccountSuspendedError(ForbiddenError):
    """The account was suspended by platform staff. Clients show the suspended screen."""

    type = f"{PROBLEM_TYPE_BASE}/account-suspended"

    def __init__(self, detail: str = "This account has been suspended by the platform."):
        super().__init__(detail)


class SuspensionDenylistUnavailableError(AppException):
    """The Gateway denylist (Redis) could not be updated. The cause is logged, never returned."""

    status_code = 503
    title = "Service Unavailable"

    def __init__(self, detail: str = "The suspension could not be applied right now. Try again later."):
        super().__init__(detail)


class InvalidAvatarError(UnprocessableEntityError):
    def __init__(self, detail: str = "Invalid avatar file or format provided."):
        super().__init__(detail)


class StorageUnavailableError(AppException):
    """The image storage (S3) could not save the file. The cause is logged, never returned."""

    status_code = 503
    title = "Service Unavailable"

    def __init__(self, detail: str = "The image could not be stored. Try again later."):
        super().__init__(detail)


class AvatarUploadError(AppException):
    status_code = 500
    title = "Avatar Upload Failed"

    def __init__(self, detail: str = "Failed to process or upload avatar image."):
        super().__init__(detail)


__all__ = [
    "PROBLEM_TYPE_BASE",
    "AccountSuspendedError",
    "AlreadyFriendsError",
    "AppException",
    "BadRequestError",
    "ConflictError",
    "EmailNotVerifiedError",
    "ForbiddenError",
    "FriendRequestAlreadyPendingError",
    "FriendRequestNotFoundError",
    "IdentityProviderUnavailableError",
    "InvalidCurrentPasswordError",
    "PasswordChangeNotAvailableError",
    "PasswordChangeThrottledError",
    "PasswordRejectedError",
    "NotFoundError",
    "PasswordResetThrottledError",
    "ProfileNotAvailableError",
    "SelfRelationError",
    "StaffOnlyError",
    "StorageUnavailableError",
    "SuspensionDenylistUnavailableError",
    "UnauthorizedError",
    "UnprocessableEntityError",
    "UserAlreadyExistsError",
    "UserProfileNotFoundError",
    "UsernameConflictError",
]
