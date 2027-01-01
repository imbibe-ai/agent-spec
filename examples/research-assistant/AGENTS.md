# AGENTS.md

This is an UAPS project. Read `agent-project.yaml` first.

- Specs and requirements: `specs/`. Requirement ids look like `REQ-001`.
- Agents: `agents/<name>/agent.yaml`. Skills: `skills/` (Agent Skills format, do not change SKILL.md layout).
- Native tools: `tools/*.yaml` with code in `src/`.
- Before committing, run `uaps validate` and `uaps evaluate`.
