import hashlib
import re
import secrets
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from backend.app.commerce.models import Cart
from backend.app.identity.models import AuthToken, Profile, User
from backend.app.identity.schemas import (
    CITY_CENTERS,
    Address,
    Credentials,
    ProfileInput,
    ProfilePatch,
    ProfileView,
)

TOKEN_LIFETIME = timedelta(hours=24)
BEARER_PATTERN = re.compile(r"Bearer +([A-Za-z0-9_-]{43})", re.IGNORECASE | re.ASCII)
PASSWORDS = PasswordHasher(time_cost=2, memory_cost=19_456, parallelism=1)
DUMMY_PASSWORD_HASH = PASSWORDS.hash(secrets.token_urlsafe(32))


class UsernameUnavailable(ValueError):
    pass


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def _issue_token(session: Session, user_id: UUID) -> str:
    token = secrets.token_urlsafe(32)
    now = datetime.now(UTC)
    session.add(
        AuthToken(
            digest=_digest(token),
            user_id=user_id,
            created_at=now,
            expires_at=now + TOKEN_LIFETIME,
        )
    )
    return token


def _address_fields(city: str, address: Address | None) -> dict:
    if address is not None:
        return {"address_label": address.label, "lat": address.lat, "lng": address.lng}
    lat, lng = CITY_CENTERS[city]
    return {"address_label": f"{city} city center", "lat": lat, "lng": lng}


def create_account(
    session: Session, profile: ProfileInput, credentials: Credentials | None = None
) -> str:
    user_id = uuid4()
    username = credentials.username if credentials else None
    password_hash = (
        PASSWORDS.hash(credentials.password.get_secret_value()) if credentials else None
    )
    result = session.scalar(
        insert(User)
        .values(
            id=user_id,
            username=username,
            password_hash=password_hash,
            is_eval=credentials is None,
            created_at=datetime.now(UTC),
        )
        .on_conflict_do_nothing(index_elements=[User.username])
        .returning(User.id)
    )
    if result is None:
        raise UsernameUnavailable
    session.add(
        Profile(
            user_id=user_id,
            city=profile.city,
            diet=profile.diet,
            allergens=profile.allergens,
            budget=profile.budget,
            revision=1,
            **_address_fields(profile.city, profile.address),
        )
    )
    token = _issue_token(session, user_id)
    session.commit()
    return token


def login(session: Session, credentials: Credentials) -> str | None:
    user = session.scalar(
        select(User).where(User.username == credentials.username, ~User.is_eval)
    )
    password_hash = user.password_hash if user is not None else DUMMY_PASSWORD_HASH
    try:
        PASSWORDS.verify(password_hash, credentials.password.get_secret_value())
    except (InvalidHashError, VerificationError):
        return None
    if user is None:
        return None
    token = _issue_token(session, user.id)
    session.commit()
    return token


def resolve_bearer(session: Session, authorization: str | None) -> AuthToken | None:
    """Resolve a request bearer to its persisted owner for HTTP or MCP."""
    match = BEARER_PATTERN.fullmatch(authorization or "")
    if match is None:
        return None
    return session.scalar(
        select(AuthToken).where(
            AuthToken.digest == _digest(match[1]),
            AuthToken.revoked_at.is_(None),
            AuthToken.expires_at > func.now(),
        )
    )


def revoke_token(session: Session, token: AuthToken) -> None:
    token.revoked_at = datetime.now(UTC)
    session.commit()


def profile_view(profile: Profile) -> ProfileView:
    return ProfileView(
        user_id=profile.user_id,
        city=profile.city,
        diet=profile.diet,
        allergens=profile.allergens,
        budget=profile.budget,
        revision=profile.revision,
        address=Address(label=profile.address_label, lat=profile.lat, lng=profile.lng),
    )


def apply_profile_patch(
    session: Session, profile: Profile, patch: ProfilePatch
) -> ProfileView:
    changes = patch.model_dump(exclude_unset=True, exclude={"address"})
    city = changes.get("city", profile.city)
    if "address" in patch.model_fields_set or city != profile.city:
        changes.update(_address_fields(city, patch.address))
    changes = {
        key: value for key, value in changes.items() if getattr(profile, key) != value
    }
    if changes:
        for key, value in changes.items():
            setattr(profile, key, value)
        profile.revision += 1
        session.execute(
            update(Cart).where(Cart.user_id == profile.user_id).values(version=Cart.version + 1)
        )
    view = profile_view(profile)
    session.commit()
    return view
