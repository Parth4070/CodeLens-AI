from app.models.ask import ChatTurn
from app.models.retrieval import RetrievedChunk
from app.services.rag.context_builder import ContextBuilder, estimate_tokens
from app.services.rag.rag_service import NO_CONTEXT_ANSWER, RAGService


def chunk(content, path="a.py", **kw):
    return RetrievedChunk(content=content, file_path=path, chunk_type="function", **kw)


class TestContextBuilder:
    def test_stays_within_budget_and_reports_used_chunks(self):
        ctx, used = ContextBuilder(max_tokens=5000).build([chunk("y" * 30000, f"f{i}.py") for i in range(5)])
        assert estimate_tokens(ctx) <= 5000 + 50
        assert len(used) == 1
        assert "[truncated]" in ctx

    def test_small_chunks_all_fit_with_locations(self):
        chunks = [chunk("z" * 1000, f"s{i}.py", start_line=1, end_line=5, class_name="C", function_name="f")
                  for i in range(5)]
        ctx, used = ContextBuilder(max_tokens=5000).build(chunks)
        assert len(used) == 5
        assert "File: s4.py:1-5" in ctx
        assert "Symbol: C.f" in ctx

    def test_empty(self):
        assert ContextBuilder().build([]) == ("", [])


class TestAsk:
    def test_answer_and_sources(self, rag_service, stub_llm, indexed_repo):
        out = rag_service.ask("how is the sha256 hash computed?", "acme__demo", top_k=3)
        assert out.answer == "stub answer"
        assert out.sources[0].function_name == "calculate_hash"
        assert out.sources[0].url.startswith("https://github.com/acme/demo/blob/abc123/")
        assert out.standalone_question == "how is the sha256 hash computed?"
        # no history -> no rewrite call, one answer call with system+human roles
        assert stub_llm.condense_calls == []
        assert [m.type for m in stub_llm.answer_calls[0]] == ["system", "human"]

    def test_no_chunks_skips_llm(self, rag_service, stub_llm):
        out = rag_service.ask("anything", "nobody__nothing")
        assert out.answer == NO_CONTEXT_ANSWER
        assert out.sources == []
        assert stub_llm.calls == []


class TestConversationMemory:
    HISTORY = [
        ChatTurn(role="user", content="What does calculate_hash do?"),
        ChatTurn(role="assistant", content="It returns the sha256 hex digest of data."),
    ]

    def test_follow_up_is_rewritten_and_used_for_retrieval(self, rag_service, stub_llm, indexed_repo):
        stub_llm.rewrite = "Which hash algorithm does calculate_hash use?"
        out = rag_service.ask("which algorithm does it use?", "acme__demo", top_k=3, history=self.HISTORY)

        assert out.standalone_question == "Which hash algorithm does calculate_hash use?"
        assert out.sources[0].function_name == "calculate_hash"

        condense = stub_llm.condense_calls[0]
        assert "calculate_hash" in condense[1].content          # transcript included
        assert "which algorithm does it use?" in condense[1].content

    def test_history_passed_as_chat_turns(self, rag_service, stub_llm, indexed_repo):
        stub_llm.rewrite = "Which hash algorithm does calculate_hash use?"
        rag_service.ask("which algorithm does it use?", "acme__demo", history=self.HISTORY)

        messages = stub_llm.answer_calls[0]
        assert [m.type for m in messages] == ["system", "human", "ai", "human"]
        assert messages[1].content == "What does calculate_hash do?"
        assert "which algorithm does it use?" in messages[-1].content
        assert "Interpreted as: Which hash algorithm" in messages[-1].content

    def test_rewrite_failure_falls_back_to_original(self, rag_service, stub_llm, indexed_repo):
        stub_llm.rewrite = None  # StubLLM raises
        out = rag_service.ask("how is the hash computed?", "acme__demo", history=self.HISTORY)
        assert out.standalone_question == "how is the hash computed?"
        assert out.answer == "stub answer"

    def test_overlong_rewrite_is_rejected(self, rag_service, stub_llm, indexed_repo):
        stub_llm.rewrite = "x" * 5000
        out = rag_service.ask("hash?", "acme__demo", history=self.HISTORY)
        assert out.standalone_question == "hash?"

    def test_clean_rewrite(self):
        assert RAGService._clean_rewrite('Standalone question: "Where is X?"') == "Where is X?"
        assert RAGService._clean_rewrite("  Where is X?  ") == "Where is X?"

    def test_select_history_turn_limit(self):
        turns = [ChatTurn(role="user" if i % 2 == 0 else "assistant", content=f"m{i}") for i in range(20)]
        selected = RAGService.select_history(turns)
        assert [t.content for t in selected] == [f"m{i}" for i in range(14, 20)]

    def test_select_history_token_budget_keeps_newest(self):
        turns = [
            ChatTurn(role="user", content="old " * 2000),
            ChatTurn(role="assistant", content="a" * 6000),   # ~1700 tokens > budget
            ChatTurn(role="user", content="newest question"),
        ]
        selected = RAGService.select_history(turns)
        assert selected[-1].content == "newest question"
        assert sum(estimate_tokens(t.content) for t in selected) <= 1500 + 5
        assert all(t.content != "old " * 2000 for t in selected)

    def test_select_history_ignores_blank(self):
        assert RAGService.select_history([ChatTurn(role="user", content="  ")]) == []


class TestStream:
    def test_event_sequence(self, rag_service, indexed_repo):
        prepared = rag_service.prepare("how is the hash computed", "acme__demo", top_k=2)
        events = list(rag_service.stream(prepared))

        assert events[0]["type"] == "meta"
        assert events[0]["sources"][0]["function_name"] == "calculate_hash"
        assert events[-1] == {"type": "done"}
        text = "".join(e["content"] for e in events if e["type"] == "token")
        assert text.strip() == "stub answer"

    def test_no_context_streams_fallback_answer(self, rag_service, stub_llm):
        events = list(rag_service.stream(rag_service.prepare("q", "nobody__nothing")))
        assert [e["type"] for e in events] == ["meta", "token", "done"]
        assert events[1]["content"] == NO_CONTEXT_ANSWER
        assert stub_llm.calls == []
