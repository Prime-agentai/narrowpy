# Changelog

## 0.1.4 (2026-12-29)

Large projects analyse 1.3 to 4 times faster, and `narrowpy mcp` no longer grows with every call.
Findings are byte-for-byte the same on every project below (checked against 0.1.3 output).

- Fixed (speed): `shallow-module` rescanned every reference once per module and once per package, so the
  cost grew with modules x references. It now indexes uses once. On pydantic-ai (1,544 modules) that
  lint went from 38 s to 1.6 s.
- Fixed (speed): the cyclic garbage collector is off while a project is analysed (analysis allocates
  millions of objects and frees almost none until it ends; the collector only re-scanned them), the
  syntax tree is walked with a cheaper iterator in the same order as `ast`, and each scope's parent map
  comes from the walk that already happens instead of a second one.
- Fixed (speed): a one-shot `narrowpy` run no longer spends its last seconds freeing the heap object by
  object (12 s on pydantic-ai); it flushes its output and exits. `narrowpy mcp` exits normally.
- Fixed (memory): the per-tree caches were never released, so a long-running process (the MCP server)
  kept every analysed project in memory: +140 MB per call on a 107,000-line project, measured. They are
  released when each analysis ends; memory now levels off.
- The Stop hook on pydantic-ai (two analyses: the session's base tree and the working tree; hook timeout
  120 s): 132 s and 265 s in two runs on 0.1.3, 36 to 45 s on 0.1.4 (three runs; this box is shared, so
  single timings swing by 2x). The hook also keeps the collector off between its two analyses.
- Changed: the console script is `narrowpy.cli:run` (was `main`); `python -m narrowpy` and the
  `narrowpy` command behave as before. `main(argv)` still returns the exit code for callers and tests.
- Tests 116 -> 122: `tests/test_speed_paths.py` checks the walkers against `ast` on stdlib sources, the
  use index against the scan it replaced, the garbage collector's state afterwards, that the caches are
  released, and that the process keeps its exit code and all its output.

## 0.1.3 (2026-12-18)

`--base REV` says why a revision cannot be used, instead of echoing a git command.

- Fixed: `check --base origin/main` in a default CI checkout (shallow, one commit deep) failed with
  `git rev-parse --verify --quiet origin/main^{commit}: failed`. It now says the revision is not in
  this shallow clone and how to fetch it (`fetch-depth: 0` on actions/checkout, or
  `git fetch --unshallow`). A repository with no commits, a directory outside any git repository and
  a plain unknown revision each get their own one-line message (exit 2, as before).
- Fixed: the README's CI snippet had no checkout step, so copying it into a workflow reproduced the
  error above; it now checks out with `fetch-depth: 0`.

## 0.1.2 (2026-12-08)

Bad arguments and odd files now stop with one line and exit 2, never a traceback or a silent fallback.

- Fixed: `--max-interface 0` quietly meant the default and `--max-interface -3` was accepted
  (it made the check report more); both are now refused with "must be 1 or more".
- Fixed: `check --baseline typo.json` ignored a baseline file that does not exist and printed every
  finding as if no ratchet was set; it now says "baseline file not found" and exits 2. A baseline that
  is a directory or not UTF-8 gets the same treatment instead of a traceback. The default
  `.narrowpy-baseline.json` may still be absent.
- Fixed: `baseline -o <unwritable path>` ended in a traceback, and `baseline <missing dir>` analysed
  nothing and wrote a file there; both exit 2 with a message.
- Fixed: `hook install <path that does not exist>` created `<path>/.claude/` for a typo; it now
  refuses a path that is not a directory. Settings of an unexpected shape (a JSON list or string, `hooks`
  or an event that is not the expected type) used to be silently replaced or crashed; they are left
  untouched and reported. Settings that are not UTF-8 or cannot be written are reported, not crashes.
- Tests 92 -> 111 (`tests/test_arguments.py`; 16 of the 19 fail on 0.1.1).

## 0.1.1 (2026-11-27)

- Fixed: a directory without `__init__.py` inside a regular package (a PEP 420 namespace
  sub-package) was ignored when naming modules, so `flask/sansio/app.py` was the top-level module
  `app`. Imports into it did not resolve, cycles through it were missed or misnamed, and two files
  with the same name in different such directories were dropped. Modules are now named from the
  highest ancestor that has an `__init__.py`. On Flask this grew the `flask` cycle from 12 to 15
  modules and removed a bogus top-level one (docs/real-world.md).
- Fixed: a mistake in `[tool.narrowpy]` could quietly turn the gate off. A misspelled lint name
  (`lints = ["modul-cycle"]`) ran no checks and exited 0; a malformed `pyproject.toml` dropped every
  setting without a word. Config problems (unknown keys, wrong types, unknown lint names, bad TOML)
  are now printed (`check`, the Stop hook, the MCP tool) and the defaults stay on for whatever could
  not be read, so a mistake makes narrowpy check more, never less.
- Removed 19 compiled `.pyc` files that had been committed by mistake (`.gitignore` already excluded them).
- Tests for config parsing, source discovery and every output format, and 30 for receiver typing and
  module naming edge cases (31 -> 92 tests).

## 0.1.0 (2026-11-25)

First release.

- Four lints: `module-cycle` (sibling-level; function-local and TYPE_CHECKING imports count and are
  called out as hidden; each cycle says whether it exists at import time), `field-leak`, `tangle`
  and `shallow-module`.
- An annotation-driven receiver typer: stdlib only, conservative, no execution.
- Ratchet: `narrowpy baseline`, `check --base REV` (via `git archive`, cached per commit).
- Claude Code: SessionStart + Stop hooks, tamper check on the baseline and `[tool.narrowpy]`, block
  once and then notify.
- Output as text, json, sarif and GitHub annotations. MCP server (`narrowpy mcp`).
- Measured on aider, httpx, rich and browser-use (docs/real-world.md), plus a live Claude Code run
  (docs/live-claude-code.md).
