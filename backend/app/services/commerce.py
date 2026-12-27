from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.allergens import normalize_allergens
from app.services.dish_safety import dish_violations
from app.core.config import get_settings
from app.models.commerce import Cart, CartItem, Dish, DishAllergen, Order, OrderItem, OrderStatusEvent, Restaurant
from app.models.identity import Address, ProfileAllergen, User, UserProfile
from app.models.order_confirmation import HighValueAcknowledgement, OrderConfirmation
from app.services.restaurants import calculate_eta, city_centroid, restaurant_accepts_orders

ORDER_FLOW = ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")
HIGH_VALUE_LIMIT = 2000


class CommerceError(Exception):
    def __init__(self, status_code: int, detail: str, code: str = "commerce_error") -> None:
        self.status_code = status_code
        self.detail = detail
        self.code = code
        super().__init__(detail)


@dataclass(frozen=True)
class CartLine:
    item: CartItem
    dish: Dish
    violations: list[str]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    # SQLite loses timezone metadata on read. PostgreSQL returns aware timestamps.
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _digest(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _opaque_id() -> str:
    return secrets.token_urlsafe(32)


def _require_profile(db: Session, user_id: str) -> UserProfile:
    profile = db.get(UserProfile, user_id)
    if profile is None:
        raise CommerceError(409, "Set up a dietary profile before managing a cart", "profile_required")
    return profile


def _lock_cart_for_write(db: Session, user_id: str) -> Cart | None:
    # A write lock on the parent serializes cart mutations on PostgreSQL and
    # SQLite, where SELECT FOR UPDATE alone has no effect.
    db.execute(update(Cart).where(Cart.user_id == user_id).values(version=Cart.version, updated_at=Cart.updated_at))
    return db.scalar(select(Cart).where(Cart.user_id == user_id).execution_options(populate_existing=True))


def _get_or_create_cart(db: Session, user_id: str) -> Cart:
    cart = _lock_cart_for_write(db, user_id)
    if cart is None:
        cart = Cart(id=str(uuid.uuid4()), user_id=user_id, version=0)
        db.add(cart)
        db.flush()
    return cart


def _cart_lines(db: Session, cart: Cart) -> list[CartLine]:
    rows = db.execute(
        select(CartItem, Dish).join(Dish, Dish.id == CartItem.dish_id)
        .where(CartItem.cart_id == cart.id).order_by(Dish.id)
    ).all()
    return [CartLine(item=item, dish=dish, violations=[]) for item, dish in rows]


def _dish_allergens(db: Session, dish_id: str) -> list[str]:
    return list(db.scalars(select(DishAllergen.allergen).where(DishAllergen.dish_id == dish_id)).all())


def _line_violations(db: Session, profile: UserProfile, dish: Dish) -> list[str]:
    profile_tokens = normalize_allergens(
        list(db.scalars(select(ProfileAllergen.allergen).where(ProfileAllergen.user_id == profile.user_id)).all())
    )
    tokens = _dish_allergens(db, dish.id) if profile_tokens else []
    return dish_violations(profile.diet, profile_tokens, dish, tokens)


def _restaurant_for_cart(db: Session, cart: Cart, lines: list[CartLine]) -> Restaurant:
    restaurant_ids = {line.dish.restaurant_id for line in lines}
    if len(restaurant_ids) != 1:
        raise CommerceError(409, "A cart can contain items from only one restaurant", "mixed_restaurants")
    restaurant_id = next(iter(restaurant_ids))
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise CommerceError(404, "Restaurant not found", "restaurant_not_found")
    return restaurant


def _assert_available(restaurant: Restaurant, at: datetime | None = None) -> None:
    if not restaurant_accepts_orders(restaurant, at):
        raise CommerceError(409, "Restaurant is closed or outside its operating hours", "restaurant_closed")


def _fingerprint(cart: Cart, lines: list[CartLine]) -> tuple[str, int]:
    canonical = [
        {"dish_id": line.dish.id, "quantity": line.item.quantity, "unit_price": line.item.unit_price}
        for line in lines
    ]
    total = sum(entry["quantity"] * entry["unit_price"] for entry in canonical)
    body = {
        "cart_id": cart.id,
        "version": cart.version,
        "restaurant_id": lines[0].dish.restaurant_id if lines else None,
        "items": canonical,
        "total": total,
    }
    return _digest(json.dumps(body, sort_keys=True, separators=(",", ":"))), total


def _validated_lines(db: Session, profile: UserProfile, lines: list[CartLine]) -> list[CartLine]:
    output = []
    for line in lines:
        violations = _line_violations(db, profile, line.dish)
        output.append(CartLine(line.item, line.dish, violations))
    return output


def _cart_violations(lines: list[CartLine]) -> list[str]:
    return [f"{line.dish.id}:{violation}" for line in lines for violation in line.violations]


def _line_response(line: CartLine) -> dict[str, object]:
    return {
        "dish_id": line.dish.id,
        "dish_name": line.dish.name,
        "restaurant_id": line.dish.restaurant_id,
        "quantity": line.item.quantity,
        "unit_price": line.item.unit_price,
        "line_total": line.item.quantity * line.item.unit_price,
        "violations": line.violations,
    }


def _ensure_safe(lines: list[CartLine]) -> None:
    violations = _cart_violations(lines)
    if violations:
        raise CommerceError(409, "Cart violates dietary or allergen restrictions: " + "; ".join(violations), "cart_unsafe")


def _touch_cart(cart: Cart) -> None:
    cart.version += 1
    cart.updated_at = utcnow()


def add_to_cart(db: Session, user: User, dish_id: str, quantity: int) -> Cart:
    profile = _require_profile(db, user.id)
    dish = db.get(Dish, dish_id)
    if dish is None:
        raise CommerceError(404, "Dish not found", "dish_not_found")
    violations = _line_violations(db, profile, dish)
    if violations:
        raise CommerceError(409, "Dish violates dietary or allergen restrictions: " + "; ".join(violations), "dish_unsafe")
    restaurant = db.get(Restaurant, dish.restaurant_id)
    if restaurant is None:
        raise CommerceError(404, "Restaurant not found", "restaurant_not_found")
    _assert_available(restaurant)
    cart = _get_or_create_cart(db, user.id)
    existing_lines = _cart_lines(db, cart)
    if existing_lines and any(line.dish.restaurant_id != dish.restaurant_id for line in existing_lines):
        raise CommerceError(409, "A cart can contain items from only one restaurant", "mixed_restaurants")
    item = db.scalar(select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish.id))
    if item is None:
        item = CartItem(cart_id=cart.id, dish_id=dish.id, quantity=quantity, unit_price=dish.price)
        db.add(item)
    else:
        if item.quantity + quantity > 99:
            raise CommerceError(422, "Cart item quantity cannot exceed 99", "quantity_limit")
        item.quantity += quantity
        item.unit_price = dish.price
    _touch_cart(cart)
    db.commit()
    db.refresh(cart)
    return cart


def update_cart_item(db: Session, user: User, dish_id: str, quantity: int) -> Cart:
    profile = _require_profile(db, user.id)
    cart = _lock_cart_for_write(db, user.id)
    if cart is None:
        raise CommerceError(404, "Cart item not found", "cart_item_not_found")
    item = db.scalar(select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish_id))
    if item is None:
        raise CommerceError(404, "Cart item not found", "cart_item_not_found")
    dish = db.get(Dish, dish_id)
    if dish is None:
        raise CommerceError(404, "Dish not found", "dish_not_found")
    violations = _line_violations(db, profile, dish)
    if violations:
        raise CommerceError(409, "Dish violates dietary or allergen restrictions: " + "; ".join(violations), "dish_unsafe")
    restaurant = db.get(Restaurant, dish.restaurant_id)
    if restaurant is None:
        raise CommerceError(404, "Restaurant not found", "restaurant_not_found")
    _assert_available(restaurant)
    item.quantity = quantity
    item.unit_price = dish.price
    _touch_cart(cart)
    db.commit()
    db.refresh(cart)
    return cart


def remove_cart_item(db: Session, user: User, dish_id: str) -> Cart:
    cart = _lock_cart_for_write(db, user.id)
    if cart is None:
        raise CommerceError(404, "Cart item not found", "cart_item_not_found")
    item = db.scalar(select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish_id))
    if item is None:
        raise CommerceError(404, "Cart item not found", "cart_item_not_found")
    db.delete(item)
    _touch_cart(cart)
    db.commit()
    db.refresh(cart)
    return cart


def decrement_cart_item(db: Session, user: User, dish_id: str, expected_version: int) -> dict[str, object]:
    cart = _lock_cart_for_write(db, user.id)
    if cart is None:
        raise CommerceError(404, "Cart item not found", "cart_item_not_found")
    if cart.version != expected_version:
        raise CommerceError(409, "Cart changed. Review the updated cart before trying again.", "cart_stale")
    item = db.scalar(select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish_id))
    if item is None or item.quantity < 1:
        raise CommerceError(404, "Cart item not found", "cart_item_not_found")
    if item.quantity == 1:
        db.delete(item)
    else:
        item.quantity -= 1
    _touch_cart(cart)
    db.flush()
    result = view_cart(db, user)
    db.commit()
    return result


def view_cart(db: Session, user: User) -> dict[str, object]:
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    if cart is None:
        return {"cart_id": None, "cart_version": None, "restaurant_id": None, "items": [], "total": 0, "is_valid": True, "violations": []}
    profile = _require_profile(db, user.id)
    lines = _validated_lines(db, profile, _cart_lines(db, cart))
    restaurant_id = lines[0].dish.restaurant_id if lines else None
    violations = _cart_violations(lines)
    if lines:
        restaurant = db.get(Restaurant, restaurant_id)
        if restaurant is None or not restaurant_accepts_orders(restaurant):
            violations.append("restaurant_closed")
    total = sum(line.item.quantity * line.item.unit_price for line in lines)
    return {
        "cart_id": cart.id, "cart_version": cart.version, "restaurant_id": restaurant_id,
        "items": [_line_response(line) for line in lines], "total": total,
        "is_valid": not violations, "violations": violations,
    }


def _delivery_target(db: Session, user: User, profile: UserProfile, restaurant: Restaurant) -> tuple[dict[str, object], float | None, float | None, str, bool]:
    address = db.scalar(
        select(Address).where(Address.user_id == user.id, Address.is_default.is_(True)).order_by(Address.id).limit(1)
    )
    if address is None:
        address = db.scalar(select(Address).where(Address.user_id == user.id).order_by(Address.id).limit(1))
    if address is not None:
        snapshot: dict[str, object] = {
            "address_id": address.id,
            "label": address.label,
            "address_text": address.address_text,
            "city": address.city,
            "latitude": address.latitude,
            "longitude": address.longitude,
            "is_fallback_address": False,
        }
        return snapshot, address.latitude, address.longitude, address.city, False
    if not user.is_evaluation_user:
        raise CommerceError(409, "Add a default delivery address before ordering", "address_required")
    centroid = city_centroid(db, profile.city)
    if centroid is None:
        raise CommerceError(409, "No city-centre fallback is available for this profile city", "fallback_unavailable")
    snapshot = {
        "label": "Evaluation city-centre estimate",
        "address_text": None,
        "city": profile.city,
        "latitude": centroid[0],
        "longitude": centroid[1],
        "is_fallback_address": True,
    }
    return snapshot, centroid[0], centroid[1], profile.city, True


def _preview_context(db: Session, user: User) -> tuple[Cart, UserProfile, list[CartLine], Restaurant, int, int, dict[str, object], float | None, float | None, str, bool, str]:
    profile = _require_profile(db, user.id)
    cart = db.scalar(select(Cart).where(Cart.user_id == user.id))
    if cart is None:
        raise CommerceError(409, "Cart is empty", "cart_empty")
    lines = _validated_lines(db, profile, _cart_lines(db, cart))
    if not lines:
        raise CommerceError(409, "Cart is empty", "cart_empty")
    _ensure_safe(lines)
    restaurant = _restaurant_for_cart(db, cart, lines)
    _assert_available(restaurant)
    fingerprint, total = _fingerprint(cart, lines)
    if profile.default_budget is not None and total > profile.default_budget:
        raise CommerceError(409, "Cart total exceeds the profile budget", "budget_exceeded")
    snapshot, latitude, longitude, city, fallback_address = _delivery_target(db, user, profile, restaurant)
    preparation_minutes = max(line.dish.prep_minutes for line in lines)
    eta = calculate_eta(
        db, restaurant, preparation_minutes,
        None if fallback_address else latitude,
        None if fallback_address else longitude,
        fallback_city=city,
    )
    return cart, profile, lines, restaurant, total, preparation_minutes, snapshot, latitude, longitude, city, fallback_address, fingerprint


def preview_order(db: Session, user: User) -> dict[str, object]:
    cart, _, lines, restaurant, total, preparation, address, latitude, longitude, city, fallback_address, fingerprint = _preview_context(db, user)
    eta = calculate_eta(
        db, restaurant, preparation, None if fallback_address else latitude,
        None if fallback_address else longitude, fallback_city=city,
    )
    expires = utcnow() + timedelta(seconds=get_settings().order_confirmation_ttl_seconds)
    response: dict[str, object] = {
        "cart_id": cart.id, "cart_version": cart.version, "restaurant_id": restaurant.id,
        "items": [_line_response(line) for line in lines], "total": total,
        "preparation_minutes": preparation, "estimated_eta_minutes": eta.minutes,
        "eta_is_fallback": eta.is_fallback, "is_fallback_address": fallback_address,
        "high_value_acknowledgement_required": False,
        "high_value_warning": None,
        "confirmation_id": None, "acknowledgement_id": None, "confirmation_expires_at": expires.isoformat().replace("+00:00", "Z"),
    }
    if total > HIGH_VALUE_LIMIT:
        acknowledgement = db.scalar(
            select(HighValueAcknowledgement).where(
                HighValueAcknowledgement.user_id == user.id,
                HighValueAcknowledgement.cart_id == cart.id,
                HighValueAcknowledgement.cart_version == cart.version,
                HighValueAcknowledgement.cart_fingerprint == fingerprint,
                HighValueAcknowledgement.total == total,
                HighValueAcknowledgement.acknowledged_at.is_not(None),
                HighValueAcknowledgement.consumed_at.is_(None),
                HighValueAcknowledgement.expires_at > utcnow(),
            ).order_by(HighValueAcknowledgement.expires_at.desc()).limit(1)
        )
        if acknowledgement is None:
            raw_ack_id = _opaque_id()
            db.add(HighValueAcknowledgement(
                id=_digest(raw_ack_id), user_id=user.id, cart_id=cart.id, cart_version=cart.version,
                cart_fingerprint=fingerprint, total=total, expires_at=expires,
            ))
            db.commit()
            response["high_value_acknowledgement_required"] = True
            response["high_value_warning"] = "This order exceeds ₹2,000. Acknowledge this warning before final order confirmation."
            response["acknowledgement_id"] = raw_ack_id
            response["confirmation_expires_at"] = None
            return response
    raw_confirmation_id = _opaque_id()
    db.add(OrderConfirmation(
        id=_digest(raw_confirmation_id), user_id=user.id, cart_id=cart.id,
        cart_version=cart.version, cart_fingerprint=fingerprint, total=total, expires_at=expires,
    ))
    db.commit()
    response["confirmation_id"] = raw_confirmation_id
    return response


def acknowledge_high_value(db: Session, user: User, acknowledgement_id: str) -> dict[str, object]:
    ack = db.scalar(
        select(HighValueAcknowledgement).where(HighValueAcknowledgement.id == _digest(acknowledgement_id))
    )
    if ack is None or ack.user_id != user.id:
        raise CommerceError(404, "Acknowledgement not found", "acknowledgement_not_found")
    if _as_utc(ack.expires_at) <= utcnow() or ack.consumed_at is not None:
        raise CommerceError(409, "Acknowledgement expired or already used", "acknowledgement_expired")
    cart = db.scalar(select(Cart).where(Cart.id == ack.cart_id, Cart.user_id == user.id))
    if cart is None or cart.version != ack.cart_version:
        raise CommerceError(409, "Cart changed after the high-value warning", "stale_acknowledgement")
    profile = _require_profile(db, user.id)
    lines = _validated_lines(db, profile, _cart_lines(db, cart))
    _ensure_safe(lines)
    _, total = _fingerprint(cart, lines)
    if total != ack.total or _fingerprint(cart, lines)[0] != ack.cart_fingerprint:
        raise CommerceError(409, "Cart changed after the high-value warning", "stale_acknowledgement")
    _assert_available(_restaurant_for_cart(db, cart, lines))
    ack.acknowledged_at = utcnow()
    db.commit()
    return {"acknowledged": True, "cart_version": cart.version}


def _order_response_data(db: Session, order: Order) -> dict[str, object]:
    items = db.scalars(select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.id)).all()
    events = db.scalars(
        select(OrderStatusEvent).where(OrderStatusEvent.order_id == order.id).order_by(OrderStatusEvent.id)
    ).all()
    address_snapshot = json.loads(order.address_snapshot)
    restaurant_id = db.get(Dish, items[0].dish_id).restaurant_id if items else ""
    restaurant = db.get(Restaurant, restaurant_id) if restaurant_id else None
    return {
        "id": order.id, "status": order.status, "total": order.total,
        "restaurant_id": restaurant_id,
        "restaurant_name": restaurant.name if restaurant else "",
        "created_at": order.created_at.isoformat() if order.created_at else "",
        "items": [
            {"dish_id": item.dish_id, "dish_name": item.dish_name, "quantity": item.quantity,
             "unit_price": item.unit_price, "line_total": item.quantity * item.unit_price}
            for item in items
        ],
        "address_snapshot": address_snapshot,
        "is_fallback_address": order.is_fallback_address,
        "eta_minutes": order.eta_minutes,
        "eta_is_fallback": bool(address_snapshot.get("eta_is_fallback", False)),
        "status_events": [{"status": event.status, "occurred_at": event.occurred_at.isoformat()} for event in events],
    }


def place_order(db: Session, user: User, confirmation_id: str) -> dict[str, object]:
    confirmation_hash = _digest(confirmation_id)
    created_order: Order | None = None
    try:
        with db.begin_nested():
            confirmation = db.scalar(
                select(OrderConfirmation).where(OrderConfirmation.id == confirmation_hash)
            )
            if confirmation is None or confirmation.user_id != user.id:
                raise CommerceError(409, "Valid order confirmation is required", "confirmation_invalid")
            now = utcnow()
            if _as_utc(confirmation.expires_at) <= now:
                raise CommerceError(409, "Order confirmation has expired", "confirmation_expired")
            if confirmation.consumed_at is not None:
                raise CommerceError(409, "Order confirmation has already been used", "confirmation_used")
            cart = db.scalar(select(Cart).where(Cart.id == confirmation.cart_id, Cart.user_id == user.id).with_for_update())
            if cart is None or cart.version != confirmation.cart_version:
                raise CommerceError(409, "Cart changed after preview", "confirmation_stale")
            profile = _require_profile(db, user.id)
            lines = _validated_lines(db, profile, _cart_lines(db, cart))
            if not lines:
                raise CommerceError(409, "Cart is empty", "cart_empty")
            _ensure_safe(lines)
            restaurant = _restaurant_for_cart(db, cart, lines)
            _assert_available(restaurant)
            fingerprint, total = _fingerprint(cart, lines)
            if fingerprint != confirmation.cart_fingerprint or total != confirmation.total:
                raise CommerceError(409, "Cart changed after preview", "confirmation_stale")
            if profile.default_budget is not None and total > profile.default_budget:
                raise CommerceError(409, "Cart total exceeds the profile budget", "budget_exceeded")
            if total > HIGH_VALUE_LIMIT:
                ack = db.scalar(
                    select(HighValueAcknowledgement).where(
                        HighValueAcknowledgement.user_id == user.id,
                        HighValueAcknowledgement.cart_id == cart.id,
                        HighValueAcknowledgement.cart_version == cart.version,
                        HighValueAcknowledgement.cart_fingerprint == fingerprint,
                        HighValueAcknowledgement.total == total,
                        HighValueAcknowledgement.acknowledged_at.is_not(None),
                        HighValueAcknowledgement.consumed_at.is_(None),
                        HighValueAcknowledgement.expires_at > now,
                    ).order_by(HighValueAcknowledgement.expires_at.desc()).limit(1)
                )
                if ack is None:
                    raise CommerceError(409, "Acknowledge the high-value warning before final confirmation", "high_value_ack_required")
            else:
                ack = None
            address_snapshot, latitude, longitude, city, fallback_address = _delivery_target(
                db, user, profile, restaurant
            )
            preparation_minutes = max(line.dish.prep_minutes for line in lines)
            eta = calculate_eta(
                db, restaurant, preparation_minutes,
                None if fallback_address else latitude,
                None if fallback_address else longitude,
                fallback_city=city,
            )
            consumed = db.execute(
                update(OrderConfirmation)
                # Evaluate expiry in SQL. SQLite loads naive timestamps, so ORM
                # synchronization must not re-evaluate the predicate in Python.
                .execution_options(synchronize_session="fetch")
                .where(
                    OrderConfirmation.id == confirmation_hash,
                    OrderConfirmation.user_id == user.id,
                    OrderConfirmation.consumed_at.is_(None),
                    OrderConfirmation.expires_at > now,
                    OrderConfirmation.cart_version == cart.version,
                    OrderConfirmation.cart_fingerprint == fingerprint,
                    OrderConfirmation.total == total,
                )
                .values(consumed_at=now)
            )
            if consumed.rowcount != 1:
                raise CommerceError(409, "Order confirmation has already been used or is stale", "confirmation_used")
            if ack is not None:
                ack.consumed_at = now
            address_snapshot["eta_is_fallback"] = eta.is_fallback
            created_order = Order(
                id=str(uuid.uuid4()), user_id=user.id, status="PLACED", total=total,
                idempotency_key=confirmation_hash,
                address_snapshot=json.dumps(address_snapshot, sort_keys=True),
                is_fallback_address=fallback_address, eta_minutes=eta.minutes,
            )
            db.add(created_order)
            db.flush()
            for line in lines:
                db.add(OrderItem(
                    order_id=created_order.id, dish_id=line.dish.id, dish_name=line.dish.name,
                    quantity=line.item.quantity, unit_price=line.item.unit_price,
                ))
            db.add(OrderStatusEvent(order_id=created_order.id, status="PLACED"))
            for line in list(lines):
                db.delete(line.item)
            cart.version += 1
            cart.updated_at = now
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise CommerceError(409, "Duplicate order placement rejected", "duplicate_order") from exc
    if created_order is None:
        raise CommerceError(500, "Order creation failed", "order_creation_failed")
    db.refresh(created_order)
    return _order_response_data(db, created_order)


def get_order(db: Session, user: User, order_id: str) -> dict[str, object]:
    order = db.scalar(select(Order).where(Order.id == order_id, Order.user_id == user.id))
    if order is None:
        raise CommerceError(404, "Order not found", "order_not_found")
    return _order_response_data(db, order)


def list_orders(db: Session, user: User, status: str | None = None) -> list[dict[str, object]]:
    stmt = select(Order).where(Order.user_id == user.id)
    if status is not None:
        stmt = stmt.where(Order.status == status)
    orders = db.scalars(stmt.order_by(Order.created_at.desc(), Order.id.desc())).all()
    return [_order_response_data(db, order) for order in orders]


def transition_order(db: Session, user: User, order_id: str, new_status: str) -> dict[str, object]:
    order = db.scalar(select(Order).where(Order.id == order_id, Order.user_id == user.id).with_for_update())
    if order is None:
        raise CommerceError(404, "Order not found", "order_not_found")
    if new_status == "CANCELLED":
        raise CommerceError(409, "Use the cancellation endpoint", "invalid_transition")
    current_index = ORDER_FLOW.index(order.status) if order.status in ORDER_FLOW else -1
    if current_index < 0 or current_index >= len(ORDER_FLOW) - 1 or ORDER_FLOW[current_index + 1] != new_status:
        raise CommerceError(409, f"Invalid order status transition: {order.status} -> {new_status}", "invalid_transition")
    order.status = new_status
    db.add(OrderStatusEvent(order_id=order.id, status=new_status))
    db.commit()
    db.refresh(order)
    return _order_response_data(db, order)


def cancel_order(db: Session, user: User, order_id: str) -> dict[str, object]:
    order = db.scalar(select(Order).where(Order.id == order_id, Order.user_id == user.id).with_for_update())
    if order is None:
        raise CommerceError(404, "Order not found", "order_not_found")
    if order.status not in ("PLACED", "ACCEPTED"):
        raise CommerceError(409, f"Orders in status {order.status} cannot be cancelled", "cancellation_not_allowed")
    order.status = "CANCELLED"
    db.add(OrderStatusEvent(order_id=order.id, status="CANCELLED"))
    db.commit()
    db.refresh(order)
    return _order_response_data(db, order)
