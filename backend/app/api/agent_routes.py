from fastapi import APIRouter, Depends, HTTPException, Response, status
import json
from app.core.config import get_settings
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.database.session import get_db
from app.models.agent import AgentConversation
from app.models.identity import User
from app.schemas.agent import AgentMessageResponse, ConversationHistoryResponse, ConversationResponse, MessageRequest
from app.services.agent import GenieAgent, new_conversation
from app.services.gemini import GeminiError, GeminiRateLimit

router = APIRouter(prefix="/api/agent", tags=["genie-agent"])
bearer = HTTPBearer(auto_error=False)


def get_genie_agent() -> GenieAgent:
    return GenieAgent()


@router.post("/conversations", response_model=ConversationResponse, status_code=status.HTTP_201_CREATED)
def create_conversation(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conversation = new_conversation(user)
    db.add(conversation)
    db.commit()
    return ConversationResponse(conversation_id=conversation.id)


@router.post("/conversations/{conversation_id}/messages", response_model=AgentMessageResponse, response_model_exclude_none=True)
async def send_message(
    conversation_id: str, request: MessageRequest, response: Response,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    user: User = Depends(get_current_user), db: Session = Depends(get_db), agent: GenieAgent = Depends(get_genie_agent),
):
    conversation = db.scalar(select(AgentConversation).where(
        AgentConversation.id == conversation_id, AgentConversation.user_id == user.id,
    ))
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    def metrics():
        if user.is_evaluation_user and get_settings().isolated_evaluation_database:
            return {"X-Evaluation-Usage": json.dumps(getattr(agent.gemini, "metrics", {}))}
        return {}

    try:
        result = await agent.respond(db, user, conversation, request.message, credentials.credentials)
        response.headers.update(metrics())
        return AgentMessageResponse(**result)
    except GeminiError as exc:
        detail: str | dict[str, object] = str(exc)
        diagnostics = getattr(exc, "evaluation_diagnostics", None) or getattr(agent, "evaluation_diagnostics", None)
        if user.is_evaluation_user and isinstance(diagnostics, dict):
            # Synthetic evaluation users may receive partial call/token counts when a turn fails.
            # No request headers, tokens, provider payloads, or credentials are included.
            detail = {"message": str(exc), "evaluation_diagnostics": diagnostics,
                      "code": "rate_limit" if isinstance(exc, GeminiRateLimit) else "provider_error"}
        raise HTTPException(status_code=503, detail=detail, headers=metrics()) from exc
    except Exception as exc:
        if user.is_evaluation_user:
            detail = {"message": "Agent turn failed."}
            diagnostics = getattr(agent, "evaluation_diagnostics", None)
            if isinstance(diagnostics, dict):
                detail["evaluation_diagnostics"] = diagnostics
            raise HTTPException(status_code=500, detail=detail, headers=metrics()) from exc
        raise


@router.get("/conversations/{conversation_id}", response_model=ConversationHistoryResponse)
def get_conversation(
    conversation_id: str, user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    conversation = db.scalar(select(AgentConversation).where(
        AgentConversation.id == conversation_id, AgentConversation.user_id == user.id,
    ))
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    messages = []
    for item in conversation.history or []:
        role = item.get("role")
        text = "".join(part.get("text", "") for part in item.get("parts", []) if isinstance(part, dict))
        if role in {"user", "model"} and text:
            message: dict[str, object] = {"role": "assistant" if role == "model" else "user", "content": text}
            if role == "model" and "demo_view" in item:
                message["demo"] = item["demo_view"]
            if role == "model" and "recommendations" in item:
                message["recommendations"] = item["recommendations"]
            messages.append(message)
    return ConversationHistoryResponse(conversation_id=conversation.id, messages=messages)
