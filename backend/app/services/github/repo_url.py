import re
from dataclasses import dataclass
from urllib.parse import quote, urlparse

_SAFE_SEGMENT = re.compile(r"^[A-Za-z0-9._-]+$")
_REPO_ID = re.compile(r"^[A-Za-z0-9._-]+__[A-Za-z0-9._-]+$")


@dataclass(frozen=True)
class RepoRef:
    url: str
    owner: str
    name: str
    host: str = "github.com"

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

    host = parsed.hostname.lower()
    clean_url = f"{parsed.scheme}://{host}/{owner}/{name}.git"
    return RepoRef(url=clean_url, owner=owner, name=name, host=host)


def is_valid_repo_id(repo_id: str) -> bool:
    return bool(_REPO_ID.match(repo_id or "")) and ".." not in repo_id


def build_source_url(
    host: str | None,
    owner: str | None,
    name: str | None,
    commit_sha: str | None,
    file_path: str,
    start_line: int | None = None,
    end_line: int | None = None,
) -> str | None:
    """
    Permalink to a file (and line range) at the indexed commit, so a
    citation keeps pointing at the code the answer was based on.
    Returns None when the repo metadata is missing (e.g. old indexes).
    """
    if not (host and owner and name and commit_sha and file_path):
        return None

    base = f"https://{host}/{owner}/{name}"
    path = quote(file_path)

    if "gitlab" in host:
        url = f"{base}/-/blob/{commit_sha}/{path}"
        if start_line:
            url += f"#L{start_line}" + (f"-{end_line}" if end_line and end_line != start_line else "")
        return url

    if "bitbucket" in host:
        url = f"{base}/src/{commit_sha}/{path}"
        if start_line:
            url += f"#lines-{start_line}" + (f":{end_line}" if end_line and end_line != start_line else "")
        return url

    # GitHub (and GitHub-compatible hosts such as Gitea).
    url = f"{base}/blob/{commit_sha}/{path}"
    if start_line:
        # Rendered markdown has no line anchors; ask for the plain view.
        if file_path.lower().endswith((".md", ".rst", ".markdown")):
            url += "?plain=1"
        url += f"#L{start_line}" + (f"-L{end_line}" if end_line and end_line != start_line else "")
    return url
