"""The ``${{ ... }}`` expression language used by workflows (v1alpha1).

Deliberately small and side-effect free, close to GitHub Actions expressions,
so it can be translated to every target or evaluated by the reference runtime:

* literals: ``null``, ``true``, ``false``, numbers, ``'single'`` or ``"double"`` quoted strings
* paths: ``workflow.input.topic``, ``steps.approve-papers.output``, ``state.papers[0]``
  (path segments may contain hyphens, so there is no subtraction)
* operators: ``!``, ``&&``, ``||``, ``==``, ``!=``, ``<``, ``<=``, ``>``, ``>=`` and parentheses
* functions: ``length``, ``contains``, ``startsWith``, ``endsWith``, ``join``, ``coalesce``,
  ``toJSON``, ``fromJSON``

Roots: ``workflow`` (``workflow.input``), ``steps`` (``steps.<id>.output``,
``steps.<id>.status``), ``state`` and ``loop`` (``loop.iteration``).

Truthiness follows GitHub Actions: ``null``, ``false``, ``0`` and ``""`` are
false; everything else, including empty lists and objects, is true. ``&&`` and
``||`` return one of their operands. A missing path evaluates to ``null``.

A string that is exactly one ``${{ }}`` keeps the value's type. A string with
text around one or more expressions is interpolated to a string.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Callable, Iterator, Union

ROOTS = ("workflow", "steps", "state", "loop")

_EXPR_RE = re.compile(r"\$\{\{(.*?)\}\}", re.DOTALL)
_WHOLE_RE = re.compile(r"^\s*\$\{\{(.*)\}\}\s*$", re.DOTALL)


class ExpressionError(ValueError):
    pass


# ---------------------------------------------------------------- AST

@dataclass(frozen=True)
class Literal:
    value: Any


@dataclass(frozen=True)
class Path:
    root: str
    segments: tuple[Union[str, int], ...]

    def dotted(self) -> str:
        out = self.root
        for s in self.segments:
            out += f"[{s}]" if isinstance(s, int) else f".{s}"
        return out


@dataclass(frozen=True)
class Not:
    operand: "Node"


@dataclass(frozen=True)
class BinOp:
    op: str
    left: "Node"
    right: "Node"


@dataclass(frozen=True)
class Call:
    name: str
    args: tuple["Node", ...]


Node = Union[Literal, Path, Not, BinOp, Call]


# ---------------------------------------------------------------- tokenizer

_TOKEN_RE = re.compile(
    r"""
    (?P<ws>\s+)
  | (?P<number>-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)
  | (?P<string>'(?:[^'\\]|\\.|'')*'|"(?:[^"\\]|\\.)*")
  | (?P<op>==|!=|<=|>=|&&|\|\||[<>!().,\[\]])
  | (?P<ident>[A-Za-z_][A-Za-z0-9_-]*)
    """,
    re.VERBOSE,
)


@dataclass(frozen=True)
class _Tok:
    kind: str
    text: str
    pos: int


def _tokenize(src: str) -> list[_Tok]:
    pos, out = 0, []
    while pos < len(src):
        m = _TOKEN_RE.match(src, pos)
        if not m:
            raise ExpressionError(f"unexpected character {src[pos]!r} at {pos}")
        kind = m.lastgroup or ""
        if kind != "ws":
            out.append(_Tok(kind, m.group(), pos))
        pos = m.end()
    out.append(_Tok("eof", "", pos))
    return out


def _unquote(s: str) -> str:
    if s[0] == "'":
        body = s[1:-1].replace("''", "'")
        return re.sub(r"\\(.)", r"\1", body)
    return json.loads(s)


FUNCTIONS: dict[str, tuple[int, int | None]] = {
    # name: (min args, max args or None)
    "length": (1, 1),
    "contains": (2, 2),
    "startsWith": (2, 2),
    "endsWith": (2, 2),
    "join": (1, 2),
    "coalesce": (1, None),
    "toJSON": (1, 1),
    "fromJSON": (1, 1),
}


class _Parser:
    def __init__(self, src: str):
        self.toks = _tokenize(src)
        self.i = 0

    def peek(self) -> _Tok:
        return self.toks[self.i]

    def next(self) -> _Tok:
        t = self.toks[self.i]
        self.i += 1
        return t

    def expect(self, text: str) -> None:
        t = self.next()
        if t.text != text:
            raise ExpressionError(f"expected {text!r} at {t.pos}, got {t.text or 'end of expression'!r}")

    def parse(self) -> Node:
        if self.peek().kind == "eof":
            raise ExpressionError("empty expression")
        node = self.or_()
        if self.peek().kind != "eof":
            t = self.peek()
            raise ExpressionError(f"unexpected {t.text!r} at {t.pos}")
        return node

    def or_(self) -> Node:
        node = self.and_()
        while self.peek().text == "||":
            self.next()
            node = BinOp("||", node, self.and_())
        return node

    def and_(self) -> Node:
        node = self.cmp()
        while self.peek().text == "&&":
            self.next()
            node = BinOp("&&", node, self.cmp())
        return node

    def cmp(self) -> Node:
        node = self.unary()
        if self.peek().text in ("==", "!=", "<", "<=", ">", ">="):
            op = self.next().text
            node = BinOp(op, node, self.unary())
        return node

    def unary(self) -> Node:
        if self.peek().text == "!":
            self.next()
            return Not(self.unary())
        return self.primary()

    def primary(self) -> Node:
        t = self.next()
        if t.kind == "number":
            v = float(t.text)
            return Literal(int(v) if v.is_integer() and "." not in t.text and "e" not in t.text.lower() else v)
        if t.kind == "string":
            return Literal(_unquote(t.text))
        if t.text == "(":
            node = self.or_()
            self.expect(")")
            return node
        if t.kind == "ident":
            if t.text == "true":
                return Literal(True)
            if t.text == "false":
                return Literal(False)
            if t.text == "null":
                return Literal(None)
            if self.peek().text == "(":
                return self.call(t)
            return self.path(t)
        raise ExpressionError(f"unexpected {t.text or 'end of expression'!r} at {t.pos}")

    def call(self, name_tok: _Tok) -> Node:
        name = name_tok.text
        if name not in FUNCTIONS:
            raise ExpressionError(f"unknown function {name!r}")
        self.expect("(")
        args: list[Node] = []
        if self.peek().text != ")":
            args.append(self.or_())
            while self.peek().text == ",":
                self.next()
                args.append(self.or_())
        self.expect(")")
        lo, hi = FUNCTIONS[name]
        if len(args) < lo or (hi is not None and len(args) > hi):
            raise ExpressionError(f"{name}() takes {lo}{'' if hi == lo else '+' if hi is None else f'-{hi}'} argument(s), got {len(args)}")
        return Call(name, tuple(args))

    def path(self, root_tok: _Tok) -> Node:
        if root_tok.text not in ROOTS:
            raise ExpressionError(f"unknown root {root_tok.text!r}; expected one of {', '.join(ROOTS)}")
        segs: list[Union[str, int]] = []
        while self.peek().text in (".", "["):
            if self.next().text == ".":
                t = self.next()
                if t.kind != "ident":
                    raise ExpressionError(f"expected a name after '.' at {t.pos}")
                segs.append(t.text)
            else:
                t = self.next()
                if t.kind == "number" and re.fullmatch(r"\d+", t.text):
                    segs.append(int(t.text))
                elif t.kind == "string":
                    segs.append(_unquote(t.text))
                else:
                    raise ExpressionError(f"expected an index or quoted key at {t.pos}")
                self.expect("]")
        return Path(root_tok.text, tuple(segs))


# ---------------------------------------------------------------- public API

def parse(expression: str) -> Node:
    """Parse the inside of ``${{ ... }}`` (or the whole ``${{ ... }}`` string)."""
    m = _WHOLE_RE.match(expression)
    src = m.group(1) if m and expression.count("${{") == 1 else expression
    return _Parser(src).parse()


def find(text: str) -> list[str]:
    """Every expression body inside a string."""
    return [m.group(1) for m in _EXPR_RE.finditer(text)]


def is_expression(value: Any) -> bool:
    return isinstance(value, str) and "${{" in value


def walk(node: Node) -> Iterator[Node]:
    yield node
    if isinstance(node, Not):
        yield from walk(node.operand)
    elif isinstance(node, BinOp):
        yield from walk(node.left)
        yield from walk(node.right)
    elif isinstance(node, Call):
        for a in node.args:
            yield from walk(a)


def paths(node: Node) -> list[Path]:
    return [n for n in walk(node) if isinstance(n, Path)]


def iter_strings(value: Any) -> Iterator[str]:
    """All strings inside a nested value (used to find expressions in ``with``)."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from iter_strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from iter_strings(v)


def truthy(value: Any) -> bool:
    if value is None or value is False:
        return False
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value == 0:
        return False
    if value == "":
        return False
    return True


def _get(value: Any, seg: Union[str, int]) -> Any:
    if isinstance(value, dict):
        return value.get(seg) if isinstance(seg, str) else value.get(str(seg))
    if isinstance(value, (list, tuple)) and isinstance(seg, int):
        return value[seg] if 0 <= seg < len(value) else None
    if value is not None and isinstance(seg, str) and not seg.startswith("_"):
        return getattr(value, seg, None)
    return None


def _compare(op: str, a: Any, b: Any) -> bool:
    if op == "==":
        return a == b
    if op == "!=":
        return a != b
    num = (int, float)
    if isinstance(a, num) and isinstance(b, num) and not isinstance(a, bool) and not isinstance(b, bool):
        pass
    elif isinstance(a, str) and isinstance(b, str):
        pass
    else:
        return False
    return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]


def _call(name: str, args: list[Any]) -> Any:
    if name == "length":
        v = args[0]
        return len(v) if isinstance(v, (str, list, dict, tuple)) else 0
    if name == "contains":
        hay, needle = args
        if isinstance(hay, str):
            return isinstance(needle, str) and needle.lower() in hay.lower()
        if isinstance(hay, (list, tuple)):
            return needle in hay
        if isinstance(hay, dict):
            return needle in hay
        return False
    if name == "startsWith":
        return isinstance(args[0], str) and isinstance(args[1], str) and args[0].lower().startswith(args[1].lower())
    if name == "endsWith":
        return isinstance(args[0], str) and isinstance(args[1], str) and args[0].lower().endswith(args[1].lower())
    if name == "join":
        sep = args[1] if len(args) > 1 else ","
        v = args[0]
        return str(sep).join(_to_str(x) for x in v) if isinstance(v, (list, tuple)) else _to_str(v)
    if name == "coalesce":
        return next((a for a in args if a is not None), None)
    if name == "toJSON":
        return json.dumps(args[0], sort_keys=True)
    if name == "fromJSON":
        return json.loads(args[0]) if isinstance(args[0], str) else None
    raise ExpressionError(f"unknown function {name!r}")  # pragma: no cover


def evaluate(node: Node, context: dict[str, Any]) -> Any:
    if isinstance(node, Literal):
        return node.value
    if isinstance(node, Path):
        value = context.get(node.root)
        for seg in node.segments:
            value = _get(value, seg)
            if value is None:
                return None
        return value
    if isinstance(node, Not):
        return not truthy(evaluate(node.operand, context))
    if isinstance(node, BinOp):
        if node.op == "&&":
            left = evaluate(node.left, context)
            return evaluate(node.right, context) if truthy(left) else left
        if node.op == "||":
            left = evaluate(node.left, context)
            return left if truthy(left) else evaluate(node.right, context)
        return _compare(node.op, evaluate(node.left, context), evaluate(node.right, context))
    if isinstance(node, Call):
        return _call(node.name, [evaluate(a, context) for a in node.args])
    raise ExpressionError(f"cannot evaluate {node!r}")  # pragma: no cover


def _to_str(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (dict, list)):
        return json.dumps(v, sort_keys=True)
    return str(v)


def render(value: Any, context: dict[str, Any]) -> Any:
    """Resolve every expression inside a value (strings, lists and dicts, recursively)."""
    if isinstance(value, str):
        if "${{" not in value:
            return value
        m = _WHOLE_RE.match(value)
        if m and value.count("${{") == 1:
            return evaluate(_Parser(m.group(1)).parse(), context)
        return _EXPR_RE.sub(lambda mm: _to_str(evaluate(_Parser(mm.group(1)).parse(), context)), value)
    if isinstance(value, dict):
        return {k: render(v, context) for k, v in value.items()}
    if isinstance(value, list):
        return [render(v, context) for v in value]
    return value


def compile_all(value: Any) -> list[tuple[str, Node]]:
    """Parse every expression inside a value. Raises ExpressionError on the first bad one."""
    out = []
    for s in iter_strings(value):
        for body in find(s):
            out.append((body.strip(), _Parser(body).parse()))
    return out


Evaluator = Callable[[str, dict[str, Any]], Any]
