from __future__ import annotations

from sqlalchemy.orm import Session

from app.models.identity import ProfileAllergen, UserProfile
from app.schemas.auth import ProfilePatch


def update_profile(db: Session, profile: UserProfile | None, user_id: str, changes: ProfilePatch) -> UserProfile:
    values = changes.model_dump(exclude_unset=True)
    if profile is None:
        profile = UserProfile(user_id=user_id, diet="veg", city="")
        db.add(profile)
        db.flush()
    for field in ("diet", "city", "default_budget"):
        if field in values:
            setattr(profile, field, values[field])
    if "allergens" in values and values["allergens"] is not None:
        profile.allergens = [ProfileAllergen(user_id=user_id, allergen=token) for token in values["allergens"]]
    profile.version += 1
    db.commit()
    db.refresh(profile)
    return profile
