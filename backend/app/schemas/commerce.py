from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from typing import Annotated


class CartItemAdd(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dish_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=16)]
    quantity: int = Field(default=1, ge=1, le=99)


class CartItemUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quantity: int = Field(ge=1, le=99)


class CartItemDecrement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cart_version: int = Field(ge=0, strict=True)


class CartLineResponse(BaseModel):
    dish_id: str
    dish_name: str
    restaurant_id: str
    quantity: int
    unit_price: int
    line_total: int
    violations: list[str]


class CartResponse(BaseModel):
    cart_id: str | None
    cart_version: int | None
    restaurant_id: str | None
    items: list[CartLineResponse]
    total: int
    is_valid: bool
    violations: list[str]


class CartPreviewResponse(BaseModel):
    cart_id: str
    cart_version: int
    restaurant_id: str
    items: list[CartLineResponse]
    total: int
    preparation_minutes: int
    estimated_eta_minutes: int
    eta_is_fallback: bool
    is_fallback_address: bool
    high_value_acknowledgement_required: bool
    high_value_warning: str | None = None
    acknowledgement_id: str | None = None
    confirmation_id: str | None = None
    confirmation_expires_at: str | None = None


class HighValueAcknowledgementRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    acknowledgement_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=20, max_length=128)]


class PlaceOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmation_id: Annotated[str, StringConstraints(strip_whitespace=True, min_length=20, max_length=128)]


class OrderItemResponse(BaseModel):
    dish_id: str
    dish_name: str
    quantity: int
    unit_price: int
    line_total: int


class OrderStatusEventResponse(BaseModel):
    status: str
    occurred_at: str


class OrderResponse(BaseModel):
    id: str
    status: str
    total: int
    restaurant_id: str
    restaurant_name: str = ""
    created_at: str = ""
    items: list[OrderItemResponse]
    address_snapshot: dict[str, object]
    is_fallback_address: bool
    eta_minutes: int | None
    eta_is_fallback: bool
    status_events: list[OrderStatusEventResponse]


class OrderStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
