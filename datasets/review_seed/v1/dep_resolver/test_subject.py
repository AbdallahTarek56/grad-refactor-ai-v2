import pytest

from subject import CycleError, DependencyGraph, MissingPackageError, normalize, parse_manifest

MANIFEST = """
# app stack
web: http, json, log
http: socket, log
json:
socket:
log:
"""


def test_normalize():
    assert normalize("  My_Package.Name ") == "my-package-name"
    with pytest.raises(ValueError):
        normalize("   ")


def test_add_merges_and_normalizes():
    graph = DependencyGraph()
    graph.add("App", ["Lib_A"])
    graph.add("app", ["lib.b"])
    graph.add("lib-a")
    graph.add("lib-b")
    assert graph.install_order(["app"]) == ["lib-a", "lib-b", "app"]


def test_add_self_dependency():
    with pytest.raises(ValueError):
        DependencyGraph().add("a", ["A"])


def test_packages_sorted():
    assert parse_manifest(MANIFEST).packages() == ["http", "json", "log", "socket", "web"]


def test_install_order_full():
    assert parse_manifest(MANIFEST).install_order() == ["log", "socket", "http", "json", "web"]


def test_install_order_targets_only_needed():
    graph = parse_manifest(MANIFEST)
    assert graph.install_order(["HTTP"]) == ["log", "socket", "http"]
    assert graph.install_order([]) == []


def test_install_order_each_package_once():
    graph = parse_manifest("a: b, c\nb: d\nc: d\nd:")
    assert graph.install_order(["a"]) == ["d", "b", "c", "a"]


def test_install_order_missing_dependency():
    graph = parse_manifest("a: b\n")
    with pytest.raises(MissingPackageError) as info:
        graph.install_order()
    assert info.value.name == "b"
    assert info.value.required_by == "a"


def test_install_order_missing_target():
    with pytest.raises(MissingPackageError) as info:
        parse_manifest("a:").install_order(["zzz"])
    assert info.value.required_by == "<target>"


def test_install_order_cycle():
    graph = parse_manifest("a: b\nb: c\nc: a\nd:")
    with pytest.raises(CycleError) as info:
        graph.install_order()
    assert info.value.cycle == ["a", "b", "c", "a"]


def test_find_cycle():
    assert parse_manifest("x: y\ny: z\nz: y").find_cycle() == ["y", "z", "y"]
    assert parse_manifest(MANIFEST).find_cycle() is None
    assert DependencyGraph().find_cycle() is None


def test_find_cycle_ignores_missing():
    assert parse_manifest("a: ghost").find_cycle() is None


def test_diamond_is_not_a_cycle():
    graph = parse_manifest("a: b, c\nb: d\nc: d\nd:")
    assert graph.find_cycle() is None


def test_dependents_of():
    graph = parse_manifest(MANIFEST)
    assert graph.dependents_of("log") == ["http", "web"]
    assert graph.dependents_of("web") == []


def test_depth():
    graph = parse_manifest(MANIFEST)
    assert graph.depth("web") == 2
    assert graph.depth("http") == 1
    assert graph.depth("log") == 0
    with pytest.raises(MissingPackageError):
        graph.depth("nope")


def test_removable():
    graph = parse_manifest(MANIFEST)
    assert graph.removable("log", ["web", "http", "log"]) is False
    assert graph.removable("log", ["json", "log"]) is True
    assert graph.removable("web", ["web", "http"]) is True


def test_parse_manifest_errors():
    with pytest.raises(ValueError, match="line 2"):
        parse_manifest("a:\nb c")


def test_parse_manifest_skips_empty_entries():
    graph = parse_manifest("a: b, ,c,\nb:\nc:")
    assert graph.install_order(["a"]) == ["b", "c", "a"]


def test_graphs_independent():
    first = DependencyGraph()
    first.add("a")
    assert DependencyGraph().packages() == []
