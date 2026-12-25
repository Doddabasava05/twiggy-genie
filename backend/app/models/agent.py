from datetime import datetime
from sqlalchemy import DateTime, ForeignKey, JSON, String, func
from sqlalchemy.orm import Mapped, mapped_column
from app.database.base import Base


class AgentConversation(Base):
    __tablename__ = "agent_conversations"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    history: Mapped[list[dict[str, object]]] = mapped_column(JSON, nullable=False, default=list)
    selected_restaurant_id: Mapped[str | None] = mapped_column(String(16))
    pending_clarification: Mapped[str | None] = mapped_column(String(1000))
    pending_high_value_acknowledgement: Mapped[str | None] = mapped_column(String(128))
    pending_confirmation: Mapped[str | None] = mapped_column(String(128))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
