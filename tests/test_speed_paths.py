"""The fast paths must give exactly what the slow, obvious ones did (they exist for large projects)."""

from __future__ import annotations

import ast
import gc
import os
import subprocess
import sys
import sysconfig
from pathlib import Path

import pytest

from conftest import write_files
from narrowpy import lints
from narrowpy.astwalk import children, walk
from narrowpy.discover import Config
from narrowpy.facts import Facts, collect
from narrowpy.lints import shallow
from narrowpy.project import Project
from narrowpy.types import clear_caches, module_nodes, module_scope_nodes, own_nodes, own_scope

STDLIB = Path(sysconfig.get_paths()["stdlib"])


def _trees() -> list[ast.Module]:
    out = []
    for name in ("argparse.py", "ast.py", "json/decoder.py", "dataclasses.py", "pathlib/_local.py", "pathlib.py", "typing.py"):
        f = STDLIB / name
        if f.is_file():
            out.append(ast.parse(f.read_text(encoding="utf-8")))
    assert out
    return out


def test_children_and_walk_match_ast_in_order() -> None:
    for tree in _trees():
        assert list(walk(tree)) == list(ast.walk(tree))
        for n in ast.walk(tree):
            assert children(n) == list(ast.iter_child_nodes(n))


def test_own_scope_parents_are_the_real_parents() -> None:
    checked = 0
    for tree in _trees():
        real = {c: p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
        scopes = [t for t in ast.walk(tree) if isinstance(t, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
        for root in scopes:
            checked += 1
            nodes, parent = own_scope(root)
            assert nodes == own_nodes(root)
            assert all(parent[n] is real[n] for n in nodes if hasattr(n, "lineno"))
        nodes, parent = module_scope_nodes(tree)
        assert nodes == module_nodes(tree)
        assert all(parent[n] is real[n] for n in nodes if hasattr(n, "lineno"))
    assert checked > 50  # the stdlib files differ between Python versions; together they have plenty of scopes


def _slow_shown(facts: Facts, fns: dict[str, shallow.Fn], modules: set[str]) -> dict[str, object]:
    """The first implementation: scan every reference and method use for every unit."""
    shown: dict[str, object] = {}
    for r in facts.references:
        if r.module in modules or r.target.kind != "function":
            continue
        if r.target.qualname in fns:
            shown.setdefault(r.target.qualname, r.site)
    for u in facts.method_uses:
        if u.module in modules:
            continue
        q = f"{u.owner}.{u.method}"
        if q in fns:
            shown.setdefault(q, u.site)
    return shown


def test_use_index_matches_scanning_every_reference(tmp_path: Path) -> None:
    files: dict[str, str] = {"w/__init__.py": ""}
    for i in range(8):
        body = [f"from w import m{(i + 1) % 8}, m{(i + 3) % 8}", f"class C{i}:", "    def go(self) -> int:", "        return 1"]
        for j in range(4):
            body += [f"def f{i}_{j}() -> int:", f"    return m{(i + 1) % 8}.f{(i + 1) % 8}_{j}() + m{(i + 3) % 8}.C{(i + 3) % 8}().go()"]
        files[f"w/m{i}.py"] = "\n".join(body) + "\n"
    write_files(tmp_path, files)
    p = Project(tmp_path, Config())
    facts, _ = collect(p)
    assert facts.references and facts.method_uses
    uses = shallow._Uses(facts)
    mods = p.iter_modules()
    for subset in ({"w.m0"}, {"w.m1", "w.m2"}, {m.name for m in mods}):
        fns = shallow._working_functions(p, subset, mods)
        assert fns
        fast = uses.shown(fns, subset)
        assert fast == _slow_shown(facts, fns, subset)
        assert list(fast) == list(_slow_shown(facts, fns, subset))
        want = {r.module for r in facts.references if r.module not in subset and r.target.qualname in fast}
        want |= {u.module for u in facts.method_uses if u.module not in subset and f"{u.owner}.{u.method}" in fast}
        assert {m for q in fast for m in uses.callers[q] if m not in subset} == want


def test_analyze_leaves_the_collector_as_it_found_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_files(tmp_path, {"g/__init__.py": "", "g/a.py": "def f() -> int:\n    return 1\n"})
    for before in (True, False):
        (gc.enable if before else gc.disable)()
        try:
            seen: list[bool] = []
            real = lints._analyze

            def spy(root: Path, cfg: Config | None) -> lints.Analysis:
                seen.append(gc.isenabled())
                return real(root, cfg)

            monkeypatch.setattr(lints, "_analyze", spy)
            lints.analyze(tmp_path)
            assert seen == [False]  # off while analysing
            assert gc.isenabled() is before

            def boom(root: Path, cfg: Config | None) -> lints.Analysis:
                raise RuntimeError("boom")

            monkeypatch.setattr(lints, "_analyze", boom)
            with pytest.raises(RuntimeError):
                lints.analyze(tmp_path)
            assert gc.isenabled() is before
            monkeypatch.undo()
        finally:
            gc.enable()


def test_analysis_gives_the_syntax_trees_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A long-running process (the MCP server) must not keep every analysed project in memory."""
    write_files(tmp_path, {"r/__init__.py": "", "r/a.py": "class A:\n    def go(self) -> int:\n        return 1\n"})
    monkeypatch.setattr(lints, "RELEASE_AFTER_RUN", True)
    lints.analyze(tmp_path)
    assert own_nodes.cache_info().currsize == 0 and module_nodes.cache_info().currsize == 0
    assert own_scope.cache_info().currsize == 0 and module_scope_nodes.cache_info().currsize == 0
    monkeypatch.setattr(lints, "RELEASE_AFTER_RUN", False)  # a one-shot process keeps them for speed
    gc.enable()
    lints.analyze(tmp_path)
    assert own_nodes.cache_info().currsize > 0
    assert not gc.isenabled()  # nothing to give back: the process is about to exit
    gc.enable()
    clear_caches()


def test_cli_process_exits_with_its_status_and_all_its_output(tmp_path: Path) -> None:
    """`run()` leaves through os._exit after an analysis; the exit code and every byte must survive."""
    write_files(tmp_path, {
        "q/__init__.py": "",
        "q/a.py": "from q import b\n\ndef f() -> int:\n    return b.g()\n",
        "q/b.py": "def g() -> int:\n    from q import a\n    return a.f()\n",
    })
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parent.parent / "src"), "NO_COLOR": "1"}
    bad = subprocess.run([sys.executable, "-m", "narrowpy", str(tmp_path)], capture_output=True, text=True, env=env)
    assert bad.returncode == 1
    assert "error[module-cycle]" in bad.stdout
    assert bad.stdout.rstrip().splitlines()[-1].startswith("narrowpy: 1 finding")
    clean = subprocess.run([sys.executable, "-m", "narrowpy", "check", str(tmp_path), "--lint", "tangle"],
                           capture_output=True, text=True, env=env)
    assert clean.returncode == 0
    assert "0 findings" in clean.stdout
    usage = subprocess.run([sys.executable, "-m", "narrowpy", "check", str(tmp_path / "nope")],
                           capture_output=True, text=True, env=env)
    assert usage.returncode == 2 and "not a directory" in usage.stderr
