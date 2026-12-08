"""Resolving an install order for packages, with cycle and missing-package detection."""

from __future__ import annotations


class CycleError(Exception):
    """Raised when dependencies form a loop. `cycle` starts and ends with the same name."""

    def __init__(self, cycle: list[str]) -> None:
        super().__init__(" -> ".join(cycle))
        self.cycle = cycle


class MissingPackageError(Exception):
    """Raised when a package depends on one that was never declared."""

    def __init__(self, name: str, required_by: str) -> None:
        super().__init__(f"{name} (required by {required_by}) is not declared")
        self.name = name
        self.required_by = required_by


def normalize(name: str) -> str:
    """Canonical package name: stripped, lower-cased, "_" and "." replaced by "-".

    Raises ValueError for a name that is empty after stripping.
    """
    cleaned = name.strip().lower().replace("_", "-").replace(".", "-")
    if not cleaned:
        raise ValueError("package name must not be empty")
    return cleaned


class DependencyGraph:
    """Packages and the packages each one depends on directly."""

    def __init__(self) -> None:
        self._deps: dict[str, set[str]] = {}

    def add(self, name: str, deps: list[str] | None = None) -> None:
        """Declare `name` with its direct dependencies (names are normalized).

        Declaring the same package again adds the new dependencies to the old
        ones. Raises ValueError when a package lists itself.
        """
        key = normalize(name)
        wanted = {normalize(dep) for dep in deps or []}
        if key in wanted:
            raise ValueError(f"{key} cannot depend on itself")
        self._deps.setdefault(key, set()).update(wanted)

    def packages(self) -> list[str]:
        """Return all declared package names, sorted."""
        return sorted(self._deps)

    def find_cycle(self) -> list[str] | None:
        """Return one dependency cycle such as ["a", "b", "a"], or None if there is none.

        Packages and dependencies are explored in sorted order, so the result
        is deterministic. Undeclared dependencies are ignored here.
        """
        state: dict[str, int] = {}
        stack: list[str] = []

        def visit(node: str) -> list[str] | None:
            state[node] = 1
            stack.append(node)
            for dep in sorted(self._deps.get(node, ())):
                if state.get(dep) == 1:
                    return stack[stack.index(dep):] + [dep]
                if dep not in state:
                    found = visit(dep)
                    if found:
                        return found
            stack.pop()
            state[node] = 2
            return None

        for name in sorted(self._deps):
            if name not in state:
                found = visit(name)
                if found:
                    return found
        return None

    def install_order(self, targets: list[str] | None = None) -> list[str]:
        """Return the packages to install, each after all of its dependencies.

        With `targets`, only those packages and everything they need are
        listed; otherwise every declared package. Roots and dependencies are
        visited in sorted order, so the output is deterministic. Raises
        CycleError on a loop and MissingPackageError for an undeclared
        dependency or target (required_by is "<target>" for a target).
        """
        roots = sorted({normalize(t) for t in targets}) if targets is not None else self.packages()
        order: list[str] = []
        done: set[str] = set()
        path: list[str] = []

        def visit(node: str, parent: str) -> None:
            if node in done:
                return
            if node in path:
                raise CycleError(path[path.index(node):] + [node])
            if node not in self._deps:
                raise MissingPackageError(node, parent)
            path.append(node)
            for dep in sorted(self._deps[node]):
                visit(dep, node)
            path.pop()
            done.add(node)
            order.append(node)

        for root in roots:
            visit(root, "<target>")
        return order

    def dependents_of(self, name: str) -> list[str]:
        """Return the packages that depend directly on `name`, sorted."""
        key = normalize(name)
        return sorted(pkg for pkg, deps in self._deps.items() if key in deps)

    def depth(self, name: str) -> int:
        """Length of the longest dependency chain below `name` (0 for no dependencies).

        Raises MissingPackageError for undeclared packages and CycleError on loops.
        """
        key = normalize(name)
        memo: dict[str, int] = {}
        for node in self.install_order([key]):
            below = [memo[dep] + 1 for dep in self._deps[node]]
            memo[node] = max(below, default=0)
        return memo[key]

    def removable(self, name: str, installed: list[str]) -> bool:
        """Return True when no other package in `installed` depends on `name` directly."""
        key = normalize(name)
        current = {normalize(item) for item in installed}
        return not any(key in self._deps.get(pkg, ()) for pkg in current if pkg != key)


def parse_manifest(text: str) -> DependencyGraph:
    """Build a graph from lines like "web: http, json" ("name:" alone means no deps).

    Blank lines and lines starting with "#" are skipped; empty entries in the
    dependency list are ignored. Raises ValueError (with the 1-based line
    number) for a line without a colon.
    """
    graph = DependencyGraph()
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        name, colon, rest = line.partition(":")
        if not colon:
            raise ValueError(f"line {number}: missing ':'")
        graph.add(name, [part for part in rest.split(",") if part.strip()])
    return graph
