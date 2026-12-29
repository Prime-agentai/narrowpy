# narrowpy on real projects

Run on 2026-11-25 against shallow clones, with default settings (tests, docs and examples are
treated as outsiders and skipped). Timings are wall-clock on a 6-CPU Linux box, Python 3.12.

| Project | Commit | Modules | Findings | module-cycle | tangle | field-leak | shallow-module | Time |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| [aider](https://github.com/Aider-AI/aider) | 5dc9490 | 96 | 9 | 2 | 0 | 6 | 1 | 1.6 s |
| [httpx](https://github.com/encode/httpx) | 7cff5f7 | 23 | 9 | 1 | 0 | 8 | 0 | 0.5 s |
| [rich](https://github.com/Textualize/rich) | 3a109cc | 105 | 14 | 2 | 2 | 7 | 3 | 1.9 s |
| [browser-use](https://github.com/browser-use/browser-use) | 94784c1 | 49 | 21 | 3 | 0 | 16 | 2 | 1.4 s |

These are well-run projects. The point is not that they are sloppy. It is that every mature
codebase has *some* findings, which is why the gate is a ratchet (`narrowpy baseline`) and not a
wall.

## Hidden cycles are the common case

Every cycle note says whether the circle exists when Python imports the modules, or only through
imports moved into functions or under `TYPE_CHECKING`:

- **browser-use**: 16 modules in `browser_use` form one circle. **97 of its 142 imports are hidden**,
  and at import time there is no circle at all. Hidden imports are the only thing holding it
  together, so the cycle is invisible to Python and fully visible to anyone reading the code.
- **aider**: `aider.coders` ↔ `aider.commands`, with 3 of 4 imports function-local. Same pattern.
- **httpx**: 11 private modules in one circle, closed only by 7 TYPE_CHECKING or function-local imports.
- **rich**: `rich.cells` ↔ `rich._unicode_data` is a real import-time cycle. The large 44-module
  circle is closed only by hidden imports.

## Field leaks, checked by hand

12 field-leak findings were checked against the source, across all four projects. All 12 match
the rule as defined. Examples:

- aider `main.py:524`: `litellm._lazy_module.client_session = httpx.Client(verify=False)` writes
  through another class's private field.
- aider `coders/context_coder.py:17`: `self.repo_map.refresh = "always"`; three of `RepoMap`'s
  settings are rewritten from outside.
- browser-use `agent/service.py:464-473`: `Agent` reads and writes `Browser._user` to track
  ownership. That is two classes sharing one private field.
- httpx `_client.py:953`: `Client` assigns `response.history` and `response.next_request` on
  `Response` objects it did not build.
- rich `live.py:221`: `Live` reads `Console._live_stack`; `text.py:1125` reads `Lines._lines`.

Calibration from this pass is now built into the rules:

- Reading an attribute *of* a field (`request.url.host`) is a read, not a leak. This removed an
  httpx finding that counted 28 such places on `Request.url`.
- Calling a method on a field that holds a plain value (`request.method.encode()`, where
  `self.method = method.upper()` and `method: str`), or an immutable project object (a frozen
  dataclass, a NamedTuple, or a class that only sets fields while being built), is a read.
- `if __name__ == "__main__":` blocks are script code. rich's demo blocks had been pulling
  `rich.__main__` into the cycle.

## Namespace sub-packages (found 2026-11-27 on Flask)

Run on `pallets/flask` at the shallow clone of 2026-11-27 (`git clone --depth 1`, numbers from this
tool, before and after the fix in 0.1.1). `src/flask/sansio/` has no `__init__.py`, so it is a
namespace package under the regular package `flask`. 0.1.0 named a file by climbing only through
directories that have an `__init__.py`, so `flask/sansio/app.py` was the top-level module `app`:

| | 0.1.0 | 0.1.1 |
|---|---|---|
| module names | `app`, `blueprints` (wrong) | `flask.sansio.app`, `flask.sansio.blueprints` |
| findings | 8 | 9 |
| `flask` import cycle | 12 modules, and a bogus second cycle `app` / `blueprints` "in the top level" | 15 modules (`config`, `logging`, `sansio` now resolve into it), and a real `flask.sansio` cycle |
| `tangle` | 16 things across 5 modules | 27 things across 13 modules |

The other three repos run the same day (starlette, langgraph, openai-agents-python) gave identical
finding counts before and after, so the change moves nothing where every directory is a package.
Test: `tests/test_edges.py::test_namespace_subpackage_gets_its_full_name`.

## Speed on large projects (0.1.3 vs 0.1.4)

One run each on the same 6-CPU Linux box, Python 3.12, default settings, shallow clones of
2026-12-29; "analysis" is the `[N s]` figure narrowpy prints. Findings were identical before and after
on all seven (compared line for line, timing line excluded). Timings on a shared machine move by
several percent between runs; the ratios are what to read.

| Project | Commit | Lines | Modules | 0.1.3 | 0.1.4 |
|---|---|---:|---:|---:|---:|
| [pydantic-ai](https://github.com/pydantic/pydantic-ai) | 48002ca | 637,514 | 1,544 | 122.8 s | 31.6 s |
| [sqlalchemy](https://github.com/sqlalchemy/sqlalchemy) | 1e3fd2f | 269,806 | 260 | 19.8 s | 9.7 s |
| [mypy](https://github.com/python/mypy) | 557171c | 170,553 | 340 | 23.6 s | 11.8 s |
| [django](https://github.com/django/django) | eff6995 | 163,554 | 915 | 23.2 s | 12.4 s |
| [fastmcp](https://github.com/PrefectHQ/fastmcp) | 47cbc65 | 153,385 | 344 | 10.4 s | 6.9 s |
| [black](https://github.com/psf/black) | f958484 | 107,109 | 57 | 4.6 s | 3.5 s |
| [fastapi](https://github.com/fastapi/fastapi) | 3c09ba2 | 36,919 | 558 | 2.5 s | 2.0 s |

(Lines: non-test `.py` files under the project, `wc -l`.) Whole-process wall time on pydantic-ai,
including start-up, output and exit: 140.7 s on 0.1.3, 36.0 s on 0.1.4. Peak memory there is about
0.95 GB. The cost that grew faster than the code was `shallow-module`; the rest scales roughly with
size (0.1.4 is still about 3-8 s per 100,000 lines).

## What it does not see

The typer is deliberately conservative. A receiver gets a type only from annotations, constructor
calls, annotated returns, iteration over annotated containers and `with ... as`. There is no
`isinstance` narrowing, and no inference across untyped calls. Unannotated code produces fewer
findings, not wrong ones, with one exception: a private field (`_name`) whose name belongs to
exactly one project class is matched by name, and the note says so.
