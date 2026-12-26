from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from sqlalchemy import select

from backend.app.commerce.clock import approval_digest, now
from backend.app.commerce.fulfillment import track_order
from backend.app.commerce.models import BudgetRequest, Order, OrderPreview
from backend.app.commerce.schemas import OrderInput
from backend.app.commerce.service import view_cart
from backend.app.config import ROOT
from backend.app.identity.routes import Authenticated, Database, own_profile

router = APIRouter()


@router.get("/", include_in_schema=False)
def home():
    return FileResponse(
        ROOT / "frontend/index.html",
        headers={
            "Content-Security-Policy": "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
            "Referrer-Policy": "no-referrer",
        },
    )


def current_reply(db, pending, profile, version):
    if not pending:
        return None
    if pending.kind == "budget":
        row = db.get(
            BudgetRequest, approval_digest(pending.arguments["pending_request_id"])
        )
    else:
        row = db.get(
            OrderPreview, approval_digest(pending.arguments["confirmation_id"])
        )
        if (
            not row
            or row.superseded
            or bool(row.challenge) != (pending.kind == "second")
        ):
            return None
    if (
        row
        and row.user_id == profile.user_id
        and row.cart_version == version
        and row.profile_revision == profile.revision
        and row.expires_at > now(db)
    ):
        return pending.turn
    return None


@router.get("/api/state")
def state(
    request: Request,
    token: Authenticated,
    db: Database,
    conversation_id: UUID | None = None,
):
    pending = None
    if conversation_id:
        chat = request.app.state.genie_conversations.get(conversation_id)
        if (
            not chat
            or chat.owner != token.user_id
            or chat.session_digest != token.digest
        ):
            raise HTTPException(404, "Conversation unavailable.")
        pending = chat.pending
    db.info["clock"] = request.app.state.clock
    profile = own_profile(db, token)
    cart = view_cart(db, token.user_id)
    latest = db.scalar(
        select(Order)
        .where(Order.user_id == token.user_id)
        .order_by(Order.created_at.desc())
        .limit(1)
    )
    tracking = (
        track_order(db, token.user_id, OrderInput(order_id=latest.id))
        if latest
        else None
    )
    return {
        "cart": cart,
        "revision": profile.revision,
        "approval": current_reply(db, pending, profile, cart.version),
        "tracking": tracking,
        "order_total": latest.snapshot["cart"]["total"] if latest else None,
    }
