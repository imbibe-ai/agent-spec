"""Native tool: format paper metadata as an APA-style citation."""
from __future__ import annotations


class ToolError(Exception):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(message)


def format_citation(title: str, authors: list[str], year: int, venue: str | None = None) -> dict:
    if not title or not authors or not year:
        raise ToolError("MISSING_FIELD", "title, authors and year are required")
    names = [a.strip() for a in authors if a.strip()]
    if len(names) == 1:
        who = names[0]
    elif len(names) == 2:
        who = f"{names[0]} & {names[1]}"
    else:
        who = ", ".join(names[:-1]) + f", & {names[-1]}"
    citation = f"{who} ({year}). {title.rstrip('.')}."
    if venue:
        citation += f" {venue}."
    return {"citation": citation}
