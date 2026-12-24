import os
from collections import deque
from collections.abc import Iterator
from math import ceil
from threading import Lock
from time import monotonic
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from backend.app.identity import service
from backend.app.identity.models import AuthToken, Profile
from backend.app.identity.schemas import (
    Credentials,
    ProfileInput,
    ProfilePatch,
    ProfileView,
    Signup,
    TokenResponse,
)

router = APIRouter(prefix="/api")


class IssuanceLimits:
    """Bound issuance per process, client address and login account."""

    def __init__(self) -> None:
        self.route_limits = {
            route: self._limit(f"{route}_requests_per_minute", default)
            for route, default in {"signup": 30, "login": 60, "eval": 120}.items()
        }
        self.client_limits = {
            route: self._limit(f"{route}_requests_per_client_per_minute", default)
            for route, default in {"signup": 10, "login": 20, "eval": 60}.items()
        }
        self.account_limit = self._limit("login_requests_per_account_per_minute", 8)
        self.requests: dict[str, deque[tuple[float, str, str | None]]] = {
            route: deque() for route in self.route_limits
        }
        self.lock = Lock()

    @staticmethod
    def _limit(name: str, default: int) -> int:
        limit = int(os.getenv(f"TWIGGY_{name.upper()}", str(default)))
        if limit < 1:
            raise ValueError("Identity request limits must be positive.")
        return limit

    def check(
        self, route: str, request: Request, *, username: str | None = None
    ) -> None:
        client = request.client.host if request.client else ""
        with self.lock:
            now = monotonic()
            attempts = self.requests[route]
            while attempts and attempts[0][0] <= now - 60:
                attempts.popleft()
            route_limit = self.route_limits[route]
            client_limit = self.client_limits[route]
            client_count = account_count = 0
            retry_at = now
            # Newest first so the first limit reached has the longest wait.
            for route_count, (at, host, name) in enumerate(reversed(attempts), start=1):
                if host == client:
                    client_count += 1
                if username is not None and name == username:
                    account_count += 1
                if (
                    route_count == route_limit
                    or client_count == client_limit
                    or account_count == self.account_limit
                ):
                    retry_at = at + 60
                    break
            if retry_at > now:
                raise HTTPException(
                    429,
                    "Try again later.",
                    headers={"Retry-After": str(ceil(retry_at - now))},
                )
            attempts.append((now, client, username))


def database_session(request: Request) -> Iterator[Session]:
    with Session(request.app.state.engine) as session:
        yield session


Database = Annotated[Session, Depends(database_session)]


def unauthorized() -> HTTPException:
    return HTTPException(
        401, "Invalid or missing credentials.", headers={"WWW-Authenticate": "Bearer"}
    )


def authenticated_token(request: Request, session: Database) -> AuthToken:
    values = request.headers.getlist("authorization")
    token = service.resolve_bearer(session, values[0]) if len(values) == 1 else None
    if token is None:
        raise unauthorized()
    return token


Authenticated = Annotated[AuthToken, Depends(authenticated_token)]


@router.post("/auth/signup", status_code=201)
def signup(body: Signup, request: Request, session: Database) -> TokenResponse:
    request.app.state.issuance_limits.check("signup", request)
    try:
        return TokenResponse(token=service.create_account(session, body, body))
    except service.UsernameUnavailable:
        raise HTTPException(409, "Username unavailable.") from None


@router.post("/auth/login")
def login(body: Credentials, request: Request, session: Database) -> TokenResponse:
    request.app.state.issuance_limits.check("login", request, username=body.username)
    token = service.login(session, body)
    if token is None:
        raise unauthorized()
    return TokenResponse(token=token)


@router.post("/auth/logout", status_code=204)
def logout(session: Database, token: Authenticated) -> Response:
    service.revoke_token(session, token)
    return Response(status_code=204)


@router.post("/eval/token")
def evaluation_token(
    body: ProfileInput, request: Request, session: Database
) -> TokenResponse:
    request.app.state.issuance_limits.check("eval", request)
    return TokenResponse(token=service.create_account(session, body))


def own_profile(session: Session, token: AuthToken, *, lock: bool = False) -> Profile:
    profile = session.get(Profile, token.user_id, with_for_update=lock)
    if profile is None:
        raise HTTPException(404, "Profile unavailable.")
    return profile


@router.get("/profile")
def read_profile(session: Database, token: Authenticated) -> ProfileView:
    return service.profile_view(own_profile(session, token))


@router.patch("/profile")
def update_profile(
    body: ProfilePatch, session: Database, token: Authenticated
) -> ProfileView:
    return service.apply_profile_patch(
        session, own_profile(session, token, lock=True), body
    )
