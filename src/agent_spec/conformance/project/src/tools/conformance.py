"""Tool implementations for the conformance project. Deterministic, no I/O."""


class BoomError(Exception):
    code = "BOOM"


def echo(text: str) -> dict:
    return {"text": text}


def fail(text: str) -> dict:
    raise BoomError(f"fail was called with {text!r}")


def danger(text: str) -> dict:
    return {"text": f"did something external with {text}"}


def lookup(text: str) -> dict:
    return {"text": text.upper()}
