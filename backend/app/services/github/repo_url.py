import re
from dataclasses import dataclass
from urllib.parse import urlparse

_SAFE_SEGMENT = re.compile(r"^[A-Za-z0-9._-]+$")
_REPO_ID = re.compile(r"^[A-Za-z0-9._-]+__[A-Za-z0-9._-]+$")


@dataclass(frozen=True)
class RepoRef:
    url: str
    owner: str
    name: str

    @property
    def repo_id(self) -> str:
        """
        Unique id for the repository, used as the Qdrant `repo_id` payload
        and as the workspace folder name. Including the owner keeps
        `alice/utils` and `bob/utils` apart.
        """
        return f"{self.owner}__{self.name}"

    @property
    def full_name(self) -> str:
        return f"{self.owner}/{self.name}"


def parse_repo_url(repo_url: str) -> RepoRef:
    """
    Parse and validate a `https://<host>/<owner>/<repo>[.git]` URL.

    Raises ValueError for anything else (local paths, file://, ssh, URLs
    without owner/repo, unsafe characters).
    """
    raw = (repo_url or "").strip()
    parsed = urlparse(raw)

    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError(
            "Repository URL must look like https://github.com/<owner>/<repo>"
        )

    segments = [s for s in parsed.path.split("/") if s]
    if len(segments) < 2:
        raise ValueError(
            "Repository URL must include both owner and repository name, "
            "e.g. https://github.com/<owner>/<repo>"
        )

    owner, name = segments[0], segments[1]
    if name.endswith(".git"):
        name = name[:-4]

    for segment in (owner, name):
        if not _SAFE_SEGMENT.match(segment) or segment in (".", ".."):
            raise ValueError(f"Invalid owner or repository name: '{segment}'")

    clean_url = f"{parsed.scheme}://{parsed.hostname}/{owner}/{name}.git"
    return RepoRef(url=clean_url, owner=owner, name=name)


def is_valid_repo_id(repo_id: str) -> bool:
    return bool(_REPO_ID.match(repo_id or "")) and ".." not in repo_id
