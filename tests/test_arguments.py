"""Bad arguments and bad files around the CLI: one line and exit 2, never a traceback or a silent fallback."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import write_files
from narrowpy import hooks
from narrowpy.cli import main
from narrowpy.gate import GateError

CYCLE = {
    "app/__init__.py": "",
    "app/a.py": "def one() -> int:\n    from app import b\n    return b.two()\n",
    "app/b.py": "def two() -> int:\n    from app import a\n    return a.one()\n",
}


def run(capsys: pytest.CaptureFixture[str], *argv: str) -> tuple[int, str, str]:
    rc = main(list(argv))
    out = capsys.readouterr()
    return rc, out.out, out.err


@pytest.mark.parametrize("value", ["0", "-3", "x", "1.5"])
def test_max_interface_must_be_a_positive_integer(capsys: pytest.CaptureFixture[str], tmp_path: Path, value: str) -> None:
    write_files(tmp_path, CYCLE)
    with pytest.raises(SystemExit) as exc:
        main(["check", str(tmp_path), "--max-interface", value])
    assert exc.value.code == 2
    assert "--max-interface" in capsys.readouterr().err


def test_explicit_missing_baseline_is_an_error_not_a_silent_full_report(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    write_files(tmp_path, CYCLE)
    rc, _, err = run(capsys, "check", str(tmp_path), "--baseline", str(tmp_path / "typo.json"))
    assert rc == 2
    assert "baseline file not found" in err and "typo.json" in err


def test_default_baseline_may_be_absent(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    write_files(tmp_path, CYCLE)
    rc, _, err = run(capsys, "check", str(tmp_path))
    assert rc == 1 and "not found" not in err


def test_baseline_that_is_a_directory_or_not_utf8(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    write_files(tmp_path, CYCLE)
    rc, _, err = run(capsys, "check", str(tmp_path), "--baseline", str(tmp_path))
    assert rc == 2 and "narrowpy:" in err
    binary = tmp_path / "bl.json"
    binary.write_bytes(b"\xff\xfe\x00")
    rc, _, err = run(capsys, "check", str(tmp_path), "--baseline", str(binary))
    assert rc == 2 and "cannot read the baseline" in err


def test_baseline_output_that_cannot_be_written(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    write_files(tmp_path, CYCLE)
    for target in (tmp_path / "no-such-dir" / "bl.json", tmp_path):
        rc, out, err = run(capsys, "baseline", str(tmp_path), "-o", str(target))
        assert rc == 2 and "cannot write the baseline" in err and out == ""


def test_baseline_on_a_path_that_is_not_a_directory(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    rc, _, err = run(capsys, "baseline", str(tmp_path / "missing"))
    assert rc == 2 and "not a directory" in err
    assert not (tmp_path / "missing").exists()


def test_hook_install_refuses_a_path_that_does_not_exist(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    target = tmp_path / "typo"
    rc, _, err = run(capsys, "hook", "install", str(target))
    assert rc == 2 and "not a directory" in err
    assert not target.exists(), "install must not create directories for a mistyped path"


SETTINGS_FILE = Path(*hooks.SETTINGS_REL)


@pytest.mark.parametrize("body", ["[1, 2]", '"text"', "null", '{"hooks": []}', '{"hooks": {"Stop": {"a": 1}}}',
                                  '{"hooks": {"SessionStart": "x"}}'])
def test_hook_install_never_overwrites_settings_of_an_unexpected_shape(
        capsys: pytest.CaptureFixture[str], tmp_path: Path, body: str) -> None:
    path = tmp_path / SETTINGS_FILE
    path.parent.mkdir(parents=True)
    path.write_text(body, encoding="utf-8")
    rc, _, err = run(capsys, "hook", "install", str(tmp_path))
    assert rc == 2 and "not touching it" in err
    assert path.read_text(encoding="utf-8") == body


def test_hook_install_tolerates_odd_entries_it_does_not_own(tmp_path: Path) -> None:
    path = tmp_path / SETTINGS_FILE
    path.parent.mkdir(parents=True)
    odd = {"hooks": {"Stop": [{"hooks": 5}, "text", {"hooks": [7, {"command": 3}]}]}}
    path.write_text(json.dumps(odd), encoding="utf-8")
    _, changed = hooks.install(tmp_path, "narrowpy")
    assert changed
    stop = json.loads(path.read_text(encoding="utf-8"))["hooks"]["Stop"]
    assert stop[:3] == odd["hooks"]["Stop"], "the user's own entries are kept as they were"
    assert any("narrowpy hook stop" in h["command"] for e in stop[3:] for h in e["hooks"])


def test_hook_install_settings_that_are_not_utf8(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    path = tmp_path / SETTINGS_FILE
    path.parent.mkdir(parents=True)
    path.write_bytes(b"\xff\xfe")
    rc, _, err = run(capsys, "hook", "install", str(tmp_path))
    assert rc == 2 and "cannot read" in err
    assert path.read_bytes() == b"\xff\xfe"


def test_hook_install_unwritable_target_is_a_gate_error(tmp_path: Path) -> None:
    (tmp_path / ".claude").write_text("a file where the directory should be", encoding="utf-8")
    with pytest.raises(GateError, match="cannot write"):
        hooks.install(tmp_path, "narrowpy")
