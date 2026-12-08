import pytest

from doc_agent.tools import RepoTools, ToolError


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "main.py").write_text("def main():\n    print('hi')\n" + "x = 1\n" * 50)
    (tmp_path / "README.md").write_text("# Demo\n")
    (tmp_path / ".env").write_text("API_KEY=secret\n")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("[core]\n")
    (tmp_path / "logo.png").write_bytes(b"\x89PNG\0\0\0")
    return tmp_path


def make(repo, approve=lambda c: (True, ""), budget=60_000):
    return RepoTools(repo, repo / "docs" / "ARCH.md", approve, read_budget_chars=budget)


def test_list_files_skips_ignored_dirs(repo):
    out = make(repo).list_files(".", 2)
    assert "main.py" in out and "README.md" in out
    assert ".git" not in out


def test_read_file_numbers_lines_and_tracks_budget(repo):
    tools = make(repo)
    out = tools.read_file("app/main.py", 1, 2)
    assert "   1 def main():" in out
    assert tools.chars_read > 0
    assert tools.files_read == {"app/main.py"}


@pytest.mark.parametrize("path", ["../outside.txt", "/etc/passwd", ".git/config"])
def test_paths_outside_repo_or_ignored_are_refused(repo, path):
    with pytest.raises(ToolError):
        make(repo).read_file(path, 1, 10)


def test_secrets_and_binaries_are_never_read(repo):
    tools = make(repo)
    with pytest.raises(ToolError, match="secrets"):
        tools.read_file(".env", 1, 5)
    with pytest.raises(ToolError, match="binary"):
        tools.read_file("logo.png", 1, 5)
    assert "API_KEY" not in tools.search_code("API_KEY")


def test_read_budget_is_enforced(repo):
    tools = make(repo, budget=100)
    with pytest.raises(ToolError, match="budget"):
        tools.read_file("app/main.py", 1, 52)


def test_search_code(repo):
    assert "app/main.py:1: def main():" in make(repo).search_code(r"def \w+")
    with pytest.raises(ToolError, match="Invalid regex"):
        make(repo).search_code("(")


def test_write_rejects_hallucinated_paths(repo):
    tools = make(repo)
    with pytest.raises(ToolError, match="app/server.py"):
        tools.write_document("See `app/server.py` and `app/main.py`.")
    assert not tools.written


def test_write_requires_human_approval(repo):
    tools = make(repo, approve=lambda c: (False, "add a diagram"))
    out = tools.write_document("See `app/main.py`.")
    assert "add a diagram" in out
    assert not (repo / "docs" / "ARCH.md").exists()

    tools = make(repo)
    tools.write_document("See `main.py`.")
    assert (repo / "docs" / "ARCH.md").read_text() == "See `main.py`."
