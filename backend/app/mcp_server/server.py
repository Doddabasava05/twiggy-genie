from __future__ import annotations

from typing import Annotated, Literal

from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.mcp_server.auth import BearerAuthMiddleware, get_mcp_principal, session_factory
from app.core.config import get_settings
from app.models.identity import User
from app.schemas.commerce import CartPreviewResponse, CartResponse, OrderResponse
from app.schemas.restaurant import DishSummary, RestaurantMenu, RestaurantSummary
from app.services.commerce import (
    CommerceError, acknowledge_high_value, add_to_cart as commerce_add_to_cart,
    cancel_order as commerce_cancel_order, get_order as commerce_get_order, remove_cart_item as commerce_remove_cart_item,
    place_order as commerce_place_order, preview_order as commerce_preview_order,
    update_cart_item as commerce_update_cart_item, view_cart as commerce_view_cart,
)
from app.services.restaurants import SearchFilters, get_restaurant_menu, restaurant_accepts_orders, search_restaurants


class SearchRestaurantsResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    restaurants: list[RestaurantSummary]


class GetMenuResult(RestaurantMenu):
    model_config = ConfigDict(extra="forbid")


class ConfirmationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    acknowledgement: str | None = None
    preview: CartPreviewResponse | None = None


def _with_user(operation):
    principal = get_mcp_principal()
    with session_factory() as db:
        user = db.get(User, principal.user_id)
        if user is None or user.is_evaluation_user != principal.is_evaluation_user:
            raise ValueError("Authenticated user is no longer available")
        try:
            return operation(db, user)
        except CommerceError as exc:
            raise ValueError(f"{exc.code}: {exc.detail}") from exc


def search_restaurants_tool(
    city: Annotated[str | None, Field(description="Optional exact city filter, such as Bengaluru.")] = None,
    cuisine: Annotated[str | None, Field(description="Optional cuisine filter, such as South Indian or Chinese.")] = None,
    vegetarian: Annotated[bool | None, Field(description="True requires a veg dish; false requires an egg or nonveg dish.")] = None,
    jain_friendly: Annotated[bool | None, Field(description="True requires an explicitly Jain-friendly veg dish; false requires a dish not marked Jain-friendly.")] = None,
    min_rating: Annotated[float | None, Field(ge=0, le=5, description="Minimum restaurant rating.")] = None,
    min_price_band: Annotated[int | None, Field(ge=1, le=4, description="Minimum dataset restaurant price band.")] = None,
    max_price_band: Annotated[int | None, Field(ge=1, le=4, description="Maximum dataset restaurant price band.")] = None,
    min_price: Annotated[int | None, Field(ge=0, description="Minimum dish price in whole rupees.")] = None,
    max_price: Annotated[int | None, Field(ge=0, description="Maximum dish price in whole rupees.")] = None,
    is_open: Annotated[bool | None, Field(description="Filter by current order availability (open flag and Asia/Kolkata hours). Use true for ordering now.")] = None,
    max_eta_minutes: Annotated[int | None, Field(ge=1, le=1440, description="Maximum estimate from fastest matching dish prep plus travel.")] = None,
    delivery_latitude: Annotated[float | None, Field(ge=-90, le=90, description="Optional destination latitude; provide with longitude.")] = None,
    delivery_longitude: Annotated[float | None, Field(ge=-180, le=180, description="Optional destination longitude; provide with latitude.")] = None,
) -> SearchRestaurantsResult:
    """Find restaurants using city, cuisine, suitability, price, rating, open-state and ETA constraints."""
    if (delivery_latitude is None) != (delivery_longitude is None):
        raise ValueError("delivery_latitude and delivery_longitude must be provided together")
    with session_factory() as db:
        results = search_restaurants(
            db,
            SearchFilters(
                city=city, cuisine=cuisine, vegetarian=vegetarian, jain_friendly=jain_friendly,
                min_rating=min_rating, min_price_band=min_price_band, max_price_band=max_price_band,
                min_price=min_price, max_price=max_price, is_open=is_open,
                max_eta_minutes=max_eta_minutes, delivery_latitude=delivery_latitude,
                delivery_longitude=delivery_longitude,
            ),
        )
        return SearchRestaurantsResult(restaurants=[
            RestaurantSummary(
                id=item.id, name=item.name, city=item.city, cuisine=item.cuisine,
                description=item.description, latitude=item.latitude, longitude=item.longitude,
                rating=item.rating, open_hours=item.open_hours, is_open=accepting,
                price_band=item.price_band, estimated_eta_minutes=eta, eta_is_fallback=fallback,
            ) for item, eta, fallback, accepting in results
        ])


def get_menu_tool(
    restaurant_id: Annotated[str, Field(min_length=1, max_length=16, description="Stable restaurant ID, e.g. R001.")],
    delivery_latitude: Annotated[float | None, Field(ge=-90, le=90, description="Optional destination latitude; provide with longitude.")] = None,
    delivery_longitude: Annotated[float | None, Field(ge=-180, le=180, description="Optional destination longitude; provide with latitude.")] = None,
) -> GetMenuResult:
    """Retrieve a restaurant's full menu by stable dataset ID, including declared allergens and ETA estimates."""
    if (delivery_latitude is None) != (delivery_longitude is None):
        raise ValueError("delivery_latitude and delivery_longitude must be provided together")
    with session_factory() as db:
        result = get_restaurant_menu(db, restaurant_id, delivery_latitude, delivery_longitude)
        if result is None:
            raise ValueError(f"restaurant_not_found: {restaurant_id}")
        restaurant, dishes = result
        fastest_eta = min((eta for _, _, _, eta, _ in dishes), default=0)
        fallback = all(item[4] for item in dishes) if dishes else True
        return GetMenuResult(
            restaurant=RestaurantSummary(
                id=restaurant.id, name=restaurant.name, city=restaurant.city, cuisine=restaurant.cuisine,
                description=restaurant.description, latitude=restaurant.latitude, longitude=restaurant.longitude,
                rating=restaurant.rating, open_hours=restaurant.open_hours, is_open=restaurant_accepts_orders(restaurant),
                price_band=restaurant.price_band, estimated_eta_minutes=fastest_eta, eta_is_fallback=fallback,
            ),
            dishes=[
                DishSummary(
                    id=dish.id, restaurant_id=dish.restaurant_id, name=dish.name, veg_type=dish.veg_type,
                    jain_friendly=dish.jain_friendly, spice_level=dish.spice_level, allergens=allergens,
                    allergen_metadata_known=metadata_known, price=dish.price, prep_minutes=dish.prep_minutes,
                    rating=dish.rating, estimated_eta_minutes=eta, eta_is_fallback=is_fallback,
                ) for dish, allergens, metadata_known, eta, is_fallback in dishes
            ],
        )


def add_to_cart_tool(
    dish_id: Annotated[str, Field(min_length=1, max_length=16, description="Stable dish ID from get_menu, e.g. D0001.")],
    quantity: Annotated[int, Field(ge=1, le=99, description="Number of this dish to add; defaults to one.")] = 1,
    mode: Annotated[Literal["add", "set", "remove"], Field(description="add increments quantity, set replaces it with quantity, remove deletes this dish.")] = "add",
) -> CartResponse:
    """Add a safe dish, set its exact quantity, or remove it from the authenticated user's cart. Dietary, allergen and opening-hour checks run server-side."""
    def operation(db: Session, user: User):
        if mode == "add":
            commerce_add_to_cart(db, user, dish_id, quantity)
        elif mode == "set":
            commerce_update_cart_item(db, user, dish_id, quantity)
        else:
            commerce_remove_cart_item(db, user, dish_id)
        return CartResponse(**commerce_view_cart(db, user))
    return _with_user(operation)


def view_cart_tool() -> CartResponse:
    """View the authenticated user's cart, total, version and any current safety or availability violations."""
    return _with_user(lambda db, user: CartResponse(**commerce_view_cart(db, user)))


def preview_order_tool(
    high_value_acknowledgement_id: Annotated[
        str | None,
        Field(description="Only after the user explicitly agrees to the ₹2,000 warning, pass the exact acknowledgement_id returned by the previous preview.")
    ] = None,
) -> CartPreviewResponse:
    """Validate the current cart and compute total and selected-dish ETA. Above ₹2,000 it first returns a warning acknowledgement ID. After the user explicitly agrees, call this tool again with that ID to acknowledge the warning and receive a separate final confirmation ID."""
    def operation(db: Session, user: User):
        if high_value_acknowledgement_id is not None:
            acknowledge_high_value(db, user, high_value_acknowledgement_id)
        return CartPreviewResponse(**commerce_preview_order(db, user))
    return _with_user(operation)


def place_order_tool(
    confirmation_id: Annotated[str, Field(min_length=20, max_length=128, description="Exact unexpired confirmation ID returned by preview_order after any high-value acknowledgement. Never invent or reuse it.")],
) -> OrderResponse:
    """Place the exact cart only with its valid, single-use preview confirmation. High-value acknowledgement and all safety checks are revalidated server-side."""
    return _with_user(lambda db, user: OrderResponse(**commerce_place_order(db, user, confirmation_id)))


def track_order_tool(
    order_id: Annotated[str, Field(min_length=1, max_length=36, description="Order ID returned by place_order.")],
) -> OrderResponse:
    """Retrieve the authenticated user's order status, items, ETA, delivery snapshot and status-event history."""
    return _with_user(lambda db, user: OrderResponse(**commerce_get_order(db, user, order_id)))


def cancel_order_tool(
    order_id: Annotated[str, Field(min_length=1, max_length=36, description="Order ID returned by place_order; cancellation is allowed only in PLACED or ACCEPTED.")],
) -> OrderResponse:
    """Cancel the authenticated user's order only while it is PLACED or ACCEPTED. Later and terminal statuses are rejected."""
    return _with_user(lambda db, user: OrderResponse(**commerce_cancel_order(db, user, order_id)))


def create_mcp_server() -> FastMCP:
    server = FastMCP(
        name="Twiggy Genie Commerce",
        instructions=(
            "Use these tools for restaurant discovery, menus, carts, previews, orders and tracking. "
            "Never pass a user ID: the bearer token identifies the user. Always preview before placing. "
            "For an order above ₹2,000, call preview_order again with its acknowledgement ID only after the user explicitly agrees. "
            "Never invent confirmation IDs."
        ),
        streamable_http_path="/mcp",
        stateless_http=False,
        json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=get_settings().mcp_allowed_hosts,
            allowed_origins=get_settings().mcp_allowed_origins,
        ),
    )
    for name, function in (
        ("search_restaurants", search_restaurants_tool),
        ("get_menu", get_menu_tool),
        ("add_to_cart", add_to_cart_tool),
        ("view_cart", view_cart_tool),
        ("preview_order", preview_order_tool),
        ("place_order", place_order_tool),
        ("track_order", track_order_tool),
        ("cancel_order", cancel_order_tool),
    ):
        server.tool(name=name, structured_output=True)(function)
    return server


mcp = create_mcp_server()
_runtime_started_once = False


def runtime_server_for_startup() -> FastMCP:
    """Create a fresh session manager when an ASGI app lifespan is restarted (for tests/reloads)."""
    global mcp, _runtime_started_once
    if _runtime_started_once:
        mcp = create_mcp_server()
    _runtime_started_once = True
    return mcp


def build_mcp_asgi_app(server: FastMCP | None = None):
    return BearerAuthMiddleware((server or mcp).streamable_http_app())
