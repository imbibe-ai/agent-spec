# {number} · {title}: plan

> Stage 4 of the Agent Spec lifecycle: **Plan**. How the requirements in spec.md are met, in Agent Spec terms.

## Components

| Component | Kind | File | Requirements |
|---|---|---|---|
| | Agent | `agents/<name>/agent.yaml` | REQ-… |
| | Tool | `tools/<name>.yaml` | REQ-… |
| | Workflow | `workflows/<name>.yaml` | REQ-… |
| | EvalSuite | `evals/<name>/eval.yaml` | REQ-… |

## Models

<!-- Which model aliases (model:default, model:fast …) each agent uses, and why. -->

## Tools and permissions

<!-- For each tool: side-effect class, approval rule, and which agents may use it. -->

## Build targets

<!-- Which of langgraph, openai-agents, crewai, google-adk this feature must run on. Note any x- extensions and why. -->

## Risks

- <risk> → <mitigation>
