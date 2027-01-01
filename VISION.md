# Vision

**Define Once. Build Consistently. Execute Anywhere.**

Universal Agent Project Spec (UAPS) is an open, framework-neutral way to describe an LLM or agentic application as files a person can read and a machine can check: which agents it has, what each may do, which skills and tools they use, how they work together, and how the team knows it works. From one description, teams validate, evaluate and build to the runtime they already use.

It is an open-source initiative by Imbibe AI.

## The problem

An agent project today is spread across a coding-agent file (AGENTS.md), skills (Agent Skills), tool servers (MCP), framework code (LangGraph, OpenAI Agents SDK, CrewAI, Google ADK) and whichever evaluation tool the team picked. Each piece checks itself. Nothing says *this application is these agents, tools, prompts, models, evals and permissions* and checks that they fit together. Switching frameworks means rewriting. Permissions live in code review comments. Evals drift from requirements.

## What UAPS is

- **A specification**: a small set of document kinds (Project, Agent, Tool, Workflow, EvalSuite) with JSON Schemas and rules for how they reference each other. See [SPECIFICATION.md](SPECIFICATION.md).
- **A development lifecycle**: Constitution → Specify → Clarify → Plan → Tasks → Implement → Evaluate → Release, with templates for each stage, compatible with GitHub Spec Kit.
- **Reference tooling**: a Python SDK, a validator, a CLI, an evaluation runner and adapters that build to LangGraph, the OpenAI Agents SDK, CrewAI and Google ADK.

## What UAPS is not

- **Not a runtime or orchestration framework.** Adapters build to existing runtimes. The small reference orchestrator exists so every target behaves the same on workflows, not to compete with them.
- **Not a replacement for existing standards.** Skills stay `SKILL.md`. Tools stay MCP. Remote agents stay A2A. Traces stay OpenTelemetry. UAPS adds only what none of them define.
- **Not a lowest common denominator.** Target-specific settings live under `x-<target>` keys. What a target cannot express fails the build loudly instead of disappearing.

## Principles

1. **Prefer existing standards** over new formats.
2. **Vendor and framework neutrality.** No document requires a particular model provider or framework.
3. **Security by default.** Every tool declares its side effects; anything that writes or acts outside the app declares an approval rule; secrets are references; remote skills are pinned.
4. **Fail loudly.** Unsupported features are build errors, never silent drops.
5. **Human-readable, machine-checkable.** YAML for people, JSON Schema for tools, stable diagnostic codes for CI.
6. **Reproducible.** The same project builds the same output.
7. **Small core, explicit extensions.** The portable core grows only when every target can express a feature.
8. **Community governance.** See [GOVERNANCE.md](GOVERNANCE.md).

## Who it is for

- Teams that run more than one agent framework, or expect to switch.
- Platform teams that need to review what agents may do before they ship.
- Coding agents, which work better with one predictable project layout and a validator they can run.
- Framework and tool authors who want one description to import from.

## Success looks like

- A project written once validates in CI, passes its eval suite, and builds to at least two runtimes with the same eval results.
- A reviewer can answer "what can this agent do without asking a human?" from the files alone.
- Other tools read `agent-project.yaml` without depending on this repository's code.
