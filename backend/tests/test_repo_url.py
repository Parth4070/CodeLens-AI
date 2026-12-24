import pytest

from app.services.github.clone_service import CloneService
from app.services.github.repo_url import build_source_url, is_valid_repo_id, parse_repo_url


@pytest.mark.parametrize("url", [
    "https://github.com/psf/requests",
    "https://github.com/psf/requests/",
    "https://github.com/psf/requests.git",
    "https://GitHub.com/psf/requests/tree/main/src",
    "  https://github.com/psf/requests  ",
])
def test_parse_repo_url_variants(url):
    ref = parse_repo_url(url)
    assert ref.owner == "psf"
    assert ref.name == "requests"
    assert ref.host == "github.com"
    assert ref.repo_id == "psf__requests"
    assert ref.full_name == "psf/requests"
    assert ref.url == "https://github.com/psf/requests.git"


def test_same_name_different_owner_gives_different_ids():
    assert parse_repo_url("https://github.com/a/utils").repo_id != parse_repo_url("https://github.com/b/utils").repo_id


@pytest.mark.parametrize("url", [
    "file:///etc/passwd",
    "github.com/a/b",
    "ssh://git@github.com/a/b",
    "https://github.com/onlyowner",
    "https://github.com/a/..",
    "https://github.com/a/b%20c",
    "",
])
def test_parse_repo_url_rejects(url):
    with pytest.raises(ValueError):
        parse_repo_url(url)


def test_is_valid_repo_id():
    assert is_valid_repo_id("psf__requests")
    assert not is_valid_repo_id("..")
    assert not is_valid_repo_id("a/../b")
    assert not is_valid_repo_id("requests")
    assert not is_valid_repo_id("")


def test_repo_path_blocks_traversal(tmp_path):
    service = CloneService(workspace=tmp_path)
    assert service.repo_path("psf__requests") == (tmp_path / "psf__requests").resolve()
    for bad in ["..", "../etc", "a__b/../../x", "psf"]:
        with pytest.raises(ValueError):
            service.repo_path(bad)


class TestBuildSourceUrl:
    def test_github_line_range(self):
        url = build_source_url("github.com", "psf", "requests", "abc", "src/api.py", 10, 20)
        assert url == "https://github.com/psf/requests/blob/abc/src/api.py#L10-L20"

    def test_github_single_line(self):
        url = build_source_url("github.com", "o", "r", "abc", "a.py", 5, 5)
        assert url == "https://github.com/o/r/blob/abc/a.py#L5"

    def test_github_no_lines(self):
        assert build_source_url("github.com", "o", "r", "abc", "a.py") == "https://github.com/o/r/blob/abc/a.py"

    def test_markdown_uses_plain_view(self):
        url = build_source_url("github.com", "o", "r", "abc", "README.md", 1, 5)
        assert url == "https://github.com/o/r/blob/abc/README.md?plain=1#L1-L5"

    def test_path_is_url_encoded(self):
        url = build_source_url("github.com", "o", "r", "abc", "docs/my file.py", 1, 2)
        assert "docs/my%20file.py" in url

    def test_gitlab(self):
        url = build_source_url("gitlab.com", "o", "r", "abc", "a.py", 3, 9)
        assert url == "https://gitlab.com/o/r/-/blob/abc/a.py#L3-9"

    def test_bitbucket(self):
        url = build_source_url("bitbucket.org", "o", "r", "abc", "a.py", 3, 9)
        assert url == "https://bitbucket.org/o/r/src/abc/a.py#lines-3:9"

    def test_missing_metadata_returns_none(self):
        assert build_source_url(None, "o", "r", "abc", "a.py", 1, 2) is None
        assert build_source_url("github.com", "o", "r", None, "a.py", 1, 2) is None
