"""Workflow graph helpers shared by the validator, the reference runtime and adapters."""
from __future__ import annotations

from collections.abc import Iterable

from .models.workflow import Step, WorkflowSpecBody


class CycleError(ValueError):
    def __init__(self, cycle: list[str]):
        self.cycle = cycle
        super().__init__(" -> ".join(cycle))


def find_cycle(edges: dict[str, Iterable[str]]) -> list[str] | None:
    """A cycle in ``node -> deps`` edges, as a list of nodes, or ``None``."""
    WHITE, GREY, BLACK = 0, 1, 2
    colour = {n: WHITE for n in edges}
    stack: list[str] = []

    def visit(n: str) -> list[str] | None:
        colour[n] = GREY
        stack.append(n)
        for d in edges.get(n, ()):
            if d not in colour:
                continue
            if colour[d] == GREY:
                return stack[stack.index(d):] + [d]
            if colour[d] == WHITE:
                c = visit(d)
                if c:
                    return c
        stack.pop()
        colour[n] = BLACK
        return None

    for n in edges:
        if colour[n] == WHITE:
            c = visit(n)
            if c:
                return c
    return None


def levels(spec: WorkflowSpecBody) -> list[list[Step]]:
    """Steps grouped into waves: every step in a wave has all its needs in earlier waves.

    Steps in one wave may run in parallel. Order inside a wave follows the file.
    Raises :class:`CycleError` if ``needs`` has a cycle.
    """
    by_id = {s.id: s for s in spec.steps}
    cycle = find_cycle({s.id: s.needs for s in spec.steps})
    if cycle:
        raise CycleError(cycle)
    done: set[str] = set()
    out: list[list[Step]] = []
    remaining = list(spec.steps)
    while remaining:
        wave = [s for s in remaining if all(n in done or n not in by_id for n in s.needs)]
        out.append(wave)
        done.update(s.id for s in wave)
        remaining = [s for s in remaining if s.id not in done]
    return out


def topological(spec: WorkflowSpecBody) -> list[Step]:
    return [s for wave in levels(spec) for s in wave]


def ancestors(spec: WorkflowSpecBody, step_id: str) -> set[str]:
    """Every step that must finish before ``step_id`` starts."""
    by_id = {s.id: s for s in spec.steps}
    out: set[str] = set()
    todo = list(by_id[step_id].needs) if step_id in by_id else []
    while todo:
        n = todo.pop()
        if n in out or n not in by_id:
            continue
        out.add(n)
        todo.extend(by_id[n].needs)
    return out


def descendants(spec: WorkflowSpecBody, step_id: str) -> set[str]:
    out: set[str] = set()
    frontier = {step_id}
    while frontier:
        nxt = {s.id for s in spec.steps if set(s.needs) & frontier and s.id not in out}
        out |= nxt
        frontier = nxt
    return out
