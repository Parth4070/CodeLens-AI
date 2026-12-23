from app.config.settings import settings
from app.models.retrieval import RetrievedChunk

# Rough token estimate without loading a tokenizer. Code tokenizes denser
# than prose, so err on the safe side.
CHARS_PER_TOKEN = 3.5

# Don't bother adding a truncated chunk smaller than this.
MIN_PARTIAL_TOKENS = 150


def estimate_tokens(text: str) -> int:
    return int(len(text) / CHARS_PER_TOKEN) + 1


class ContextBuilder:
    """
    Formats retrieved chunks into the prompt context, within a token budget.
    Chunks arrive best-first (reranked); they are added in order until the
    budget runs out, truncating the last one if a useful part still fits.
    """

    def __init__(self, max_tokens: int | None = None):
        self.max_tokens = max_tokens or settings.CONTEXT_MAX_TOKENS

    def build(self, chunks: list[RetrievedChunk]) -> tuple[str, list[RetrievedChunk]]:
        """
        Returns (context_text, chunks_actually_used), so the sources shown
        to the user match what the LLM really saw.
        """
        parts: list[str] = []
        used: list[RetrievedChunk] = []
        remaining = self.max_tokens

        for chunk in chunks:
            header = self._header(len(used) + 1, chunk)
            header_tokens = estimate_tokens(header)
            content = chunk.content
            content_tokens = estimate_tokens(content)

            if header_tokens + content_tokens > remaining:
                available = remaining - header_tokens
                # Always give the LLM at least the best chunk, even truncated.
                if available < MIN_PARTIAL_TOKENS and used:
                    break
                max_chars = max(int(available * CHARS_PER_TOKEN), 0)
                content = content[:max_chars].rstrip() + "\n... [truncated]"

            parts.append(f"{header}\n{content}\n")
            used.append(chunk)
            remaining -= header_tokens + estimate_tokens(content)

            if remaining <= MIN_PARTIAL_TOKENS:
                break

        return "\n".join(parts), used

    @staticmethod
    def _header(index: int, chunk: RetrievedChunk) -> str:
        location = chunk.file_path
        if chunk.start_line and chunk.end_line:
            location += f":{chunk.start_line}-{chunk.end_line}"

        symbol = ".".join(s for s in (chunk.class_name, chunk.function_name) if s)

        lines = [f"--- SOURCE {index} ---", f"File: {location}"]
        if symbol:
            lines.append(f"Symbol: {symbol}")
        lines.append(f"Type: {chunk.chunk_type}")
        return "\n".join(lines)
