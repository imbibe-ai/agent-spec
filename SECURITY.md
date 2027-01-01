# Security policy

## Reporting a vulnerability

Please do **not** open a public issue for security problems. Use GitHub's private vulnerability reporting on this repository (**Security → Report a vulnerability**). Include what you found, how to reproduce it, and which version you used.

We aim to acknowledge reports within 3 working days and to agree on a fix and disclosure date with you. We credit reporters who want to be credited.

## Supported versions

Agent Spec is pre-release (`0.x`). Only the latest release and `master` receive security fixes.

## What is in scope

- The reference tooling in this repository: loader, validator, expression evaluator, CLI, adapters and evaluation runner.
- Specification rules that, if followed, would still let a project grant more access than its files declare.

## Security model

Agent Spec files describe what an application is allowed to do. The tooling is built so that reading and validating a project never runs its code:

- **Validation does not execute project code.** `agent-spec validate` parses YAML with a safe loader and evaluates no expressions. Expressions are parsed by a small hand-written parser; there is no `eval`, and paths cannot reach attributes that start with `_`.
- **Secrets are references.** Documents use `secret:NAME`; the schema rejects inline API keys in `apiKey` fields and the validator flags values anywhere that look like keys (AS500).
- **Side effects are declared.** Every native tool declares `sideEffects`; `write` and `external` tools must declare an approval rule; MCP tools are denied unless allowed and are treated as `external` unless declared otherwise.
- **Approvals only get stricter.** An agent cannot loosen a tool's approval rule (AS220).
- **Remote skills are pinned** to a full commit hash and optionally a content hash.
- **Builds fail instead of dropping permissions.** A build target must enforce effective approvals and list every permission it could not enforce.

`agent-spec build`, `evaluate` and generated applications **do** run project code (native tools, model calls). Treat a project you did not write like any other code before building or running it.

## Known limitations

- Network, filesystem and limit permissions are declarative. Each target enforces what its runtime allows; the build report lists the rest.
- Prompt injection is not solved by a specification. Approval rules and side-effect classes limit what an injected instruction can do; they do not prevent it.
