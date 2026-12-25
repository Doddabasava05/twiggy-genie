from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from typing import Annotated


class MessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class ConversationResponse(BaseModel):
    conversation_id: str


class AgentMessageResponse(BaseModel):
    conversation_id: str
    response: str
    traces: list[dict[str, object]]
    usage: dict[str, int] = Field(default_factory=dict)


class ConversationHistoryResponse(BaseModel):
    conversation_id: str
    messages: list[dict[str, str]]
