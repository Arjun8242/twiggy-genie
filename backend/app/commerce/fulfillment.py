from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from logging import getLogger
from math import ceil
from uuid import UUID

import anyio
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from backend.app.commerce.clock import now
from backend.app.commerce.models import Order, OrderEvent
from backend.app.commerce.schemas import Cancellation, EventView, OrderInput, Tracking
from backend.app.commerce.service import Rejected

logger = getLogger(__name__)
STAGES = ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")
CANCELLABLE = frozenset(STAGES[:2])
FRACTIONS = (0, 10, 20, 60, 100)


def stage_at(placed_at: datetime, eta_minutes: int, stage: int) -> datetime:
    seconds = max(4, eta_minutes * 60)
    return placed_at.astimezone(UTC) + timedelta(
        seconds=max(stage, (seconds * FRACTIONS[stage] + 99) // 100)
    )


def add_event(
    session: Session, order: Order, event_id: int, timestamp: datetime
) -> None:
    session.add(
        OrderEvent(
            order_id=order.id,
            event_id=event_id,
            status=order.status,
            timestamp=timestamp,
        )
    )


def advance_due(engine: Engine, clock: Callable[[], datetime] | None = None) -> None:
    with Session(engine, info={"clock": clock}) as session, session.begin():
        current_time = now(session)
        due = session.scalars(
            select(Order)
            .where(Order.next_transition_at <= current_time)
            .order_by(Order.next_transition_at, Order.id)
            .limit(100)
            .with_for_update(skip_locked=True)
        )
        for order in due:
            stage = STAGES.index(order.status)
            while (
                order.next_transition_at is not None
                and order.next_transition_at <= current_time
            ):
                timestamp = order.next_transition_at
                stage += 1
                order.status = STAGES[stage]
                order.next_transition_at = (
                    stage_at(
                        order.created_at,
                        order.snapshot["cart"]["eta_minutes"],
                        stage + 1,
                    )
                    if stage + 1 < len(STAGES)
                    else None
                )
                add_event(session, order, stage + 1, timestamp)


async def run_simulator(
    engine: Engine, clock: Callable[[], datetime] | None, interval: float
) -> None:
    while True:
        try:
            await run_in_threadpool(advance_due, engine, clock)
        except SQLAlchemyError:
            logger.error("Order simulator database operation failed")
        await anyio.sleep(interval)


def _order(session: Session, user_id: UUID, order_id: str, *, lock: bool) -> Order:
    statement = select(Order).where(Order.id == order_id, Order.user_id == user_id)
    order = session.scalar(
        statement.with_for_update() if lock else statement.with_for_update(read=True)
    )
    if order is None:
        raise Rejected("ORDER_NOT_FOUND", "Order unavailable.")
    return order


def track_order(session: Session, user_id: UUID, request: OrderInput) -> Tracking:
    order = _order(session, user_id, request.order_id, lock=False)
    events = session.scalars(
        select(OrderEvent)
        .where(OrderEvent.order_id == order.id)
        .order_by(OrderEvent.event_id)
    )
    if order.status == "CANCELLED":
        remaining = None
    elif order.status == "DELIVERED":
        remaining = 0
    else:
        remaining = max(
            0, ceil((order.delivery_at - now(session)).total_seconds() / 60)
        )
    return Tracking(
        order_id=order.id,
        status=order.status,
        eta_minutes=remaining,
        events=[
            EventView(event_id=row.event_id, status=row.status, timestamp=row.timestamp)
            for row in events
        ],
        can_cancel=order.status in CANCELLABLE,
    )


def cancel_order(session: Session, user_id: UUID, request: OrderInput) -> Cancellation:
    order = _order(session, user_id, request.order_id, lock=True)
    if order.status == "CANCELLED":
        return Cancellation(order_id=order.id, cancelled_at=order.cancelled_at)
    if order.status not in CANCELLABLE:
        raise Rejected(
            "CANCELLATION_NOT_ALLOWED", "The order can no longer be cancelled."
        )
    event_id = STAGES.index(order.status) + 2
    timestamp = now(session)
    order.status = "CANCELLED"
    order.cancelled_at = timestamp
    order.next_transition_at = None
    add_event(session, order, event_id, timestamp)
    result = Cancellation(order_id=order.id, cancelled_at=timestamp)
    session.commit()
    return result
