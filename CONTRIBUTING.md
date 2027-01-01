# Contributing to UAPS

Thank you for helping. UAPS is an open-source initiative by Imbibe AI and welcomes issues, discussions and pull requests from everyone.

## Ways to contribute

- **Feedback on the specification.** Open an issue with the `spec` label. Say which section of [SPECIFICATION.md](SPECIFICATION.md) or which schema you mean, and show a small YAML example.
- **Bug reports.** Include the `uaps --version` output, the command you ran, and the smallest project that shows the problem.
- **Adapters and runners.** New build targets and eval runners are plugins; see [ARCHITECTURE.md](ARCHITECTURE.md#extension-points). Please open an issue first so we can agree on the portable features it covers.
- **Examples and docs.** Always welcome.

## Development setup

```bash
git clone https://github.com/imbibe-ai/uaps
cd uaps
uv sync                          # creates .venv with the package and pytest, from uv.lock
uv run pytest
uv sync --extra langgraph        # to run a framework's tests too
```

With pip instead: `python -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]" && pytest`.

`uv.lock` pins every dependency. If you change `pyproject.toml`, run `uv lock` and commit the updated lockfile.

Python 3.11 or later is required.

## Pull requests

1. One topic per pull request. Keep unrelated formatting changes out.
2. Add or update tests. Every validation rule has a test in `tests/test_validator.py`; a new rule needs a new code in `uaps/diagnostics.py`, a row in SPECIFICATION.md section 9 and a test case.
3. A change to a schema needs a matching change to the Pydantic model and an entry in [CHANGELOG.md](CHANGELOG.md) under *Unreleased*.
4. Keep the example projects valid: `pytest` checks them.
5. Describe the change as *before* and *after*, the way a user would see it.

## Changing the specification

Changes to document shapes, references, expression semantics or validation rules follow the proposal process in [GOVERNANCE.md](GOVERNANCE.md): an issue describing the problem, a short written proposal, a review period, then a pull request that updates the schema, SPECIFICATION.md, the models, the tests and the changelog together.

Two rules guide every proposal:

- **Reuse before inventing.** If MCP, Agent Skills, A2A, AGENTS.md, OpenTelemetry or JSON Schema already covers it, reference that standard.
- **Portable or explicit.** A feature enters the portable core only when every supported target can express it. Otherwise it goes under `x-<target>`.

## Style

- Type hints on public functions. Pydantic v2 for models.
- Errors users will see are full sentences that say what to change.
- No new runtime dependency without discussion.

## Conduct

Be kind, assume good intent, and keep discussion about the work. Maintainers may remove comments or contributors that make the project unwelcoming. Report concerns privately to the maintainers listed in [GOVERNANCE.md](GOVERNANCE.md).

## License

By contributing you agree that your contributions are licensed under the [Apache License 2.0](LICENSE).
