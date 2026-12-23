"""No name is set twice in one module or class: the second would silently replace the first."""

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src"
FILES = sorted(SRC.rglob("*.py"))
DEFINED = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def names(node) -> list[str]:
    if isinstance(node, DEFINED):
        marks = " ".join(ast.unparse(mark) for mark in node.decorator_list)
        again = any(word in marks for word in (".setter", ".getter", ".deleter", "overload"))
        return [] if again else [node.name]
    if isinstance(node, ast.Assign):
        return [target.id for target in node.targets if isinstance(target, ast.Name)]
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value:
        return [node.target.id]
    return []


def set_twice(source: str) -> list[str]:
    tree, found = ast.parse(source), []
    for body in [tree.body, *(n.body for n in ast.walk(tree) if isinstance(n, ast.ClassDef))]:
        seen: dict[str, int] = {}
        for node in body:
            for name in names(node):
                if name in seen:
                    found.append(f"{name} (lines {seen[name]} and {node.lineno})")
                seen[name] = node.lineno
    return found


def test_a_name_set_twice_is_found():
    assert set_twice("A = 1\ndef a(): pass\nA = 2\nclass B:\n    x = 1\n    def x(self): pass") == [
        "A (lines 1 and 3)", "x (lines 5 and 6)"]  # fmt: skip


@pytest.mark.parametrize("package", ["abdoh", "abdoh_core", "codoh"])
def test_each_name_is_set_once(package):
    twice = {
        str(path.relative_to(SRC)): found
        for path in FILES
        if path.relative_to(SRC).parts[0] == package
        and (found := set_twice(path.read_text(encoding="utf-8")))
    }
    assert not twice
