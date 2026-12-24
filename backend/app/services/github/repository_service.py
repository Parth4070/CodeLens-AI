from pathlib import Path

from app.services.github.file_filter import FileFilter
from app.services.github.repository_scanner import RepositoryScanner


class RepositoryService:

    def __init__(self):
        self.scanner = RepositoryScanner()
        self.file_filter = FileFilter()

    def get_source_files(self, repository_path: Path) -> list[Path]:
        all_files = self.scanner.scan_repository(repository_path)

        # Pass the root so ignored-directory checks only look inside the
        # repo (the workspace path itself may contain e.g. "build").
        return self.file_filter.filter_files(all_files, root=repository_path)
