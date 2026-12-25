from datetime import UTC, datetime
from hashlib import sha256

from sqlalchemy.orm import Session


def now(session: Session) -> datetime:
    clock = session.info.get("clock")
    return clock() if clock is not None else datetime.now(UTC)


def approval_digest(value: str) -> str:
    return sha256(value.encode("ascii")).hexdigest()
