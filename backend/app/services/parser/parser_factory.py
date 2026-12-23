from pathlib import Path

from app.services.parser.base_parser import BaseParser
from app.services.parser.text_parser import TextParser
from app.services.parser.python_parser import PythonParser


class ParserFactory:
    """
    Single source of truth for which files CodeLens can index.
    FileFilter uses `is_supported`, so the filter and the parsers can't
    drift apart.
    """

    # Parsed into AST-level chunks (classes, methods, functions, imports).
    CODE_EXTENSIONS = {
        ".py",
    }

    # Indexed as line-split text. Source languages without an AST parser
    # yet live here until tree-sitter support lands.
    TEXT_EXTENSIONS = {
        # docs / config
        ".md", ".rst", ".txt", ".json", ".yaml", ".yml", ".toml", ".ini", ".cfg",
        # source code without a dedicated parser yet
        ".js", ".jsx", ".ts", ".tsx", ".java", ".kt", ".go", ".rs",
        ".c", ".h", ".cpp", ".hpp", ".cc", ".cs", ".rb", ".php", ".swift",
        ".scala", ".sh", ".sql",
    }

    TEXT_FILENAMES = {
        "README",
        "LICENSE",
        "Dockerfile",
        "Makefile",
    }

    @classmethod
    def is_supported(cls, file_path: Path) -> bool:
        extension = file_path.suffix.lower()
        return (
            extension in cls.CODE_EXTENSIONS
            or extension in cls.TEXT_EXTENSIONS
            or file_path.name in cls.TEXT_FILENAMES
        )

    @classmethod
    def get_parser(cls, file_path: Path) -> BaseParser:

        extension = file_path.suffix.lower()

        if extension in cls.CODE_EXTENSIONS:
            return PythonParser()

        if extension in cls.TEXT_EXTENSIONS or file_path.name in cls.TEXT_FILENAMES:
            return TextParser()

        raise ValueError(
            f"Unsupported file type: {extension or file_path.name}"
        )
