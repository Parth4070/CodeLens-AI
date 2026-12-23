# pyrefly: ignore [missing-import]
from langchain_core.documents import Document

from app.config.settings import settings
from app.services.chunking.splitter import split_by_lines
from app.utils.id_generator import generate_chunk_id


class CodeChunker:
    """
    Converts parsed Python code into LangChain documents: one per import
    block, class summary, method and function. Methods and functions longer
    than the embedding window are split into overlapping line-bounded parts,
    each keeping the symbol header so it stays searchable on its own.
    """

    def __init__(
        self,
        max_chars: int | None = None,
        overlap_lines: int | None = None,
    ):
        self.max_chars = max_chars or settings.CHUNK_MAX_CHARS
        self.overlap_lines = (
            settings.CHUNK_OVERLAP_LINES if overlap_lines is None else overlap_lines
        )

    def create_documents(self, parsed_code: dict, repo_id: str) -> list[Document]:
        documents: list[Document] = []

        file_path = parsed_code["file_path"]
        language = parsed_code["language"]

        base = {
            "repo_id": repo_id,
            "file_path": file_path,
            "language": language,
        }

        # imports
        if parsed_code["imports"]:
            import_lines = [
                self._format_import(item) for item in parsed_code["imports"]
            ]

            documents.append(Document(
                page_content=f"Imports in {file_path}:\n" + "\n".join(import_lines),
                metadata={
                    **base,
                    "chunk_type": "imports",
                    "chunk_id": generate_chunk_id(
                        repo_id=repo_id,
                        file_path=file_path,
                        chunk_type="imports",
                    ),
                },
            ))

        # classes
        for class_info in parsed_code["classes"]:

            method_names = [method["name"] for method in class_info["methods"]]

            content = (
                f"Class: {class_info['name']}\n"
                f"Methods: {', '.join(method_names)}\n"
            )

            if class_info["docstring"]:
                content += f"Description:\n{class_info['docstring']}\n"

            documents.append(Document(
                page_content=content,
                metadata={
                    **base,
                    "chunk_type": "class",
                    "class_name": class_info["name"],
                    "start_line": class_info["start_line"],
                    "end_line": class_info["end_line"],
                    "chunk_id": generate_chunk_id(
                        repo_id=repo_id,
                        file_path=file_path,
                        chunk_type="class",
                        class_name=class_info["name"],
                        start_line=class_info["start_line"],
                    ),
                },
            ))

            for method in class_info["methods"]:
                documents.extend(self._symbol_documents(
                    base=base,
                    chunk_type="method",
                    header=(
                        f"Class: {class_info['name']}\n"
                        f"Method: {method['name']}"
                    ),
                    symbol=method,
                    class_name=class_info["name"],
                ))

        # functions
        for function in parsed_code["functions"]:
            documents.extend(self._symbol_documents(
                base=base,
                chunk_type="function",
                header=f"Function: {function['name']}",
                symbol=function,
                class_name=None,
            ))

        return documents

    def _symbol_documents(
        self,
        base: dict,
        chunk_type: str,
        header: str,
        symbol: dict,
        class_name: str | None,
    ) -> list[Document]:
        code = symbol["code"] or ""
        pieces = split_by_lines(
            code,
            start_line=symbol["start_line"],
            max_chars=self.max_chars,
            overlap_lines=self.overlap_lines,
        )
        if not pieces:
            return []

        documents = []
        total = len(pieces)
        for part, piece in enumerate(pieces):
            part_header = header if total == 1 else f"{header} (part {part + 1}/{total})"
            content = f"{part_header}\n\n{piece.text}"

            # The docstring is the best summary of the symbol: keep it on the
            # first piece (it's inside the code anyway for later pieces' context).
            if part == 0 and symbol["docstring"] and total > 1:
                content = f"{part_header}\nDescription: {symbol['docstring']}\n\n{piece.text}"

            documents.append(Document(
                page_content=content,
                metadata={
                    **base,
                    "chunk_type": chunk_type,
                    "class_name": class_name,
                    "function_name": symbol["name"],
                    "start_line": piece.start_line,
                    "end_line": piece.end_line,
                    "part": part,
                    "chunk_id": generate_chunk_id(
                        repo_id=base["repo_id"],
                        file_path=base["file_path"],
                        chunk_type=chunk_type,
                        class_name=class_name or "",
                        function_name=symbol["name"],
                        start_line=symbol["start_line"],
                        part=part,
                    ),
                },
            ))

        return documents

    @staticmethod
    def _format_import(item: dict) -> str:
        """
        PythonParser emits:
          `import a [as b]`        -> {"module": "a", "name": <asname or None>}
          `from m import n [as b]` -> {"module": "m", "name": "n", "alias": ...}
        """
        if "alias" in item:
            line = f"from {item['module']} import {item['name']}"
            if item.get("alias"):
                line += f" as {item['alias']}"
            return line

        line = f"import {item['module']}"
        if item.get("name"):
            line += f" as {item['name']}"
        return line
