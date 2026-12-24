from pathlib import Path

import pytest

from app.services.github.file_filter import FileFilter
from app.services.parser.parser_factory import ParserFactory
from app.services.parser.python_parser import PythonParser
from app.services.parser.text_parser import TextParser


@pytest.mark.parametrize("name, parser", [
    ("a.py", PythonParser),
    ("a.js", TextParser),
    ("a.ts", TextParser),
    ("a.go", TextParser),
    ("README.md", TextParser),
    ("Dockerfile", TextParser),
])
def test_parser_factory_supported(name, parser):
    assert ParserFactory.is_supported(Path(name))
    assert isinstance(ParserFactory.get_parser(Path(name)), parser)


@pytest.mark.parametrize("name", ["a.png", "a.exe", "a.zip", "noext"])
def test_parser_factory_unsupported(name):
    assert not ParserFactory.is_supported(Path(name))
    with pytest.raises(ValueError):
        ParserFactory.get_parser(Path(name))


def test_file_filter(tmp_path):
    root = tmp_path / "build" / "repo"   # "build" above the root must not matter
    (root / "src").mkdir(parents=True)
    (root / "node_modules").mkdir()
    files = {
        "src/app.py": "x = 1",
        "src/app.min.js": "x",
        "src/ui.tsx": "x",
        "node_modules/lib.js": "x",
        "package-lock.json": "{}",
        "logo.png": "x",
        "big.py": "x" * 2000,
    }
    for rel, content in files.items():
        (root / rel).write_text(content)

    kept = FileFilter(max_file_bytes=1000).filter_files(
        [root / rel for rel in files], root=root
    )
    assert sorted(p.relative_to(root).as_posix() for p in kept) == ["src/app.py", "src/ui.tsx"]


def test_filter_only_accepts_what_parsers_handle(tmp_path):
    """The filter and the parsers must never disagree (the old crash)."""
    for ext in ParserFactory.CODE_EXTENSIONS | ParserFactory.TEXT_EXTENSIONS:
        path = tmp_path / f"f{ext}"
        path.write_text("x")
        if FileFilter().should_include(path, root=tmp_path):
            ParserFactory.get_parser(path)  # must not raise
