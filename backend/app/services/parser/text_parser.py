from pathlib import Path

from app.services.parser.base_parser import BaseParser

_LANGUAGE_BY_EXTENSION = {
    ".js": "javascript", ".jsx": "javascript",
    ".ts": "typescript", ".tsx": "typescript",
    ".java": "java", ".kt": "kotlin", ".go": "go", ".rs": "rust",
    ".c": "c", ".h": "c", ".cpp": "cpp", ".hpp": "cpp", ".cc": "cpp",
    ".cs": "csharp", ".rb": "ruby", ".php": "php", ".swift": "swift",
    ".scala": "scala", ".sh": "shell", ".sql": "sql",
    ".md": "markdown", ".rst": "rst",
    ".json": "json", ".yaml": "yaml", ".yml": "yaml", ".toml": "toml",
}


class TextParser(BaseParser):
    """
    Parser for plain-text, documentation, config, and source files that
    don't have a dedicated AST parser yet.
    """

    def parse(self, file_path: Path) -> dict:

        content = file_path.read_text(
            encoding="utf-8",
            errors="ignore"
        )

        return {
            "file_path": str(file_path),
            "language": _LANGUAGE_BY_EXTENSION.get(file_path.suffix.lower(), "text"),
            "content": content,
        }
