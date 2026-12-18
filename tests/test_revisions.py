"""`--base REV` when REV cannot be resolved: the message must say why and what to do (CI checkouts are shallow)."""

from __future__ import annotations

from pathlib import Path

import pytest

from conftest import GIT_ENV, commit_all, git, write_files
from narrowpy.cli import main
from narrowpy.discover import Config
from narrowpy.gate import GateError, findings_at

FILES = {"app/__init__.py": "", "app/a.py": "def f() -> int:\n    return 1\n"}


def check(path: Path, rev: str, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    code = main(["check", str(path), "--base", rev])
    return code, capsys.readouterr().err


def test_unknown_revision_names_it_and_the_fix(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    git(tmp_path, "init", "-q", "-b", "main")
    write_files(tmp_path, FILES)
    commit_all(tmp_path)
    code, err = check(tmp_path, "origin/main", capsys)
    assert code == 2
    assert "unknown git revision `origin/main`" in err and "git fetch origin main" in err
    assert "rev-parse" not in err  # the git plumbing command is not the message


def test_no_commits_yet(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    git(tmp_path, "init", "-q", "-b", "main")
    write_files(tmp_path, FILES)
    code, err = check(tmp_path, "HEAD", capsys)
    assert code == 2 and "no commits yet" in err and "rev-parse" not in err


def test_not_a_git_repository(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    write_files(tmp_path, FILES)
    code, err = check(tmp_path, "HEAD", capsys)
    assert code == 2 and "not inside a git repository" in err and "rev-parse" not in err


def test_shallow_clone_says_to_fetch_history(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    origin, clone = tmp_path / "origin", tmp_path / "clone"
    origin.mkdir()
    git(origin, "init", "-q", "-b", "main")
    write_files(origin, FILES)
    commit_all(origin, "one")
    write_files(origin, {"app/b.py": "X = 1\n"})
    commit_all(origin, "two")
    import subprocess
    subprocess.run(["git", "clone", "-q", "--depth", "1", origin.as_uri(), str(clone)], check=True, env=GIT_ENV)
    code, err = check(clone, "HEAD~1", capsys)
    assert code == 2
    assert "shallow clone" in err and "fetch-depth: 0" in err and "git fetch --unshallow" in err
    # after fetching the history the same command works
    git(clone, "fetch", "-q", "--unshallow")
    assert findings_at(clone, "HEAD~1", Config()) == {}


def test_findings_at_raises_gate_error(tmp_path: Path) -> None:
    git(tmp_path, "init", "-q", "-b", "main")
    write_files(tmp_path, FILES)
    commit_all(tmp_path)
    with pytest.raises(GateError, match="unknown git revision"):
        findings_at(tmp_path, "nope", Config())
