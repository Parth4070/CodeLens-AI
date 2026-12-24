from app.services.chunking.code_chunker import CodeChunker
from app.services.chunking.splitter import split_by_lines
from app.services.chunking.text_chunker import TextChunker
from app.services.parser.python_parser import PythonParser


class TestSplitter:
    def test_short_text_is_one_piece(self):
        pieces = split_by_lines("a\nb\nc", start_line=7)
        assert len(pieces) == 1
        assert (pieces[0].start_line, pieces[0].end_line) == (7, 9)

    def test_empty_text(self):
        assert split_by_lines("") == []

    def test_long_text_split_with_overlap_and_line_numbers(self):
        text = "\n".join(f"line {i} " + "x" * 50 for i in range(1, 201))
        pieces = split_by_lines(text, start_line=10, max_chars=1500, overlap_lines=3)

        assert len(pieces) > 1
        assert all(len(p.text) <= 1500 for p in pieces)
        assert pieces[0].start_line == 10
        assert pieces[-1].end_line == 209
        # consecutive pieces share exactly `overlap_lines` lines
        assert pieces[1].start_line == pieces[0].end_line - 2
        # the text of each piece matches its line numbers
        assert pieces[1].text.splitlines()[0].startswith(f"line {pieces[1].start_line - 9} ")

    def test_single_huge_line_is_hard_wrapped(self):
        pieces = split_by_lines("a" * 5000, max_chars=1500)
        assert len(pieces) == 4
        assert all(len(p.text) <= 1500 for p in pieces)

    def test_always_makes_progress_with_large_overlap(self):
        text = "\n".join("y" * 600 for _ in range(10))
        pieces = split_by_lines(text, max_chars=1500, overlap_lines=50)
        assert len(pieces) < 20  # terminates, no infinite loop


class TestCodeChunker:
    def test_import_formatting(self):
        fmt = CodeChunker._format_import
        assert fmt({"module": "numpy", "name": "np"}) == "import numpy as np"
        assert fmt({"module": "os", "name": None}) == "import os"
        assert fmt({"module": "os", "name": "path", "alias": None}) == "from os import path"
        assert fmt({"module": "a", "name": "b", "alias": "c"}) == "from a import b as c"

    def test_documents_from_python_file(self, tmp_path):
        from tests.conftest import BILLING_PY

        file = tmp_path / "billing.py"
        file.write_text(BILLING_PY)
        parsed = PythonParser().parse(file)
        parsed["file_path"] = "pkg/billing.py"

        docs = CodeChunker().create_documents(parsed, "acme__demo")
        types = {d.metadata["chunk_type"] for d in docs}
        assert types == {"imports", "class", "method", "function"}

        imports = next(d for d in docs if d.metadata["chunk_type"] == "imports")
        assert "import numpy as np" in imports.page_content

        # property getter + setter share a name but not an id
        ids = [d.metadata["chunk_id"] for d in docs]
        assert len(ids) == len(set(ids))
        setters = [d for d in docs if d.metadata.get("function_name") == "amount"]
        assert len(setters) == 2

        # long function is split into labelled parts with line numbers
        parts = [d for d in docs if d.metadata.get("function_name") == "big_function"]
        assert len(parts) > 1
        assert all(len(d.page_content) < 1700 for d in parts)
        assert "(part 1/" in parts[0].page_content
        assert parts[0].metadata["start_line"] < parts[-1].metadata["start_line"]

        assert all(d.metadata["repo_id"] == "acme__demo" for d in docs)
        assert all(d.metadata["file_path"] == "pkg/billing.py" for d in docs)

    def test_chunk_ids_differ_between_repos(self, tmp_path):
        file = tmp_path / "m.py"
        file.write_text("def f():\n    return 1\n")
        parsed = PythonParser().parse(file)
        parsed["file_path"] = "m.py"
        a = CodeChunker().create_documents(parsed, "a__x")
        b = CodeChunker().create_documents(parsed, "b__x")
        assert {d.metadata["chunk_id"] for d in a}.isdisjoint({d.metadata["chunk_id"] for d in b})


class TestTextChunker:
    def test_text_chunks_have_lines_and_parts(self):
        content = "\n".join(f"paragraph {i} " + "words " * 30 for i in range(100))
        docs = TextChunker().create_documents(
            {"file_path": "docs/guide.md", "language": "markdown", "content": content},
            "acme__demo",
        )
        assert len(docs) > 1
        assert docs[0].metadata["start_line"] == 1
        assert [d.metadata["part"] for d in docs] == list(range(len(docs)))
        assert len({d.metadata["chunk_id"] for d in docs}) == len(docs)

    def test_whitespace_only_file_produces_nothing(self):
        docs = TextChunker().create_documents(
            {"file_path": "empty.txt", "language": "text", "content": "   \n\n  "},
            "acme__demo",
        )
        assert docs == []
