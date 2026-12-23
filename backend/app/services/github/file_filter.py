from pathlib import Path

from app.config.settings import settings
from app.services.parser.parser_factory import ParserFactory


class FileFilter:
    """
    Determines which repository files should be processed.
    Supported file types come from ParserFactory.
    """

    IGNORED_DIRECTORIES = {
        ".git",
        ".venv",
        "venv",
        "env",
        "__pycache__",
        "node_modules",
        "dist",
        "build",
        "coverage",
        ".idea",
        ".vscode",
        ".next",
        "target",
        "vendor",
    }

    # Large, generated, and useless for answering questions.
    IGNORED_FILENAMES = {
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "poetry.lock",
        "Cargo.lock",
        "composer.lock",
    }

    def __init__(self, max_file_bytes: int | None = None):
        self.max_file_bytes = max_file_bytes or settings.MAX_FILE_BYTES

    def should_include(self, path: Path, root: Path | None = None) -> bool:
        relative_parts = path.relative_to(root).parts if root else path.parts

        if any(part in self.IGNORED_DIRECTORIES for part in relative_parts):
            return False

        if path.name in self.IGNORED_FILENAMES:
            return False

        if path.name.endswith((".min.js", ".min.css")):
            return False

        if not ParserFactory.is_supported(path):
            return False

        try:
            if path.stat().st_size > self.max_file_bytes:
                return False
        except OSError:
            return False

        return True

    def filter_files(self, files: list[Path], root: Path | None = None) -> list[Path]:
        return [
            file
            for file in files
            if self.should_include(file, root)
        ]
