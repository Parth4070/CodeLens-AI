from typing import Literal

from pydantic import BaseModel, Field


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=20000)


class AskRequest(BaseModel):
    repo_id: str = Field(min_length=1)
    question: str = Field(min_length=1, max_length=4000)
    top_k: int = Field(default=5, ge=1, le=20)
    # Previous turns of this conversation, oldest first, NOT including
    # `question`. Enables follow-ups like "and where is it called?".
    history: list[ChatTurn] = Field(default_factory=list, max_length=50)
