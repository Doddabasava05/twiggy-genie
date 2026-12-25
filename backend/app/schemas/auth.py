from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from app.core.allergens import normalize_allergens

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
NonEmpty = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
EmailText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=320)]


class ProfileInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    diet: Diet
    allergens: list[NonEmpty] = Field(default_factory=list, max_length=50)
    city: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    default_budget: int | None = Field(default=None, ge=0)

    @field_validator("allergens")
    @classmethod
    def canonical_allergens(cls, values: list[str]) -> list[str]:
        return normalize_allergens(values)


class ProfilePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    diet: Diet | None = None
    allergens: list[NonEmpty] | None = Field(default=None, max_length=50)
    city: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)] | None = None
    default_budget: int | None = Field(default=None, ge=0)

    @field_validator("allergens")
    @classmethod
    def canonical_allergens(cls, values: list[str] | None) -> list[str] | None:
        return None if values is None else normalize_allergens(values)


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailText
    password: Annotated[str, StringConstraints(min_length=8, max_length=128)]
    profile: ProfileInput | None = None

    @field_validator("email")
    @classmethod
    def validate_email_shape(cls, value: str) -> str:
        if value.count("@") != 1 or "." not in value.rsplit("@", 1)[1]:
            raise ValueError("Enter a valid email address")
        return value.lower()


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailText
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        return value.lower()


class EvalTokenRequest(ProfileInput):
    budget: int | None = Field(default=None, ge=0)

    @model_validator(mode="before")
    @classmethod
    def map_budget_key(cls, value: object) -> object:
        if isinstance(value, dict) and "budget" in value and "default_budget" not in value:
            value = {**value, "default_budget": value["budget"]}
        return value


class TokenResponse(BaseModel):
    token: str


class UserResponse(BaseModel):
    id: str
    email: str


class AuthResponse(BaseModel):
    token: str
    user: UserResponse


class ProfileResponse(ProfileInput):
    pass
