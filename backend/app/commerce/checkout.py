from datetime import datetime, timedelta
from secrets import compare_digest, token_urlsafe
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.catalog.models import Restaurant
from backend.app.commerce import service as cart_ops
from backend.app.commerce.clock import approval_digest, now
from backend.app.commerce.edits import reset_cart
from backend.app.commerce.fulfillment import add_event, stage_at
from backend.app.commerce.models import Cart, Order, OrderPreview
from backend.app.commerce.schemas import (
    AlreadyCompleted,
    NextApproval,
    PlaceInput,
    PreviewInput,
    PreviewView,
    Receipt,
    SecondApproval,
    Success,
)
from backend.app.identity.models import Profile

SECOND_APPROVAL_LIMIT = 2000


def _quote(session: Session, profile: Profile, cart: Cart | None):
    if cart is None or cart.restaurant_id is None:
        raise cart_ops.Rejected(
            "EMPTY_CART", "Add an item before requesting a preview."
        )
    restaurant = session.get(
        Restaurant, cart.restaurant_id, with_for_update={"read": True}
    )
    basket = cart_ops._items(session, cart, lock=True)
    if not basket:
        raise cart_ops.Rejected(
            "EMPTY_CART", "Add an item before requesting a preview."
        )
    view = cart_ops._cart_view(
        cart_ops._policy(profile, cart), cart, restaurant, basket
    )
    if view.conflicts:
        failure = view.conflicts[0]
        raise cart_ops.Rejected(failure.code, failure.message)
    card = cart_ops._restaurant_card(profile, restaurant)
    snapshot = {
        "cart": view.model_dump(mode="json"),
        "restaurant": card.model_dump(mode="json"),
        "restaurant_coordinates": [restaurant.lat, restaurant.lng],
        "destination": {
            "city": profile.city,
            "label": profile.address_label,
            "lat": profile.lat,
            "lng": profile.lng,
        },
        "eligibility": [
            {
                "dish_id": dish.id,
                "veg_type": dish.veg_type,
                "jain_friendly": dish.jain_friendly,
                "allergens": sorted(dish.allergens),
                "spice": dish.spice_level,
                "prep": dish.prep_minutes,
            }
            for dish, _ in basket.values()
        ],
    }
    return view, card, snapshot


def preview_order(
    session: Session, user_id: UUID, request: PreviewInput
) -> PreviewView:
    profile = cart_ops._profile(session, user_id, write=True)
    cart = session.get(Cart, user_id, with_for_update=True)
    if request.expected_version is not None and request.expected_version != (
        cart.version if cart else 0
    ):
        raise cart_ops.Rejected(
            "STALE_CART", "The cart has changed. View it before retrying."
        )
    previous = session.scalars(
        select(OrderPreview)
        .where(
            OrderPreview.user_id == user_id,
            ~OrderPreview.superseded,
            OrderPreview.expires_at > now(session),
        )
        .order_by(OrderPreview.digest)
        .with_for_update()
    ).all()
    view, restaurant, snapshot = _quote(session, profile, cart)
    token = token_urlsafe(32)
    expiry = now(session) + timedelta(minutes=5)
    for old in previous:
        old.superseded = True
    session.add(
        OrderPreview(
            digest=approval_digest(token),
            user_id=user_id,
            cart_version=cart.version,
            profile_revision=profile.revision,
            snapshot=snapshot,
            expires_at=expiry,
            superseded=False,
        )
    )
    result = PreviewView(
        cart=view,
        restaurant=restaurant,
        destination_label=profile.address_label,
        confirmation_id=token,
        expires_at=expiry,
        requires_second_approval=view.total > SECOND_APPROVAL_LIMIT,
    )
    session.commit()
    return result


def _receipt(order: Order) -> Receipt:
    return Receipt(
        order_id=order.id,
        total=order.snapshot["cart"]["total"],
        created_at=order.created_at,
    )


def _commit_approval(session: Session, expires_at: datetime) -> None:
    # Inserts and updates can wait on locks after the quote was checked.
    session.flush()
    if expires_at <= now(session):
        session.rollback()
        raise cart_ops.Rejected(
            "CONFIRMATION_EXPIRED", "The preview expired. Request a new preview."
        )
    session.commit()


def place_order(session: Session, user_id: UUID, request: PlaceInput):
    profile = cart_ops._profile(session, user_id, write=True)
    cart = session.get(Cart, user_id, with_for_update=True)
    preview = session.scalar(
        select(OrderPreview)
        .where(
            OrderPreview.digest == approval_digest(request.confirmation_id),
            OrderPreview.user_id == user_id,
        )
        .with_for_update()
    )
    if preview is None:
        raise cart_ops.Rejected("CONFIRMATION_NOT_FOUND", "Confirmation unavailable.")
    total = preview.snapshot["cart"]["total"]
    high_value = total > SECOND_APPROVAL_LIMIT
    proof = request.challenge_id
    if proof is not None and (
        not high_value
        or preview.challenge is None
        or not compare_digest(proof, preview.challenge)
    ):
        raise cart_ops.Rejected(
            "CHALLENGE_MISMATCH", "The second approval does not match."
        )
    order = session.scalar(
        select(Order).where(
            Order.confirmation_digest == preview.digest, Order.user_id == user_id
        )
    )
    if order is not None:
        if high_value and proof is None:
            return AlreadyCompleted(result=_receipt(order))
        return Success[Receipt](result=_receipt(order))
    if preview.expires_at <= now(session):
        raise cart_ops.Rejected(
            "CONFIRMATION_EXPIRED", "The preview expired. Request a new preview."
        )
    if (
        preview.superseded
        or cart is None
        or cart.version != preview.cart_version
        or profile.revision != preview.profile_revision
    ):
        raise cart_ops.Rejected(
            "STALE_PREVIEW", "The order details changed. Request a new preview."
        )
    try:
        view, _, snapshot = _quote(session, profile, cart)
        if snapshot != preview.snapshot:
            raise cart_ops.Rejected("STALE_PREVIEW", "The order details changed.")
    except cart_ops.Rejected:
        preview.superseded = True
        session.commit()
        raise cart_ops.Rejected(
            "STALE_PREVIEW", "The order details changed. Request a new preview."
        ) from None
    placed_at = now(session)
    if preview.expires_at <= placed_at:
        raise cart_ops.Rejected(
            "CONFIRMATION_EXPIRED", "The preview expired. Request a new preview."
        )
    if high_value and proof is None:
        if preview.challenge is None:
            preview.challenge = token_urlsafe(32)
        result = SecondApproval(
            result=NextApproval(
                total=total,
                challenge_id=preview.challenge,
                expires_at=preview.expires_at,
            )
        )
        _commit_approval(session, preview.expires_at)
        return result

    order = Order(
        id=uuid4().hex,
        user_id=user_id,
        confirmation_digest=preview.digest,
        snapshot=snapshot,
        status="PLACED",
        created_at=placed_at,
        delivery_at=stage_at(placed_at, view.eta_minutes, 4),
        next_transition_at=stage_at(placed_at, view.eta_minutes, 1),
    )
    session.add(order)
    session.flush()
    add_event(session, order, 1, placed_at)
    reset_cart(session, cart)
    result = Success[Receipt](result=_receipt(order))
    _commit_approval(session, preview.expires_at)
    return result
