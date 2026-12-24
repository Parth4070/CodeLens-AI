import os
import shutil
import stat
from dataclasses import dataclass
from pathlib import Path

from git import Repo

from app.config.settings import settings
from app.services.github.repo_url import RepoRef, is_valid_repo_id


@dataclass(frozen=True)
class ClonedRepo:
    path: Path
    commit_sha: str | None


class CloneService:
    """
    Responsible for cloning Git repositories into the workspace.
    """

    def __init__(self, workspace: Path | None = None):
        self.workspace = Path(workspace or settings.WORKSPACE_DIR)
        self.workspace.mkdir(parents=True, exist_ok=True)

    def repo_path(self, repo_id: str) -> Path:
        """
        Workspace folder for a repo_id. Rejects ids that could escape
        the workspace (path traversal).
        """
        if not is_valid_repo_id(repo_id):
            raise ValueError(f"Invalid repository id: '{repo_id}'")

        path = (self.workspace / repo_id).resolve()
        if path.parent != self.workspace.resolve():
            raise ValueError(f"Invalid repository id: '{repo_id}'")

        return path

    def clone_repository(self, repo: RepoRef) -> ClonedRepo:
        destination = self.repo_path(repo.repo_id)

        if destination.exists():
            self._remove_directory(destination)

        try:
            Repo.clone_from(
                repo.url,
                destination,
                depth=1
            )
        except Exception as e:
            if destination.exists():
                self._remove_directory(destination)

            err_msg = str(e)
            lowered = err_msg.lower()
            if "not found" in lowered:
                raise ValueError(
                    f"Repository not found: '{repo.full_name}'. Please verify the URL and ensure the repository is public."
                ) from e
            elif "permission denied" in lowered or "authentication failed" in lowered:
                raise ValueError(
                    f"Access denied to '{repo.full_name}'. Please ensure the repository is public."
                ) from e
            else:
                raise ValueError(f"Failed to clone repository: {err_msg.strip()}") from e

        # Remember the exact commit before dropping .git: citations link to it.
        try:
            commit_sha = Repo(destination).head.commit.hexsha
        except Exception:
            commit_sha = None

        git_directory = destination / ".git"

        if git_directory.exists():
            self._remove_directory(git_directory)

        return ClonedRepo(path=destination, commit_sha=commit_sha)

    @staticmethod
    def _remove_directory(path: Path):
        """
        Remove a directory while handling read-only files.
        """

        def on_error(func, path, exc_info):
            os.chmod(path, stat.S_IWRITE)
            func(path)

        shutil.rmtree(
            path,
            onerror=on_error
        )
