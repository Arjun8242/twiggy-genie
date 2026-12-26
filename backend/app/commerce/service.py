from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
from json import dumps
from math import asin, ceil, cos, radians, sin, sqrt
from secrets import token_urlsafe
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, defer

from backend.app.catalog.models import Dish, Restaurant
from backend.app.commerce.clock import approval_digest, now
from backend.app.commerce.models import BudgetRequest, Cart, CartAddReplay, CartItem
from backend.app.commerce.schemas import (
    AddInput,
    BudgetDetails,
    CartLine,
    CartView,
    Constraints,
    Discovery,
    DishCard,
    Failure,
    FailureDetails,
    Match,
    MenuInput,
    MenuResult,
    Rejection,
    RestaurantCard,
    SearchInput,
    SearchResult,
    Success,
)
from backend.app.identity.models import Profile

DIETS = ("jain", "veg", "eggetarian", "nonveg")
Basket = dict[str, tuple[Dish, int]]
AddResult = Success[CartView] | Rejection


class Rejected(ValueError):
    def __init__(self, code: str, message: str):
        self.failure = Failure(code=code, message=message)
        super().__init__(message)


def _lower(a: int | None, b: int | None) -> int | None:
    return b if a is None else a if b is None else min(a, b)


def _tightest(*diets):
    return next((diet for diet in DIETS if diet in diets), None)


def _combine(saved: Constraints, requested: Constraints) -> Constraints:
    low = max(
        (v for v in (saved.min_spice, requested.min_spice) if v is not None),
        default=None,
    )
    high = _lower(saved.max_spice, requested.max_spice)
    if low is not None and high is not None and low > high:
        raise Rejected("INVALID_ARGUMENT", "The spice limits conflict.")
    return Constraints(
        diet=_tightest(saved.diet, requested.diet),
        excluded_allergens=sorted(
            set(saved.excluded_allergens) | set(requested.excluded_allergens)
        ),
        max_total=_lower(saved.max_total, requested.max_total),
        max_eta_minutes=_lower(saved.max_eta_minutes, requested.max_eta_minutes),
        min_spice=low,
        max_spice=high,
    )


def _discovery_constraints(filters: Discovery) -> Constraints:
    given = filters.constraints.model_dump()
    for field in ("max_eta_minutes", "min_spice", "excluded_allergens"):
        value = getattr(filters, field)
        if value is None:
            continue
        if field == "excluded_allergens":
            value = sorted(set(value))
        if field in filters.constraints.model_fields_set and given[field] != value:
            raise Rejected("INVALID_ARGUMENT", "A filter has conflicting values.")
        given[field] = value
    if (
        given["min_spice"] is not None
        and given["max_spice"] is not None
        and given["min_spice"] > given["max_spice"]
    ):
        raise Rejected("INVALID_ARGUMENT", "The spice limits conflict.")
    if filters.veg:
        given["diet"] = _tightest(given["diet"], "veg")
    return Constraints(**given)


@dataclass(frozen=True)
class Policy:
    profile: Profile
    constraints: Constraints
    budget_override: int | None = None

    @property
    def diet(self):
        return _tightest(self.profile.diet, self.constraints.diet)

    @property
    def allergens(self):
        return sorted(
            set(self.profile.allergens) | set(self.constraints.excluded_allergens)
        )

    @property
    def budget(self):
        ceiling = (
            self.profile.budget
            if self.budget_override is None
            else self.budget_override
        )
        return _lower(ceiling, self.constraints.max_total)

    def dish_failure(self, dish: Dish) -> Failure | None:
        details = FailureDetails(dish_id=dish.id)
        diet = self.diet
        eligible = dish.veg_type in ("veg", "egg", "nonveg") and (
            diet == "nonveg"
            or (diet == "eggetarian" and dish.veg_type in ("veg", "egg"))
            or (dish.veg_type == "veg" and (diet == "veg" or dish.jain_friendly))
        )
        if not eligible:
            return Failure(
                code="DIET_CONFLICT",
                message="A dish conflicts with the active diet.",
                details=details,
            )
        if set(dish.allergens).intersection(self.allergens):
            return Failure(
                code="ALLERGEN_CONFLICT",
                message="A dish contains an excluded allergen.",
                details=details,
            )
        lo, hi = self.constraints.min_spice, self.constraints.max_spice
        if (lo is not None and dish.spice_level < lo) or (
            hi is not None and dish.spice_level > hi
        ):
            return Failure(
                code="SPICE_CONFLICT",
                message="A dish conflicts with the active spice limits.",
                details=details,
            )
        return None


def _travel_minutes(profile: Profile, restaurant: Restaurant) -> int:
    lat1, lat2 = radians(profile.lat), radians(restaurant.lat)
    dlat = lat2 - lat1
    dlng = radians(restaurant.lng - profile.lng)
    haversine = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlng / 2) ** 2
    return ceil(3 * 2 * 6371 * asin(sqrt(min(1, haversine))))


def _delivery_failure(profile: Profile, restaurant: Restaurant) -> Failure | None:
    if restaurant.city != profile.city:
        return Failure(
            code="CITY_CONFLICT", message="The restaurant is outside the delivery city."
        )
    if not restaurant.is_open:
        return Failure(code="RESTAURANT_CLOSED", message="The restaurant is closed.")
    return None


def _basket_totals(basket: Basket, travel: int) -> tuple[int, int | None]:
    if not basket:
        return 0, None
    return (
        sum(dish.price * quantity for dish, quantity in basket.values()),
        max(dish.prep_minutes for dish, _ in basket.values()) + travel,
    )


def _basket_conflicts(
    policy: Policy, basket: Basket, total: int, eta: int | None
) -> list[Failure]:
    failures = [
        failure for dish, _ in basket.values() if (failure := policy.dish_failure(dish))
    ]
    if len(basket) > 25 or sum(quantity for _, quantity in basket.values()) > 100:
        failures.append(
            Failure(
                code="QUANTITY_LIMIT",
                message="A cart can hold at most 25 lines and 100 units.",
            )
        )
    ceiling = policy.constraints.max_eta_minutes
    if eta is not None and ceiling is not None and eta > ceiling:
        failures.append(
            Failure(
                code="ETA_CONFLICT", message="The cart exceeds the delivery time limit."
            )
        )
    # A higher budget can help only after all other constraints pass.
    if total > policy.budget:
        failures.append(
            Failure(
                code="BUDGET_EXCEEDED",
                message="The cart exceeds the active budget.",
                details=FailureDetails(
                    requested_total=total, current_ceiling=policy.budget
                ),
            )
        )
    return failures


def _profile(session: Session, user_id: UUID, *, write: bool = False) -> Profile:
    # This owner row also serializes first additions before a cart row exists.
    profile = session.get(
        Profile, user_id, with_for_update=True if write else {"read": True}
    )
    if profile is None:
        raise Rejected("PROFILE_UNAVAILABLE", "Profile unavailable.")
    return profile


def _stored(cart: Cart | None) -> Constraints:
    return Constraints.model_validate(cart.constraints) if cart else Constraints()


def _policy(
    profile: Profile, cart: Cart | None, constraints: Constraints | None = None
) -> Policy:
    return Policy(
        profile,
        constraints if constraints is not None else _stored(cart),
        cart.budget_override if cart else None,
    )


def _items(session: Session, cart: Cart | None, *, lock: bool = False) -> Basket:
    if cart is None:
        return {}
    statement = (
        select(Dish, CartItem.quantity)
        .join(CartItem, CartItem.dish_id == Dish.id)
        .where(CartItem.user_id == cart.user_id)
        .order_by(Dish.id)
    )
    if lock:
        statement = statement.with_for_update(read=True, of=Dish)
    rows = session.execute(statement)
    return {dish.id: (dish, quantity) for dish, quantity in rows}


def _cart_view(
    policy: Policy, cart: Cart | None, restaurant: Restaurant | None, basket: Basket
) -> CartView:
    travel = _travel_minutes(policy.profile, restaurant) if restaurant else 0
    total, eta = _basket_totals(basket, travel)
    conflicts = _basket_conflicts(policy, basket, total, eta)
    if (
        basket
        and restaurant is not None
        and (failure := _delivery_failure(policy.profile, restaurant))
    ):
        conflicts.insert(0, failure)
    return CartView(
        version=cart.version if cart else 0,
        restaurant_id=cart.restaurant_id if cart else None,
        items=[
            CartLine(
                dish_id=dish.id,
                name=dish.name,
                quantity=quantity,
                unit_price=dish.price,
                line_total=dish.price * quantity,
            )
            for dish, quantity in (basket[dish_id] for dish_id in sorted(basket))
        ],
        total=total,
        eta_minutes=eta,
        constraints=policy.constraints,
        effective_diets=[policy.diet],
        effective_allergens=policy.allergens,
        effective_max_total=policy.budget,
        conflicts=conflicts,
    )


def view_cart(session: Session, user_id: UUID) -> CartView:
    profile = _profile(session, user_id)
    cart = session.get(Cart, user_id)
    restaurant = (
        session.get(Restaurant, cart.restaurant_id)
        if cart and cart.restaurant_id
        else None
    )
    return _cart_view(_policy(profile, cart), cart, restaurant, _items(session, cart))


def _with_quantity(basket: Basket, dish: Dish, quantity: int) -> Basket:
    previous = basket[dish.id][1] if dish.id in basket else 0
    return {**basket, dish.id: (dish, previous + quantity)}


def _apply_add(session: Session, profile: Profile, request: AddInput) -> AddResult:
    cart = session.get(Cart, profile.user_id, with_for_update=True)
    version = cart.version if cart else 0
    if request.expected_version is not None and request.expected_version != version:
        raise Rejected("STALE_CART", "The cart has changed. View it before retrying.")
    restaurant_id = session.scalar(
        select(Dish.restaurant_id).where(Dish.id == request.dish_id)
    )
    if restaurant_id is None:
        raise Rejected("DISH_NOT_FOUND", "Dish unavailable.")
    restaurant = session.get(Restaurant, restaurant_id, with_for_update={"read": True})
    if restaurant is None:
        raise Rejected("RESTAURANT_NOT_FOUND", "Restaurant unavailable.")
    if failure := _delivery_failure(profile, restaurant):
        return Rejection(error=failure)
    if cart and cart.restaurant_id is not None and cart.restaurant_id != restaurant_id:
        raise Rejected(
            "CART_REPLACEMENT_REQUIRED",
            "The cart contains items from another restaurant.",
        )
    quantities = dict(
        session.execute(
            select(CartItem.dish_id, CartItem.quantity).where(
                CartItem.user_id == profile.user_id
            )
        ).all()
    )
    dishes = session.scalars(
        select(Dish)
        .where(Dish.id.in_(quantities.keys() | {request.dish_id}))
        .order_by(Dish.id)
        .with_for_update(read=True)
    ).all()
    by_id = {dish.id: dish for dish in dishes}
    if request.dish_id not in by_id or any(
        dish.restaurant_id != restaurant_id for dish in dishes
    ):
        raise Rejected("DISH_NOT_FOUND", "Dish unavailable.")
    constraints = _combine(_stored(cart), request.constraints)
    policy = _policy(profile, cart, constraints)
    basket = _with_quantity(
        {key: (by_id[key], qty) for key, qty in quantities.items()},
        by_id[request.dish_id],
        request.quantity,
    )
    total, eta = _basket_totals(basket, _travel_minutes(profile, restaurant))
    conflicts = _basket_conflicts(policy, basket, total, eta)
    if conflicts:
        return reject_candidate(
            session, profile, cart, constraints, conflicts[0], request
        )

    if cart is None:
        cart = Cart(
            user_id=profile.user_id,
            restaurant_id=restaurant_id,
            version=1,
            constraints=constraints.model_dump(mode="json"),
        )
        session.add(cart)
        session.flush()
    else:
        cart.version += 1
        cart.restaurant_id = restaurant_id
        cart.constraints = constraints.model_dump(mode="json")
    item = session.get(CartItem, (profile.user_id, request.dish_id))
    if item is None:
        session.add(
            CartItem(
                user_id=profile.user_id,
                dish_id=request.dish_id,
                restaurant_id=restaurant_id,
                quantity=request.quantity,
            )
        )
    else:
        item.quantity += request.quantity
    return Success[CartView](result=_cart_view(policy, cart, restaurant, basket))


def reject_candidate(
    session, profile, cart, constraints, failure, request
) -> Rejection:
    if failure.code != "BUDGET_EXCEEDED":
        return Rejection(error=failure)
    token = token_urlsafe(32)
    expires = now(session) + timedelta(minutes=5)
    version = cart.version if cart else 0
    session.add(
        BudgetRequest(
            digest=approval_digest(token),
            user_id=profile.user_id,
            cart_version=version,
            profile_revision=profile.revision,
            expires_at=expires,
            proposal={
                "operation": request.model_dump(
                    mode="json", exclude={"idempotency_key"}
                ),
                "requested_total": failure.details.requested_total,
                "request_ceiling": constraints.max_total,
            },
        )
    )
    return Rejection(
        error=failure.model_copy(
            update={
                "details": BudgetDetails(
                    requested_total=failure.details.requested_total,
                    current_ceiling=failure.details.current_ceiling,
                    pending_request_id=token,
                    cart_version=version,
                    expires_at=expires,
                )
            }
        )
    )


def cart_write(session, user_id, request, operation, apply) -> AddResult:
    profile = _profile(session, user_id, write=True)
    key = request.idempotency_key
    normalized = request.model_dump(mode="json", exclude={"idempotency_key"})
    if operation == "approve_budget":
        normalized["pending_request_id"] = approval_digest(request.pending_request_id)
    if key is not None:
        saved = session.get(CartAddReplay, (user_id, key, operation))
        if saved is not None:
            if saved.request != normalized:
                raise Rejected(
                    "IDEMPOTENCY_CONFLICT",
                    "The key was already used for a different request.",
                )
            if saved.response["outcome"] == "error":
                return Rejection.model_validate(saved.response)
            return Success[CartView].model_validate(saved.response)
    try:
        result = apply(session, profile, request)
    except Rejected as error:
        result = Rejection(error=error.failure)
    if key is not None:
        session.add(
            CartAddReplay(
                user_id=user_id,
                key=key,
                operation=operation,
                request=normalized,
                response=result.model_dump(mode="json"),
            )
        )
    session.commit()
    return result


def add_to_cart(session: Session, user_id: UUID, request: AddInput) -> AddResult:
    return cart_write(session, user_id, request, "add", _apply_add)


def _restaurant_card(profile: Profile, restaurant: Restaurant) -> RestaurantCard:
    return RestaurantCard(
        restaurant_id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        rating=restaurant.rating,
        is_open=restaurant.is_open,
        price_band=restaurant.price_band,
        open_hours=restaurant.open_hours,
        delivery_eligible=_delivery_failure(profile, restaurant) is None,
    )


def _normalized(value: str) -> str:
    return " ".join(value.casefold().split())


def _dish_filters(filters: Discovery):
    if filters.max_price is not None:
        yield Dish.price <= filters.max_price
    if filters.min_dish_rating is not None:
        yield Dish.rating >= filters.min_dish_rating


def _matching_dishes(
    restaurant: Restaurant,
    dishes: list[Dish],
    policy: Policy,
    filters: Discovery,
    basket: Basket,
) -> list[DishCard]:
    query = _normalized(filters.query or "")
    if (
        filters.cuisine is not None
        and _normalized(filters.cuisine) != _normalized(restaurant.cuisine)
    ) or (filters.min_rating is not None and restaurant.rating < filters.min_rating):
        return []
    restaurant_matches = query in _normalized(restaurant.name) or query in _normalized(
        restaurant.cuisine
    )
    travel = _travel_minutes(policy.profile, restaurant)
    matches = []
    for dish in dishes:
        if not restaurant_matches and query not in _normalized(dish.name):
            continue
        candidate = _with_quantity(basket, dish, filters.quantity)
        total, eta = _basket_totals(candidate, travel)
        if _basket_conflicts(policy, candidate, total, eta):
            continue
        matches.append(
            DishCard(
                dish_id=dish.id,
                restaurant_id=restaurant.id,
                name=dish.name,
                price=dish.price,
                rating=dish.rating,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                allergens=dish.allergens,
                spice_level=dish.spice_level,
                prep_minutes=dish.prep_minutes,
                eta_minutes=dish.prep_minutes + travel,
            )
        )
    return sorted(
        matches, key=lambda dish: (dish.price, dish.eta_minutes, dish.dish_id)
    )


def _search_context(
    request: SearchInput, user_id: UUID, requested: Constraints
) -> bytes:
    return dumps(
        {
            "owner": str(user_id),
            "query": _normalized(request.query or ""),
            "cuisine": _normalized(request.cuisine)
            if request.cuisine is not None
            else None,
            "max_price": request.max_price,
            "min_rating": request.min_rating,
            "min_dish_rating": request.min_dish_rating,
            "quantity": request.quantity,
            "constraints": requested.model_dump(mode="json"),
        },
        sort_keys=True,
    ).encode()


def _search_cursor(context: bytes, restaurant_id: str) -> str:
    return sha256(context + restaurant_id.encode()).hexdigest()


def search_restaurants(
    session: Session, user_id: UUID, request: SearchInput
) -> SearchResult:
    profile = _profile(session, user_id)
    cart = session.get(Cart, user_id)
    basket = _items(session, cart)
    requested = _discovery_constraints(request)
    constraints = _combine(_stored(cart), requested)
    statement = (
        select(Restaurant, Dish)
        .join(Dish, Dish.restaurant_id == Restaurant.id)
        .options(defer(Restaurant.description, raiseload=True))
        .where(
            Restaurant.city == profile.city,
            Restaurant.is_open.is_(True),
            *_dish_filters(request),
        )
    )
    if request.min_rating is not None:
        statement = statement.where(Restaurant.rating >= request.min_rating)
    grouped: dict[str, tuple[Restaurant, list[Dish]]] = {}
    for restaurant, dish in session.execute(statement):
        grouped.setdefault(restaurant.id, (restaurant, []))[1].append(dish)
    results = []
    for restaurant, dishes in grouped.values():
        replace = (
            cart is not None
            and cart.restaurant_id is not None
            and restaurant.id != cart.restaurant_id
        )
        policy = _policy(profile, None if replace else cart, constraints)
        matching = _matching_dishes(
            restaurant, dishes, policy, request, {} if replace else basket
        )
        if matching:
            match = Match(
                restaurant=_restaurant_card(profile, restaurant),
                matching_dishes=matching[:10],
                requires_cart_replacement=replace,
                matching_dish_count=len(matching),
            )
            results.append((min(dish.eta_minutes for dish in matching), match))
    results.sort(
        key=lambda entry: (
            -entry[1].restaurant.rating,
            entry[0],
            entry[1].restaurant.restaurant_id,
        )
    )
    matches = [match for _, match in results]
    context = _search_context(request, user_id, requested)
    if request.cursor is not None:
        for index, match in enumerate(matches):
            if request.cursor == _search_cursor(
                context, match.restaurant.restaurant_id
            ):
                matches = matches[index + 1 :]
                break
        else:
            raise Rejected("INVALID_ARGUMENT", "The search cursor is no longer valid.")
    return SearchResult(
        restaurants=matches[:10],
        next_cursor=(
            _search_cursor(context, matches[9].restaurant.restaurant_id)
            if len(matches) > 10
            else None
        ),
    )


def get_menu(session: Session, user_id: UUID, request: MenuInput) -> MenuResult:
    profile = _profile(session, user_id)
    restaurant = session.get(
        Restaurant,
        request.restaurant_id,
        options=[defer(Restaurant.description, raiseload=True)],
    )
    if restaurant is None:
        raise Rejected("RESTAURANT_NOT_FOUND", "Restaurant unavailable.")
    cart = session.get(Cart, user_id)
    basket = (
        _items(session, cart) if cart and cart.restaurant_id == restaurant.id else {}
    )
    replacement = (
        cart and cart.restaurant_id is not None and cart.restaurant_id != restaurant.id
    )
    policy = _policy(
        profile,
        None if replacement else cart,
        _combine(_stored(cart), _discovery_constraints(request.filters)),
    )
    dishes = list(
        session.scalars(
            select(Dish).where(
                Dish.restaurant_id == restaurant.id, *_dish_filters(request.filters)
            )
        )
    )
    filters = request.filters
    if request.less_spicy_than is not None:
        if request.less_spicy_than not in basket:
            raise Rejected("DISH_NOT_FOUND", "Dish unavailable in the cart.")
        original, quantity = basket.pop(request.less_spicy_than)
        filters = filters.model_copy(update={"quantity": quantity})
        dishes = [dish for dish in dishes if dish.spice_level < original.spice_level]
    return MenuResult(
        restaurant=_restaurant_card(profile, restaurant),
        dishes=_matching_dishes(restaurant, dishes, policy, filters, basket),
    )
