from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password, verify_password
from app.models.identity import ProfileAllergen, User, UserProfile
from app.schemas.auth import ProfileInput


class DuplicateEmailError(Exception):
    pass


class InvalidCredentialsError(Exception):
    pass


def register_user(db: Session, email: str, password: str, profile: ProfileInput | None = None) -> tuple[User, str]:
    user = User(id=str(uuid.uuid4()), email=email, password_hash=hash_password(password))
    db.add(user)
    if profile is not None:
        user.profile = _profile_model(user.id, profile)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise DuplicateEmailError from exc
    db.refresh(user)
    return user, create_access_token(user.id, is_evaluation_user=False)


def authenticate_user(db: Session, email: str, password: str) -> tuple[User, str]:
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not verify_password(password, user.password_hash):
        raise InvalidCredentialsError
    return user, create_access_token(user.id, is_evaluation_user=user.is_evaluation_user)


def create_evaluation_user(db: Session, profile: ProfileInput) -> tuple[User, str]:
    user = User(
        id=str(uuid.uuid4()),
        email=f"eval-{uuid.uuid4().hex}@evaluation.local",
        password_hash=hash_password(uuid.uuid4().hex + uuid.uuid4().hex),
        is_evaluation_user=True,
    )
    user.profile = _profile_model(user.id, profile)
    db.add(user)
    db.commit()
    db.refresh(user)
    return user, create_access_token(user.id, is_evaluation_user=True)


def _profile_model(user_id: str, value: ProfileInput) -> UserProfile:
    profile = UserProfile(
        user_id=user_id, diet=value.diet, city=value.city, default_budget=value.default_budget
    )
    profile.allergens = [ProfileAllergen(user_id=user_id, allergen=token) for token in value.allergens]
    return profile
