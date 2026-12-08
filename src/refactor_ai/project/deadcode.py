"""Definitions that nothing in the project uses: a vulture-style check over all its names.

Every module (tests included), and the text of the configuration files, contributes the
names it uses: names read, attributes read, names imported, and identifiers inside string
constants (other than docstrings), which covers `__all__`, `getattr(obj, "name")` and entry
points such as `pkg.cli:_main`. A definition is reported when no use of its name appears
anywhere outside its own body.

Only private names (one leading underscore) are candidates: functions, classes, methods and
attributes set on `self`. A public name may be called from outside the project (a user of
the library, a plugin, a test that is not shipped), so the project's own code is no proof
that it is dead. Dunder and `_sunder_` names, decorated definitions (registered by a
framework) and names that a dynamic `getattr(obj, "prefix_" + kind)` may build are never
reported, nor are the methods and attributes of a class that inherits from a class outside
the project: they may be hooks the base class calls (`argparse.HelpFormatter._split_lines`).
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# Decorators that do not register the function anywhere; a definition with any other
# decorator may be called by a framework, so it is never reported.
_PLAIN_DECORATORS = frozenset(
    {
        "staticmethod",
        "classmethod",
        "property",
        "cached_property",
        "functools.cached_property",
        "cache",
        "functools.cache",
        "lru_cache",
        "functools.lru_cache",
        "wraps",
    }
)
# Bases that call no private hooks of their subclasses.
_PLAIN_BASES = frozenset(
    {"object", "ABC", "Generic", "Protocol", "Exception", "BaseException", "NamedTuple"}
)
# Code that reads attributes without naming them.
_INTROSPECTION = ("__dict__", "vars", "asdict", "astuple", "__getstate__", "copyreg")


@dataclass(frozen=True)
class Unused:
    kind: str  # function, method, class or attribute
    name: str
    qualname: str
    file: str
    line_start: int
    line_end: int


def _private(name: str) -> bool:
    """One or two leading underscores, but not a dunder (`__init__`) or a sunder name
    (`_missing_`, the hooks of enum and similar classes)."""
    return name.startswith("_") and not name.endswith("_")


def _docstrings(tree: ast.AST) -> set[int]:
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                found.add(id(body[0].value))
    return found


def _decorator_name(node: ast.expr) -> str:
    target = node.func if isinstance(node, ast.Call) else node
    return ast.unparse(target)


def _plain(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> bool:
    return all(_decorator_name(d) in _PLAIN_DECORATORS for d in node.decorator_list)


@dataclass
class _Uses:
    """Where each name is used: (file, line) of every use."""

    places: dict[str, list[tuple[str, int]]]
    prefixes: set[str]  # constant starts of attribute names built at run time

    def used_outside(self, name: str, file: str, start: int, end: int) -> bool:
        if any(name.startswith(prefix) for prefix in self.prefixes):
            return True
        places = self.places.get(name, ())
        return any(not (f == file and start <= line <= end) for f, line in places)


def _dynamic_prefix(node: ast.expr) -> str | None:
    """The constant start of a name built at run time: "_on_" in f"_on_{kind}" or "_on_" + k."""
    if isinstance(node, ast.JoinedStr) and node.values:
        first = node.values[0]
        if isinstance(first, ast.Constant) and isinstance(first.value, str):
            return first.value
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = node.left
        if isinstance(left, ast.Constant) and isinstance(left.value, str):
            return left.value
    return None


def collect_uses(trees: Mapping[str, ast.AST], texts: Iterable[str] = ()) -> _Uses:
    """Every use of a name in the project's modules and configuration texts."""
    places: dict[str, list[tuple[str, int]]] = {}
    prefixes: set[str] = set()

    def use(name: str, file: str, line: int) -> None:
        places.setdefault(name, []).append((file, line))

    for file, tree in trees.items():
        docstrings = _docstrings(tree)
        for node in ast.walk(tree):
            line = getattr(node, "lineno", 0)
            if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Store):
                use(node.id, file, line)
            elif isinstance(node, ast.Attribute) and not isinstance(node.ctx, ast.Store):
                use(node.attr, file, line)
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                for alias in node.names:
                    use(alias.name.rsplit(".", 1)[-1], file, line)
            elif (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in docstrings
            ):
                for word in _IDENTIFIER.findall(node.value):
                    use(word, file, line)
            elif isinstance(node, ast.Call) and _dotted_name(node.func) in (
                "getattr",
                "hasattr",
                "setattr",
            ):
                if len(node.args) > 1:
                    prefix = _dynamic_prefix(node.args[1])
                    if prefix:
                        prefixes.add(prefix)
    for text in texts:
        for word in _IDENTIFIER.findall(text):
            use(word, "", 0)
    return _Uses(places, prefixes)


def _dotted_name(node: ast.expr) -> str:
    return node.id if isinstance(node, ast.Name) else ""


def _introspects(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in _INTROSPECTION:
            return True
        if isinstance(node, ast.Attribute) and node.attr in _INTROSPECTION:
            return True
    return False


def _base_name(node: ast.expr) -> str:
    """`Base`, `module.Base` and `Generic[T]` -> the class name (`Base`, `Generic`)."""
    if isinstance(node, ast.Subscript):
        node = node.value
    return ast.unparse(node).rsplit(".", 1)[-1]


def outside_bases(trees: Iterable[ast.Module]) -> set[str]:
    """Names of the project's classes that inherit, directly or not, from a class the
    project does not define (other than the plain bases such as `object` or `ABC`)."""
    bases: dict[str, set[str]] = {}
    for tree in trees:
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                bases.setdefault(node.name, set()).update(_base_name(b) for b in node.bases)
    outside: set[str] = set()
    changed = True
    while changed:
        changed = False
        for name, parents in bases.items():
            if name in outside:
                continue
            # A base named like the class itself is another module's class of that name.
            if any(
                (parent not in bases and parent not in _PLAIN_BASES)
                or parent in outside
                or parent == name
                for parent in parents
            ):
                outside.add(name)
                changed = True
    return outside


def _definitions(file: str, tree: ast.Module, outside: set[str]) -> list[Unused]:
    """The private functions, classes, methods and `self` attributes a module defines;
    members of the classes in `outside` are left out."""
    found: list[Unused] = []

    def end(node: ast.AST) -> int:
        return getattr(node, "end_lineno", None) or node.lineno

    def start(node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef) -> int:
        return min([node.lineno, *(d.lineno for d in node.decorator_list)])

    def visit_class(cls: ast.ClassDef, prefix: str) -> None:
        qualname = f"{prefix}{cls.name}"
        for item in cls.body:
            if isinstance(item, ast.ClassDef):
                visit_class(item, f"{qualname}.")
        if cls.name in outside:
            return
        for item in cls.body:
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if _private(item.name) and _plain(item):
                    found.append(
                        Unused(
                            "method",
                            item.name,
                            f"{qualname}.{item.name}",
                            file,
                            start(item),
                            end(item),
                        )
                    )
        seen: set[str] = set()
        for node in ast.walk(cls):
            if (
                isinstance(node, ast.Attribute)
                and isinstance(node.ctx, ast.Store)
                and isinstance(node.value, ast.Name)
                and node.value.id == "self"
                and _private(node.attr)
                and node.attr not in seen
            ):
                seen.add(node.attr)
                found.append(
                    Unused(
                        "attribute",
                        node.attr,
                        f"{qualname}.{node.attr}",
                        file,
                        node.lineno,
                        end(node),
                    )
                )

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if _private(node.name) and _plain(node):
                found.append(Unused("function", node.name, node.name, file, start(node), end(node)))
        elif isinstance(node, ast.ClassDef):
            if _private(node.name) and _plain(node):
                found.append(Unused("class", node.name, node.name, file, start(node), end(node)))
            visit_class(node, "")
    return found


def find_unused(
    trees: Mapping[str, ast.Module], skip: Iterable[str] = (), texts: Iterable[str] = ()
) -> list[Unused]:
    """Private definitions in the modules of `trees` (except the files in `skip`, such as
    tests) that nothing in `trees` or in `texts` uses."""
    uses = collect_uses(trees, texts)
    outside = outside_bases(trees.values())
    skipped = set(skip)
    unused = []
    for file, tree in sorted(trees.items()):
        if file in skipped:
            continue
        introspects = _introspects(tree)
        for definition in _definitions(file, tree, outside):
            if definition.kind == "attribute" and introspects:
                continue
            body = (definition.line_start, definition.line_end)
            if definition.kind == "attribute":
                body = (0, -1)  # a store is never a use; every read counts
            if not uses.used_outside(definition.name, file, *body):
                unused.append(definition)
    return unused
