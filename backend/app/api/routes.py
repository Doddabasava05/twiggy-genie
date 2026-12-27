from __future__ import annotations

from dataclasses import replace
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import bearer_scheme, get_current_user
from app.core.allergens import normalize_allergens
from app.core.config import get_settings
from app.core.security import create_access_token
from app.database.session import get_db
from app.models.identity import Address, ProfileAllergen, User, UserProfile
from app.schemas.address import AddressCreate, AddressResponse, AddressUpdate
from app.schemas.auth import (
    AuthResponse, EvalTokenRequest, LoginRequest, ProfileInput, ProfilePatch, ProfileResponse,
    RegisterRequest, TokenResponse, UserResponse,
)
from app.services.auth import (
    DuplicateEmailError, InvalidCredentialsError, authenticate_user, create_evaluation_user, register_user,
)
from app.services.profiles import update_profile
from app.schemas.restaurant import DishSummary, MatchedDish, OpeningStatus, RestaurantMenu, RestaurantSummary
from app.services.restaurants import (
    SearchFilters, get_restaurant_menu, matching_dishes_for_query, opening_status,
    restaurant_accepts_orders, search_restaurants,
)
from fastapi import Query

router = APIRouter()


def catalog_filters(
    city: str | None = Query(default=None, min_length=1, max_length=100, pattern=r"\S"),
    cuisine: str | None = Query(default=None, min_length=1, max_length=100),
    q: str | None = Query(default=None, min_length=1, max_length=100, pattern=r"\S"),
    sort_by: Literal["recommended", "rating", "eta"] = Query(default="recommended"),
    vegetarian: bool | None = None,
    jain_friendly: bool | None = None,
    min_rating: float | None = Query(default=None, ge=0, le=5),
    min_price_band: int | None = Query(default=None, ge=1, le=4),
    max_price_band: int | None = Query(default=None, ge=1, le=4),
    min_price: int | None = Query(default=None, ge=0),
    max_price: int | None = Query(default=None, ge=0),
    min_spice_level: int | None = Query(default=None, ge=0, le=5),
    max_spice_level: int | None = Query(default=None, ge=0, le=5),
    diet_mode: Literal["veg", "jain", "eggetarian", "nonveg"] | None = None,
    use_profile: bool = False,
    credentials=Depends(bearer_scheme),
    max_eta_minutes: int | None = Query(default=None, ge=1, le=1440),
    delivery_latitude: float | None = Query(default=None, ge=-90, le=90),
    delivery_longitude: float | None = Query(default=None, ge=-180, le=180),
    db: Session = Depends(get_db),
) -> SearchFilters:
    if (delivery_latitude is None) != (delivery_longitude is None):
        raise HTTPException(status_code=422, detail="delivery latitude and longitude must be provided together")
    if min_price_band is not None and max_price_band is not None and min_price_band > max_price_band:
        raise HTTPException(status_code=422, detail="min_price_band cannot exceed max_price_band")
    if min_price is not None and max_price is not None and min_price > max_price:
        raise HTTPException(status_code=422, detail="min_price cannot exceed max_price")
    if min_spice_level is not None and max_spice_level is not None and min_spice_level > max_spice_level:
        raise HTTPException(status_code=422, detail="min_spice_level cannot exceed max_spice_level")
    profile = None
    if use_profile:
        user = get_current_user(credentials, db)
        profile = db.get(UserProfile, user.id)
        if profile is None:
            raise HTTPException(status_code=409, detail="Set up a profile before using personalized search")
        city = city or profile.city
        if profile.default_budget is not None:
            max_price = min(max_price, profile.default_budget) if max_price is not None else profile.default_budget
    return SearchFilters(
        city=city, cuisine=cuisine, vegetarian=vegetarian, jain_friendly=jain_friendly,
        min_rating=min_rating, min_price_band=min_price_band, max_price_band=max_price_band,
        min_price=min_price, max_price=max_price,
        min_spice_level=min_spice_level, max_spice_level=max_spice_level,
        diet_filter=diet_mode,
        max_eta_minutes=max_eta_minutes,
        delivery_latitude=delivery_latitude, delivery_longitude=delivery_longitude,
        diet=profile.diet if profile else None,
        allergens=tuple(normalize_allergens([row.allergen for row in profile.allergens])) if profile else (),
        query=q,
        sort_by=sort_by,
    )


@router.get("/api/restaurants", response_model=list[RestaurantSummary], tags=["restaurants"])
def restaurant_search(
    is_open: bool | None = None,
    filters: SearchFilters = Depends(catalog_filters),
    db: Session = Depends(get_db),
) -> list[RestaurantSummary]:
    results = search_restaurants(db, replace(filters, is_open=is_open))
    matched_by_rest = matching_dishes_for_query(
        db, filters, [item.id for item, *_ in results]
    ) if filters.query else {}
    return [
        RestaurantSummary(
            id=item.id, name=item.name, city=item.city, cuisine=item.cuisine, description=item.description,
            latitude=item.latitude, longitude=item.longitude, rating=item.rating, open_hours=item.open_hours,
            is_open=accepting, price_band=item.price_band, estimated_eta_minutes=eta,
            eta_is_fallback=fallback,
            matched_dishes=[
                MatchedDish(id=d.id, name=d.name, price=d.price)
                for d in matched_by_rest.get(item.id, [])
            ],
        )
        for item, eta, fallback, accepting in results
    ]


@router.get("/api/restaurants/next-opening", tags=["restaurants"])
def next_opening(
    filters: SearchFilters = Depends(catalog_filters),
    db: Session = Depends(get_db),
) -> OpeningStatus:
    if not filters.city:
        raise HTTPException(status_code=422, detail="City required")
    checked_at, open_now, next_open_at = opening_status(db, filters)
    return OpeningStatus(checked_at=checked_at, open_now=open_now, next_open_at=next_open_at)


@router.get("/api/restaurants/{restaurant_id}/menu", response_model=RestaurantMenu, tags=["restaurants"])
def restaurant_menu(
    restaurant_id: str,
    delivery_latitude: float | None = Query(default=None, ge=-90, le=90),
    delivery_longitude: float | None = Query(default=None, ge=-180, le=180),
    db: Session = Depends(get_db),
) -> RestaurantMenu:
    if (delivery_latitude is None) != (delivery_longitude is None):
        raise HTTPException(status_code=422, detail="delivery latitude and longitude must be provided together")
    result = get_restaurant_menu(db, restaurant_id, delivery_latitude, delivery_longitude)
    if result is None:
        raise HTTPException(status_code=404, detail="Restaurant not found")
    restaurant, dishes = result
    fastest_eta = min((eta for _, _, _, eta, _ in dishes), default=0)
    fallback = all(item[4] for item in dishes) if dishes else True
    return RestaurantMenu(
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
                allergen_metadata_known=metadata_known,
                price=dish.price, prep_minutes=dish.prep_minutes, rating=dish.rating,
                estimated_eta_minutes=eta, eta_is_fallback=is_fallback,
            )
            for dish, allergens, metadata_known, eta, is_fallback in dishes
        ],
    )


@router.post("/api/auth/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> AuthResponse:
    try:
        user, token = register_user(db, payload.email, payload.password, payload.profile)
    except DuplicateEmailError as exc:
        raise HTTPException(status_code=409, detail="An account with this email already exists") from exc
    return AuthResponse(token=token, user=UserResponse(id=user.id, email=user.email))


@router.post("/api/auth/login", response_model=AuthResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> AuthResponse:
    try:
        user, token = authenticate_user(db, payload.email, payload.password)
    except InvalidCredentialsError as exc:
        raise HTTPException(
            status_code=401, detail="Invalid email or password", headers={"WWW-Authenticate": "Bearer"}
        ) from exc
    return AuthResponse(token=token, user=UserResponse(id=user.id, email=user.email))


@router.post("/api/eval/token", response_model=TokenResponse)
def evaluation_token(payload: EvalTokenRequest, db: Session = Depends(get_db)) -> TokenResponse:
    if get_settings().production:
        raise HTTPException(status_code=404, detail="Not found")
    profile = ProfileInput(
        diet=payload.diet, allergens=payload.allergens, city=payload.city, default_budget=payload.budget
    )
    _, token = create_evaluation_user(db, profile)
    return TokenResponse(token=token)


@router.get("/api/profile", response_model=ProfileResponse)
def get_profile(current: User = Depends(get_current_user), db: Session = Depends(get_db)) -> ProfileResponse:
    profile = db.get(UserProfile, current.id)
    if profile is None:
        raise HTTPException(status_code=404, detail="Profile has not been set up")
    return _profile_response(profile)


@router.put("/api/profile", response_model=ProfileResponse)
def put_profile(payload: ProfileInput, current: User = Depends(get_current_user), db: Session = Depends(get_db)) -> ProfileResponse:
    existing = db.get(UserProfile, current.id)
    changes = ProfilePatch(**payload.model_dump())
    return _profile_response(update_profile(db, existing, current.id, changes))


@router.patch("/api/profile", response_model=ProfileResponse)
def patch_profile(payload: ProfilePatch, current: User = Depends(get_current_user), db: Session = Depends(get_db)) -> ProfileResponse:
    existing = db.get(UserProfile, current.id)
    if existing is None and (payload.diet is None or payload.city is None):
        raise HTTPException(status_code=400, detail="diet and city are required to create a profile")
    return _profile_response(update_profile(db, existing, current.id, payload))


@router.post("/api/addresses", response_model=AddressResponse, status_code=status.HTTP_201_CREATED)
def create_address(payload: AddressCreate, current: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Address:
    existing = db.scalars(select(Address).where(Address.user_id == current.id)).all()
    address = Address(user_id=current.id, **payload.model_dump())
    if not existing:
        address.is_default = True
    if address.is_default:
        for item in existing:
            item.is_default = False
    db.add(address)
    db.commit()
    db.refresh(address)
    return address


@router.get("/api/addresses", response_model=list[AddressResponse])
def list_addresses(current: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[Address]:
    return list(db.scalars(select(Address).where(Address.user_id == current.id).order_by(Address.id)).all())


@router.get("/api/addresses/{address_id}", response_model=AddressResponse)
def get_address(address_id: int, current: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Address:
    return _owned_address(db, current.id, address_id)


@router.patch("/api/addresses/{address_id}", response_model=AddressResponse)
def update_address(
    address_id: int, payload: AddressUpdate, current: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> Address:
    address = _owned_address(db, current.id, address_id)
    values = payload.model_dump(exclude_unset=True)
    if "latitude" in values or "longitude" in values:
        if values.get("latitude", address.latitude) is None or values.get("longitude", address.longitude) is None:
            raise HTTPException(status_code=422, detail="latitude and longitude must be provided together")
    if values.get("is_default") is True:
        for item in db.scalars(select(Address).where(Address.user_id == current.id, Address.id != address_id)).all():
            item.is_default = False
    for field, value in values.items():
        setattr(address, field, value)
    db.commit()
    db.refresh(address)
    return address


@router.delete("/api/addresses/{address_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_address(address_id: int, current: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Response:
    address = _owned_address(db, current.id, address_id)
    was_default = address.is_default
    db.delete(address)
    db.flush()
    if was_default:
        replacement = db.scalar(select(Address).where(Address.user_id == current.id).order_by(Address.id).limit(1))
        if replacement is not None:
            replacement.is_default = True
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _owned_address(db: Session, user_id: str, address_id: int) -> Address:
    address = db.scalar(select(Address).where(Address.id == address_id, Address.user_id == user_id))
    if address is None:
        raise HTTPException(status_code=404, detail="Address not found")
    return address


def _profile_response(profile: UserProfile) -> ProfileResponse:
    return ProfileResponse(
        diet=profile.diet,
        allergens=[item.allergen for item in profile.allergens],
        city=profile.city,
        default_budget=profile.default_budget,
    )
