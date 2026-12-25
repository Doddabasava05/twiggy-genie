from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

AddressText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=500)]
CityText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class AddressCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] = "Home"
    address_text: AddressText
    city: CityText
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    is_default: bool = False

    @model_validator(mode="after")
    def coordinates_together(self) -> AddressCreate:
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude must be provided together")
        return self


class AddressUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)] | None = None
    address_text: AddressText | None = None
    city: CityText | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    is_default: bool | None = None

    @model_validator(mode="after")
    def coordinates_together(self) -> AddressUpdate:
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude must be provided together")
        return self


class AddressResponse(BaseModel):
    id: int
    label: str
    address_text: str
    city: str
    latitude: float | None
    longitude: float | None
    is_default: bool
