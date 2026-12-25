from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.app.catalog.models import Dish, Restaurant
from backend.app.commerce import service as cart_ops
from backend.app.commerce.clock import approval_digest, now
from backend.app.commerce.models import BudgetRequest, Cart, CartItem
from backend.app.commerce.schemas import (
    ApproveBudgetInput,
    CartView,
    Constraints,
    EditInput,
    Rejection,
    Success,
)
from backend.app.identity.models import Profile


def save_cart(
    session: Session,
    profile: Profile,
    cart: Cart | None,
    restaurant: Restaurant | None,
    original: cart_ops.Basket,
    basket: cart_ops.Basket,
    constraints: Constraints,
    override: int | None,
) -> CartView:
    """Persist a validated change, preserving the version across empty carts."""
    restaurant_id = restaurant.id if basket else None
    quantities = {key: qty for key, (_, qty) in basket.items()}
    previous = {key: qty for key, (_, qty) in original.items()}
    if (
        quantities == previous
        and constraints == cart_ops._stored(cart)
        and override == (cart.budget_override if cart else None)
        and restaurant_id == (cart.restaurant_id if cart else None)
    ):
        return cart_ops._cart_view(
            cart_ops._policy(profile, cart), cart, restaurant, basket
        )

    if cart is None:
        cart = Cart(user_id=profile.user_id, version=0)
        session.add(cart)
    elif cart.restaurant_id != restaurant_id:
        # The composite FK associates every item with its cart's restaurant.
        session.execute(delete(CartItem).where(CartItem.user_id == profile.user_id))
        previous = {}
    cart.restaurant_id = restaurant_id
    cart.version += 1
    cart.constraints = constraints.model_dump(mode="json")
    cart.budget_override = override
    session.flush()
    for dish_id in previous.keys() - quantities.keys():
        session.delete(session.get(CartItem, (profile.user_id, dish_id)))
    for dish_id, quantity in quantities.items():
        if dish_id not in previous:
            session.add(
                CartItem(
                    user_id=profile.user_id,
                    restaurant_id=restaurant_id,
                    dish_id=dish_id,
                    quantity=quantity,
                )
            )
        elif previous[dish_id] != quantity:
            session.get(CartItem, (profile.user_id, dish_id)).quantity = quantity
    return cart_ops._cart_view(
        cart_ops._policy(profile, cart), cart, restaurant, basket
    )


def reset_cart(session: Session, cart: Cart) -> None:
    session.execute(delete(CartItem).where(CartItem.user_id == cart.user_id))
    cart.restaurant_id = None
    cart.constraints = Constraints().model_dump(mode="json")
    cart.budget_override = None
    cart.version += 1


def _locked_context(session: Session, cart: Cart | None, replacement_id: str | None):
    restaurant_id = cart.restaurant_id if cart else None
    candidate_restaurant = None
    if replacement_id is not None:
        candidate_restaurant = session.scalar(
            select(Dish.restaurant_id).where(Dish.id == replacement_id)
        )
        if candidate_restaurant is None:
            raise cart_ops.Rejected("DISH_NOT_FOUND", "Dish unavailable.")
    ids = {
        value for value in (restaurant_id, candidate_restaurant) if value is not None
    }
    restaurants = (
        {
            row.id: row
            for row in session.scalars(
                select(Restaurant)
                .where(Restaurant.id.in_(ids))
                .order_by(Restaurant.id)
                .with_for_update(read=True)
            )
        }
        if ids
        else {}
    )
    quantities = (
        dict(
            session.execute(
                select(CartItem.dish_id, CartItem.quantity).where(
                    CartItem.user_id == cart.user_id
                )
            ).all()
        )
        if cart
        else {}
    )
    dish_ids = quantities.keys() | (
        {replacement_id} if replacement_id is not None else set()
    )
    dishes = (
        {
            row.id: row
            for row in session.scalars(
                select(Dish)
                .where(Dish.id.in_(dish_ids))
                .order_by(Dish.id)
                .with_for_update(read=True)
            )
        }
        if dish_ids
        else {}
    )
    replacement = dishes.get(replacement_id)
    if replacement_id is not None and (
        replacement is None or replacement.restaurant_id != candidate_restaurant
    ):
        raise cart_ops.Rejected("DISH_NOT_FOUND", "Dish unavailable.")
    return (
        restaurants.get(restaurant_id),
        {key: (dishes[key], qty) for key, qty in quantities.items()},
        replacement,
        restaurants.get(candidate_restaurant),
    )


def _apply_edit(session: Session, profile: Profile, request: EditInput):
    cart = session.get(Cart, profile.user_id, with_for_update=True)
    if request.expected_version != (cart.version if cart else 0):
        raise cart_ops.Rejected(
            "STALE_CART", "The cart has changed. View it before retrying."
        )
    restaurant, original, replacement, replacement_restaurant = _locked_context(
        session, cart, request.replacement_dish_id
    )
    basket = original.copy()
    constraints = cart_ops._stored(cart)
    override = cart.budget_override if cart else None
    operation = request.operation
    if request.dish_id is not None and request.dish_id not in original:
        raise cart_ops.Rejected("DISH_NOT_FOUND", "Dish unavailable in the cart.")
    if operation == "clear":
        basket, constraints, override = {}, Constraints(), None
    elif operation == "replace_cart":
        restaurant, basket = (
            replacement_restaurant,
            {replacement.id: (replacement, request.quantity)},
        )
        constraints, override = request.constraints or Constraints(), None
    elif operation == "remove":
        del basket[request.dish_id]
    else:
        constraints = cart_ops._combine(
            constraints, request.constraints or Constraints()
        )
        if operation == "set_quantity":
            basket[request.dish_id] = (basket[request.dish_id][0], request.quantity)
        elif operation == "swap":
            if restaurant.id != replacement.restaurant_id:
                raise cart_ops.Rejected(
                    "CART_REPLACEMENT_REQUIRED", "A swap must use the same restaurant."
                )
            _, quantity = basket.pop(request.dish_id)
            basket = cart_ops._with_quantity(basket, replacement, quantity)

    if operation in {"set_quantity", "swap", "replace_cart"}:
        if failure := cart_ops._delivery_failure(profile, restaurant):
            return Rejection(error=failure)
        policy = cart_ops.Policy(profile, constraints, override)
        total, eta = cart_ops._basket_totals(
            basket, cart_ops._travel_minutes(profile, restaurant)
        )
        conflicts = cart_ops._basket_conflicts(policy, basket, total, eta)
        if conflicts:
            if operation == "replace_cart":
                return Rejection(error=conflicts[0])
            return cart_ops.reject_candidate(
                session, profile, cart, constraints, conflicts[0], request
            )
    return Success[CartView](
        result=save_cart(
            session, profile, cart, restaurant, original, basket, constraints, override
        )
    )


def edit_cart(session: Session, user_id: UUID, request: EditInput):
    return cart_ops.cart_write(session, user_id, request, "edit", _apply_edit)


def _apply_approval(session: Session, profile: Profile, request: ApproveBudgetInput):
    cart = session.get(Cart, profile.user_id, with_for_update=True)
    pending = session.scalar(
        select(BudgetRequest)
        .where(
            BudgetRequest.digest == approval_digest(request.pending_request_id),
            BudgetRequest.user_id == profile.user_id,
        )
        .with_for_update()
    )
    if pending is None:
        raise cart_ops.Rejected(
            "BUDGET_REQUEST_NOT_FOUND", "Budget request unavailable."
        )
    if pending.expires_at <= now(session):
        raise cart_ops.Rejected("BUDGET_REQUEST_EXPIRED", "The budget request expired.")
    version = cart.version if cart else 0
    if (
        pending.cart_version != version
        or request.expected_version != version
        or pending.profile_revision != profile.revision
    ):
        raise cart_ops.Rejected(
            "STALE_CART", "The cart has changed. Request a new budget decision."
        )
    constraints = cart_ops._stored(cart)
    constraints.max_total = (
        request.new_request_ceiling
        if request.new_request_ceiling is not None
        else pending.proposal["request_ceiling"]
    )
    policy = cart_ops.Policy(profile, constraints, request.new_ceiling)
    if policy.budget < pending.proposal["requested_total"]:
        raise cart_ops.Rejected(
            "BUDGET_EXCEEDED", "The approved ceilings do not cover the proposed total."
        )
    restaurant, basket, _, _ = _locked_context(session, cart, None)
    if pending.expires_at <= now(session):
        raise cart_ops.Rejected("BUDGET_REQUEST_EXPIRED", "The budget request expired.")
    result = save_cart(
        session,
        profile,
        cart,
        restaurant,
        basket,
        basket,
        constraints,
        request.new_ceiling,
    )
    if result.version == version:
        raise cart_ops.Rejected(
            "STALE_CART", "The budget request is no longer applicable."
        )
    return Success[CartView](result=result)


def approve_cart_budget(session: Session, user_id: UUID, request: ApproveBudgetInput):
    return cart_ops.cart_write(
        session, user_id, request, "approve_budget", _apply_approval
    )
