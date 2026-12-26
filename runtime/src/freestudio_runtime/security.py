"""Instance identity verification and local API authentication."""

from __future__ import annotations

import secrets
import time
from collections import defaultdict, deque
from collections.abc import Mapping
from urllib.parse import urlparse

from .errors import ApiError

INSTANCE_HEADER = "x-freestudio-instance"
AUTH_COOKIE = "freestudio_session"


class AuthGuard:
    """Verify instance UUID + high-entropy token with failure rate limiting."""

    def __init__(
        self,
        *,
        instance_id: str,
        token: str,
        max_failures: int = 5,
        failure_window_seconds: float = 60.0,
    ) -> None:
        self.instance_id = instance_id
        self.token = token
        self.max_failures = max_failures
        self.failure_window_seconds = failure_window_seconds
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    def _rate_limited(self, client_key: str, now: float) -> bool:
        failures = self._failures[client_key]
        while failures and now - failures[0] > self.failure_window_seconds:
            failures.popleft()
        return len(failures) >= self.max_failures

    def _record_failure(self, client_key: str, now: float) -> None:
        self._failures[client_key].append(now)

    def verify(
        self,
        *,
        client_key: str,
        instance_header: str | None,
        authorization: str | None,
        cookie_token: str | None = None,
    ) -> None:
        now = time.monotonic()
        if self._rate_limited(client_key, now):
            raise ApiError(
                code="auth.rate_limited",
                message="认证失败次数过多，请稍后重试",
                status_code=429,
                retryable=True,
            )

        supplied_token: str | None = None
        if authorization:
            scheme, _, value = authorization.partition(" ")
            if scheme.lower() == "bearer" and value:
                supplied_token = value.strip()
        if not supplied_token and cookie_token:
            supplied_token = cookie_token

        if not supplied_token:
            self._record_failure(client_key, now)
            raise ApiError(
                code="auth.missing_token",
                message="缺少认证令牌",
                status_code=401,
            )
        if not secrets.compare_digest(supplied_token, self.token):
            self._record_failure(client_key, now)
            raise ApiError(
                code="auth.invalid_token",
                message="认证令牌无效",
                status_code=401,
            )
        if not instance_header or not secrets.compare_digest(instance_header, self.instance_id):
            self._record_failure(client_key, now)
            raise ApiError(
                code="auth.instance_mismatch",
                message="实例 UUID 不匹配",
                status_code=403,
            )
        self._failures.pop(client_key, None)


def extract_cookie_token(cookie_header: str | None) -> str | None:
    if not cookie_header:
        return None
    for part in cookie_header.split(";"):
        name, _, value = part.strip().partition("=")
        if name == AUTH_COOKIE and value:
            return value
    return None


def is_allowed_origin(origin: str | None) -> bool:
    if not origin:
        return True
    if origin in ("null", "file://"):
        return True
    try:
        parsed = urlparse(origin)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    if parsed.username or parsed.password:
        return False
    return parsed.hostname in ("localhost", "127.0.0.1", "::1")


def origin_rejected_error() -> ApiError:
    return ApiError(
        code="auth.origin_rejected",
        message="请求来源不被允许",
        status_code=403,
    )


def extract_from_headers(headers: Mapping[str, str]) -> tuple[str | None, str | None, str | None]:
    return (
        headers.get(INSTANCE_HEADER),
        headers.get("authorization"),
        headers.get("cookie"),
    )
