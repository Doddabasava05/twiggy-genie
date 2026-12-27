from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from typing import Annotated


class MessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class ConversationResponse(BaseModel):
    conversation_id: str


class DishDetails(BaseModel):
    # Optional for previously saved conversations and restaurant-only cards.
    veg_type: str | None = None
    jain_friendly: bool | None = None
    allergens: list[str] | None = None
    allergen_metadata_known: bool | None = None
    prep_minutes: int | None = None
    spice_level: int | None = None
    dish_rating: float | None = None


class DemoPick(DishDetails):
    dish_id: str
    name: str
    price: int
    restaurant_id: str
    restaurant: str
    cuisine: str
    rating: float
    is_open: bool


class DemoView(BaseModel):
    heading: str = ""
    picks: list[DemoPick] = Field(default_factory=list)
    order_id: str | None = None
    search: bool = False


class RecommendationCard(DishDetails):
    kind: str  # "restaurant" | "dish"
    restaurant_id: str
    restaurant_name: str
    cuisine: str
    rating: float
    is_open: bool
    price_band: int | None = None
    estimated_eta_minutes: int | None = None
    eta_is_fallback: bool = False
    dish_id: str | None = None
    dish_name: str | None = None
    price: int | None = None
    match_reason: str = ""


class AgentMessageResponse(BaseModel):
    conversation_id: str
    response: str
    demo: DemoView | None = None
    recommendations: list[RecommendationCard] | None = None
    traces: list[dict[str, object]]
    usage: dict[str, int] = Field(default_factory=dict)


class ConversationHistoryResponse(BaseModel):
    conversation_id: str
    messages: list[dict[str, object]]
