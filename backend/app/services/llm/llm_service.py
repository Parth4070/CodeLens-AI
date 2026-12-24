from typing import Iterator

# pyrefly: ignore [missing-import]
from langchain_core.messages import BaseMessage

from app.config.settings import settings
from app.utils.logger import logger


class LLMService:

    def __init__(self):
        provider = settings.LLM_PROVIDER.lower()
        model = settings.llm_model

        if provider == "groq":
            if not settings.GROQ_API_KEY:
                raise ValueError("LLM_PROVIDER=groq requires GROQ_API_KEY to be set.")

            from langchain_groq import ChatGroq

            self.llm = ChatGroq(
                model=model,
                temperature=0,
                api_key=settings.GROQ_API_KEY,
            )

        elif provider == "ollama":
            from langchain_ollama import ChatOllama

            self.llm = ChatOllama(
                model=model,
                base_url=settings.OLLAMA_BASE_URL,
                temperature=0,
                # Without this Ollama uses its small default window and
                # silently drops the start of long prompts.
                num_ctx=settings.OLLAMA_NUM_CTX,
            )

        else:
            raise ValueError(
                f"Unknown LLM_PROVIDER '{settings.LLM_PROVIDER}' (use 'ollama' or 'groq')."
            )

        logger.info(f"LLM provider: {provider}, model: {model}")

    def generate(self, messages: str | list[BaseMessage]) -> str:
        """
        Accepts a plain prompt or a list of chat messages. Passing messages
        keeps system/human roles intact instead of flattening them.
        """
        response = self.llm.invoke(messages)

        return response.content

    def stream(self, messages: str | list[BaseMessage]) -> Iterator[str]:
        """
        Yield the answer as text fragments as the model produces them.
        """
        for chunk in self.llm.stream(messages):
            content = chunk.content
            if isinstance(content, str):
                if content:
                    yield content
            else:
                # Some providers send a list of content parts.
                for part in content or []:
                    text = part.get("text") if isinstance(part, dict) else str(part)
                    if text:
                        yield text
