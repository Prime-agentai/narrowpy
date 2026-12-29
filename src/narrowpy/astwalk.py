"""Tree walking that visits nodes in the same order as :mod:`ast`, minus its per-node generator cost.

``ast.walk`` and ``ast.iter_child_nodes`` build a generator and a tuple per node. narrowpy visits
every node of a project a few times, and on a 600 000-line monorepo that was most of the run time.
The order is the same as the standard library's (fields in declaration order, breadth-first for
``walk``), so findings do not move.
"""

from __future__ import annotations

import ast
from collections.abc import Iterator

_AST = ast.AST


def children(node: ast.AST) -> list[ast.AST]:
    """The direct child nodes of ``node``, in the order ``ast.iter_child_nodes`` yields them."""
    out: list[ast.AST] = []
    for name in node._fields:
        value = getattr(node, name, None)
        if value.__class__ is list:
            for item in value:
                if isinstance(item, _AST):
                    out.append(item)
        elif isinstance(value, _AST):
            out.append(value)
    return out


def walk(root: ast.AST) -> Iterator[ast.AST]:
    """Every node under ``root`` including ``root``, breadth first like ``ast.walk``."""
    seen: list[ast.AST] = [root]
    i = 0
    while i < len(seen):
        seen.extend(children(seen[i]))
        i += 1
    return iter(seen)
