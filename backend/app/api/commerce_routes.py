from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.database.session import get_db
from app.models.identity import User
from app.schemas.commerce import (
    CartItemAdd, CartItemDecrement, CartItemUpdate, CartPreviewResponse, CartResponse, HighValueAcknowledgementRequest,
    OrderResponse, OrderStatusUpdate, PlaceOrderRequest,
)
from app.services.commerce import (
    CommerceError, acknowledge_high_value, add_to_cart, cancel_order, get_order, list_orders, place_order,
    decrement_cart_item, preview_order, remove_cart_item, transition_order, update_cart_item, view_cart,
)

router = APIRouter(tags=["commerce"])


def _raise_http(exc: CommerceError) -> None:
    raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.detail}) from exc


@router.get("/api/cart", response_model=CartResponse)
def get_cart(current: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict[str, object]:
    try:
        return view_cart(db, current)
    except CommerceError as exc:
        _raise_http(exc)


@router.post("/api/cart/items", response_model=CartResponse, status_code=201)
def add_cart_item(
    payload: CartItemAdd, current: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict[str, object]:
    try:
        add_to_cart(db, current, payload.dish_id, payload.quantity)
        return view_cart(db, current)
    except CommerceError as exc:
        _raise_http(exc)


@router.put("/api/cart/items/{dish_id}", response_model=CartResponse)
def put_cart_item(
    dish_id: str, payload: CartItemUpdate, current: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict[str, object]:
    try:
        update_cart_item(db, current, dish_id, payload.quantity)
        return view_cart(db, current)
    except CommerceError as exc:
        _raise_http(exc)


@router.post("/api/cart/items/{dish_id}/decrement", response_model=CartResponse)
def decrement_item(
    dish_id: str, payload: CartItemDecrement, current: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict[str, object]:
    try:
        return decrement_cart_item(db, current, dish_id, payload.cart_version)
    except CommerceError as exc:
        db.rollback()
        _raise_http(exc)


@router.delete("/api/cart/items/{dish_id}", response_model=CartResponse)
def delete_cart_item(
    dish_id: str, current: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict[str, object]:
    try:
        remove_cart_item(db, current, dish_id)
        return view_cart(db, current)
    except CommerceError as exc:
        _raise_http(exc)


@router.post("/api/cart/preview", response_model=CartPreviewResponse)
def preview_cart(current: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict[str, object]:
    try:
        return preview_order(db, current)
    except CommerceError as exc:
        _raise_http(exc)


@router.post("/api/cart/acknowledge-high-value")
def acknowledge_high_value_warning(
    payload: HighValueAcknowledgementRequest,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        return acknowledge_high_value(db, current, payload.acknowledgement_id)
    except CommerceError as exc:
        _raise_http(exc)


@router.post("/api/orders", response_model=OrderResponse, status_code=201)
def create_order(
    payload: PlaceOrderRequest, current: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict[str, object]:
    try:
        return place_order(db, current, payload.confirmation_id)
    except CommerceError as exc:
        _raise_http(exc)


@router.get("/api/orders", response_model=list[OrderResponse])
def get_orders(
    status: Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"] | None = None,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    try:
        return list_orders(db, current, status)
    except CommerceError as exc:
        _raise_http(exc)


@router.get("/api/orders/{order_id}", response_model=OrderResponse)
def track_order(
    order_id: str, current: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict[str, object]:
    try:
        return get_order(db, current, order_id)
    except CommerceError as exc:
        _raise_http(exc)


@router.patch("/api/orders/{order_id}/status", response_model=OrderResponse)
def update_order_status(
    order_id: str,
    payload: OrderStatusUpdate,
    current: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        return transition_order(db, current, order_id, payload.status)
    except CommerceError as exc:
        _raise_http(exc)


@router.post("/api/orders/{order_id}/cancel", response_model=OrderResponse)
def cancel_existing_order(
    order_id: str, current: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> dict[str, object]:
    try:
        return cancel_order(db, current, order_id)
    except CommerceError as exc:
        _raise_http(exc)
