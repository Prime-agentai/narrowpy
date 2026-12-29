"""Run the lints over a project."""

from __future__ import annotations

import gc
import time
from dataclasses import dataclass, field
from pathlib import Path

from ..discover import Config
from ..facts import collect
from ..findings import Finding
from ..project import Project
from ..types import clear_caches
from . import cycles, leaks, shallow, tangles


@dataclass
class Analysis:
    root: Path
    findings: list[Finding]
    modules: int
    classes: int
    functions: int
    seconds: float
    parse_errors: list[str] = field(default_factory=list)


# A long-running process (the MCP server) must give each project's syntax trees back when an analysis
# ends, and turn the collector back on, or every call adds the whole project to its memory. A process
# that analyses and exits sets this to False: it keeps the trees and leaves the collector off, because
# freeing millions of objects one by one just before exit took 12 s on a 640 000-line repo, and the
# Stop hook's second analysis (the base tree) only re-scanned the first one's heap.
RELEASE_AFTER_RUN = True
ANALYSES_RUN = 0


def analyze(root: Path, cfg: Config | None = None) -> Analysis:
    # Analysis builds a few million small objects and frees almost none of them until it ends, so
    # the cyclic collector only re-scans a growing heap: switching it off took a quarter off
    # the run time on a 270 000-line project. It is restored (and left to run) when this returns.
    global ANALYSES_RUN
    ANALYSES_RUN += 1
    was_enabled = gc.isenabled()
    gc.disable()
    try:
        return _analyze(root, cfg)
    finally:
        if RELEASE_AFTER_RUN:
            clear_caches()
        if was_enabled and RELEASE_AFTER_RUN:
            gc.enable()


def _analyze(root: Path, cfg: Config | None) -> Analysis:
    t0 = time.perf_counter()
    cfg = cfg or Config.load(root)
    p = Project(root, cfg)
    facts, typer = collect(p)
    out: list[Finding] = []
    if "module-cycle" in cfg.lints:
        out += cycles.check(p)
    if "tangle" in cfg.lints:
        out += tangles.check(p, facts, cfg.max_interface)
    if "field-leak" in cfg.lints:
        out += leaks.check(p, facts, typer)
    if "shallow-module" in cfg.lints:
        out += shallow.check(p, facts, cfg.max_interface)
    order = {name: i for i, name in enumerate(("module-cycle", "tangle", "field-leak", "shallow-module"))}
    out.sort(key=lambda f: (order[f.lint], f.site.file if f.site else "", f.site.line if f.site else 0, f.key))
    modules, classes, functions = p.stats()
    return Analysis(
        root=p.root,
        findings=out,
        modules=modules,
        classes=classes,
        functions=functions,
        seconds=time.perf_counter() - t0,
        parse_errors=p.parse_errors,
    )
