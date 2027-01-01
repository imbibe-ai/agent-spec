# Universal Agent Project Spec (UAPS) · Specification · v1alpha1

> Status: **alpha**. `v1alpha1` may change in incompatible ways until `v1`. Every change is listed in [CHANGELOG.md](CHANGELOG.md). The JSON Schemas in [`schemas/v1alpha1/`](schemas/v1alpha1/) are normative for document shape; this document is normative for everything the schemas cannot express (discovery, references, expressions, validation rules and the build contract).

The key words MUST, MUST NOT, SHOULD and MAY are to be read as described in RFC 2119.

## 1. Scope

UAPS describes an LLM or agentic application as a set of files: a project manifest, agents, native tools, workflows and evaluation suites. It reuses other standards instead of redefining them:

| Concern | Standard used | What UAPS adds |
|---|---|---|
| Coding-agent instructions | [AGENTS.md](https://agents.md/) | Nothing. `init` writes one. |
| Skills | [Agent Skills](https://agentskills.io/specification) (`SKILL.md`) | Sources, pins and which agents bind them |
| External tools | [Model Context Protocol](https://modelcontextprotocol.io/) | Server registry, allow lists, side-effect classes |
| Remote agents | [A2A](https://a2a-protocol.org/) Agent Cards | Handoffs and `remote-agent` steps by card URL |
| I/O contracts | JSON Schema 2020-12 (the dialect MCP uses) | Cross-checks between steps and targets |
| Traces and eval results | OpenTelemetry GenAI semantic conventions | Which attributes a runner reports |

Out of scope: agent runtime semantics (reasoning loops), tool wire protocols, metric implementations and vector store protocols.

## 2. Documents

### 2.1 Envelope

Every UAPS document is a YAML (or JSON) mapping with four keys:

```yaml
apiVersion: uaps.imbibe.ai/v1alpha1   # MUST be exactly this for v1alpha1
kind: Agent                                # Project | Agent | Tool | Workflow | EvalSuite | Policy | Pipeline | Deployment
metadata:
  name: researcher                         # see 2.2
  version: 0.1.0                           # optional, SemVer 2.0
  description: ...                         # optional, ≤ 1024 characters
  labels: {}                               # optional string map
  annotations: {}                          # optional string map
spec: {}                                   # kind-specific, see the schema for the kind
```

| kind | Schema | Default location |
|---|---|---|
| `Project` | [project.schema.yaml](schemas/v1alpha1/project.schema.yaml) | `agent-project.yaml` at the project root |
| `Agent` | [agent.schema.yaml](schemas/v1alpha1/agent.schema.yaml) | `agents/<name>/agent.yaml` |
| `Tool` | [tool.schema.yaml](schemas/v1alpha1/tool.schema.yaml) | `tools/<name>.yaml` |
| `Workflow` | [workflow.schema.yaml](schemas/v1alpha1/workflow.schema.yaml) | `workflows/<name>.yaml` |
| `EvalSuite` | [eval-suite.schema.yaml](schemas/v1alpha1/eval-suite.schema.yaml) | `evals/<name>/eval.yaml` |
| `Policy` | [policy.schema.yaml](schemas/v1alpha1/policy.schema.yaml) | `policies/<name>.yaml` |
| `Pipeline` | [pipeline.schema.yaml](schemas/v1alpha1/pipeline.schema.yaml) | `pipelines/<name>.yaml` |
| `Deployment` | [deployment.schema.yaml](schemas/v1alpha1/deployment.schema.yaml) | `deployment/<name>.yaml` |
| Skill (not a kind) | [skill-frontmatter.schema.yaml](schemas/v1alpha1/skill-frontmatter.schema.yaml), a mirror of agentskills.io | `skills/<name>/SKILL.md` |

### 2.2 Names

Every `metadata.name`, skill name, step id, model alias and MCP server name MUST match the Agent Skills naming rule: 1–64 characters, lowercase `a-z` and `0-9`, single hyphens, no leading or trailing hyphen (`^[a-z0-9]+(-[a-z0-9]+)*$`).

A component's name SHOULD equal its folder (agents, eval suites) or file stem (tools, workflows). A skill's name MUST equal its folder, as Agent Skills requires.

### 2.3 Extensions

Keys that start with `x-` are target-specific extensions (`x-langgraph`, `x-openai-agents`, `x-crewai`, `x-google-adk`). They are allowed only where the schema has a `^x-` pattern: on `spec` of every kind, on workflow steps, on model profiles and on MCP server entries. Tools MUST keep them unchanged when reading and writing documents. An adapter reads only its own `x-<target>` key and ignores others.

## 3. Project layout and discovery

1. The project root is the folder that holds `agent-project.yaml`. It is the only required file and MUST contain exactly one document of kind `Project`.
2. The loader reads every `*.yaml` and `*.yml` file under the component paths (`spec.paths.agents`, `tools`, `workflows`, `evals`, `policies`, `pipelines`, `deployment`; defaults are the same names). A file whose `apiVersion` is in the `uaps.imbibe.ai` group is indexed by `kind` and `metadata.name`; other YAML files (datasets, configuration for other tools) are ignored.
3. An UAPS document outside those paths is reported (AS104) and ignored, except under `spec.paths.build`.
4. Skills are the subfolders of `spec.paths.skills` (default `skills`) that contain a `SKILL.md`, plus the manifest's `spec.skills` entries. A manifest entry with a `path` source is loaded and checked like a local skill. A `git` source MUST pin a full 40-character commit; it is not fetched by validation.
5. Prompts are files under `spec.paths.prompts` (default `prompts`) with one of the suffixes `.md`, `.prompt` (Dotprompt), `.prompty`, `.txt`, `.jinja`, `.j2`. A prompt's name is its `name` frontmatter key or the file stem; its version is its `version` frontmatter key. All other frontmatter belongs to the prompt format and is passed through.
6. Two components of the same kind MUST NOT share a name (AS011).
7. Folders named `.git`, `.venv`, `venv`, `node_modules` and `__pycache__` are never read.

Recommended layout (what `uaps init` writes):

```text
my-project/
├── agent-project.yaml
├── AGENTS.md
├── specs/constitution.md, specs/NNN-feature/{spec,clarify,plan,tasks}.md
├── agents/<name>/{agent.yaml, instructions.md}
├── skills/<name>/SKILL.md
├── tools/<name>.yaml            # code in src/
├── workflows/<name>.yaml
├── prompts/
├── evals/<suite>/{eval.yaml, datasets/}
├── src/  tests/
└── build/                       # generated, git-ignored
```

## 4. References

Documents refer to each other with typed strings. The schema checks their shape; the validator checks that they resolve.

| Reference | Resolves to | Example |
|---|---|---|
| `agent:<name>` | an `Agent` | `agent:writer` |
| `tool:<name>` | a native `Tool` | `tool:citation-formatter` |
| `mcp:<server>/<tool>` | a tool on an MCP server declared in the manifest | `mcp:arxiv/search_papers` |
| `skill:<name>` | a local or manifest skill | `skill:literature-review` |
| `workflow:<name>` | a `Workflow` | `workflow:research-pipeline` |
| `prompt:<name>[@<version>]` | a prompt file; with a version, its frontmatter `version` MUST match | `prompt:summarize@1.2.0` |
| `model:<alias>` | a profile under the manifest's `spec.models` | `model:default` |
| `pipeline:<name>` | a `Pipeline` | `pipeline:papers-index` |
| `policy:<name>` | a `Policy` | `policy:house-rules` |
| `secret:<NAME>` | a secret supplied by the environment at run time | `secret:OPENAI_API_KEY` |
| `REQ-nnn` | a requirement id mentioned in a file under `spec.lifecycle.specs` | `REQ-001` |

Secrets MUST be referenced, never inlined. Model ids MAY use `${ENV_VAR}`, resolved from the selected environment's `variables` or the process environment.

## 5. Permissions and approvals

### 5.1 Side-effect classes

Every native tool MUST declare `spec.sideEffects`:

| Class | Meaning |
|---|---|
| `none` | pure computation |
| `read` | reads state outside the process |
| `write` | changes state the application owns |
| `external` | acts outside the application: sends, pays, posts, deletes |

Tools of class `write` or `external` MUST declare `approval` (`never`, `first-use` or `always`). Tools of class `none` or `read` default to `never`.

MCP tools are denied unless listed in the server's `allowTools`. Their class is declared in the server's `toolPolicies`; a tool with no entry MUST be treated as `external` (AS221).

### 5.2 Effective approval

For one tool bound to one agent, the effective approval rule is the strictest (`never` < `first-use` < `always`) of:

1. the tool's own rule (`approval`, or the MCP `toolPolicies` entry);
2. the agent's binding override (`tools: [{ref, approval}]`), which MUST NOT be looser than 1 (AS220);
3. `always`, if the tool's side-effect class is in the agent's `permissions.requireApprovalFor` (default `[write, external]`).

Build targets MUST enforce the effective rule or fail the build. They MUST list in the build report any `permissions` (network, filesystem, limits) they could not enforce.

### 5.3 Limits and network

- `limits.maxToolCalls`: the call that passes the limit stops the run with `LimitExceeded`.
- `limits.maxTokensPerRun`: input plus output tokens, summed over every model call in the agent's run. A target SHOULD check after each model call and stop the run with `LimitExceeded` as soon as the total passes the limit; a target that only learns usage at the end of the run MUST fail the run then, and say so in its portability notes.
- `network.allow`: when the agent sets it, a native HTTP tool (`implementation.http`) whose host is not allowed MUST be refused with the error code `NETWORK_DENIED`, without sending the request. Entries are host names, `*.example.com` for a domain and its subdomains, or `*` for any host. The validator warns when a bound HTTP tool's host is not allowed (AS223). Model endpoints and MCP servers declared in the manifest are not subject to this list, and Python tools are not sandboxed.

### 5.4 Policies

A `Policy` is a reusable set of rules. The manifest's `spec.policies` apply to every agent; an agent's `spec.policies` add more. Policies only tighten. For each rule the strictest of the agent and every applicable policy wins:

| Rule | Combination |
|---|---|
| `permissions.requireApprovalFor` | union |
| `permissions.limits.*` | the smallest value set anywhere |
| `permissions.network.allow`, `filesystem.read`, `filesystem.write` | intersection of the lists that are set (`*` allows anything) |
| `guardrails` | the agent's, then each policy's, without duplicates |
| `tools.deny` | an agent MUST NOT bind a denied tool; `mcp:<server>/*` denies a whole server (AS225) |
| `tools.maxSideEffects` | an agent MUST NOT bind a tool whose side-effect class is higher (`none` < `read` < `write` < `external`) (AS225) |

Effective approvals (§5.2) use the combined `requireApprovalFor`. A run that would bind a forbidden tool MUST fail before the model is called. An unknown policy reference is an error (AS224).

## 6. Workflows

### 6.1 Execution model

A workflow is a directed acyclic graph of steps. `needs` lists the steps that MUST finish before a step starts. Steps whose needs are met MAY run in parallel. A cycle is an error (AS302).

| Step `type` | Runs | Required key |
|---|---|---|
| `agent` | one agent run | `agent` |
| `tool` | one tool call | `tool` |
| `workflow` | a sub-workflow; recursion is an error (AS310) | `workflow` |
| `remote-agent` | an A2A agent by Agent Card URL | `remoteAgent` |
| `human` | waits for a person to approve, review or provide input | `human` |

For each step, in order:

1. If `when` is present and evaluates falsy, the step is **skipped**: its status is `skipped`, its output is `null`, and it writes nothing. Its dependents still run.
2. `with` is rendered (section 6.2) and passed as the target's input.
3. If `loop` is present, the step runs again until `loop.until` is truthy, at most `loop.maxIterations` times. `loop.iteration` counts from 1.
4. On success, each `writes` entry is evaluated and stored under its state key. Keys MUST be declared in `spec.state` (AS305).
5. On failure, `onError` applies (`fail` stops the workflow; `continue` marks the step `failed` and goes on; `retry` runs the step again up to `maxRetries` times). The step's policy overrides the workflow's.

A human step of kind `approve` that is rejected either fails the workflow (`onReject: fail`) or skips every step that depends on it (`onReject: skip-dependents`). Its output is `{approved: bool, comment?: string}`; for kind `input` it is the provided value, validated against `inputSchema`.

The workflow output is the `output.from` map, rendered after all steps finish.

### 6.2 Expressions

Values of the form `${{ … }}` are expressions. The language is deliberately small, close to GitHub Actions expressions, so it can be translated to every target:

- **Literals:** `null`, `true`, `false`, numbers, `'single'` or `"double"` quoted strings.
- **Paths:** `workflow.input.<field>`, `steps.<id>.output[.…]`, `steps.<id>.status`, `state.<key>[.…]`, `loop.iteration`. Segments MAY contain hyphens (`steps.approve-papers.output`); `[0]` and `['key']` index lists and maps. A missing path evaluates to `null`.
- **Operators:** `!`, `&&`, `||`, `==`, `!=`, `<`, `<=`, `>`, `>=`, parentheses. There is no arithmetic. `&&` and `||` return one of their operands. `<`-style comparisons between values that are not both numbers or both strings are `false`.
- **Functions:** `length(x)`, `contains(haystack, needle)` (case-insensitive for strings), `startsWith(s, p)`, `endsWith(s, p)`, `join(list, sep=",")`, `coalesce(a, b, …)`, `toJSON(x)`, `fromJSON(s)`.
- **Truthiness:** `null`, `false`, `0` and `""` are falsy; everything else, including empty lists and maps, is truthy.
- **Rendering:** a string that is exactly one expression keeps the value's type; a string with text around expressions is interpolated to a string. Expressions inside lists and maps in `with` are rendered recursively.

Scoping rules, checked by the validator:

- `with` and `when` of step S MAY read `steps.X` only if X is upstream of S (reachable through `needs`) (AS304).
- `writes` and `loop.until` of step S MAY also read `steps.S`.
- `output.from` MAY read any step.
- A `state.K` read by step S SHOULD be written by a step upstream of S (AS311).

## 7. Evaluation

An `EvalSuite` declares what to evaluate; a **runner** computes it. `target` is an agent, workflow or native tool (other kinds need a runner plugin, AS215). Each dataset case is a JSON object with at least the input field (default `input`); `id` and `expected` are optional.

Metrics are named `<runner>/<metric>`. The built-in runner provides:

| Metric | Passes when | Params |
|---|---|---|
| `builtin/exact-match` | output equals `expected` (or `expected[params.field]`) | `field`, `path` |
| `builtin/contains` | output text contains every string in `params.values` or `expected` | `values`, `path`, `caseSensitive` |
| `builtin/regex` | output text matches `params.pattern` | `pattern`, `path` |
| `builtin/json-schema` | output validates against `params.schema`, or the target's output schema | `schema` |
| `builtin/llm-judge` | the `judge` model scores the output from 0 to 1 against `params.rubric`, at or above `params.passScore` (default `threshold.min`, else 0.5) | `rubric`, `passScore` |
| `builtin/tool-called` | the run called every tool in `params.tools` | `tools`, `forbid` |

A metric passes its `threshold` when the mean score is within `min`/`max` and the share of passing cases is at least `passRate`; with no threshold every case must pass. With `repetitions: k` a case passes only if all k runs pass. A run that fails with an error scores 0. A metric whose runner is not installed is skipped and MUST NOT count as passed; so is a plugin metric that needs a real model when the run is scripted (offline). `budgets` fail the suite when the p95 latency or the mean tokens or cost per case exceed them. Cost is computed from an optional `x-pricing: {inputPerMTok, outputPerMTok}` extension on the model profile. `regression.maxDrop` fails a metric whose mean drops by more than that amount against the baseline results file. A suite with `gate: true` fails `uaps evaluate`.

Two runner plugins ship with the reference implementation:

- `promptfoo/<assertion>` grades each case's recorded output with a promptfoo assertion of that type (`icontains`, `contains-any`, `is-json`, `javascript`, `similar`, `llm-rubric`, …). `params` become the assertion's fields; a `value` of `$expected` is replaced by the case's expected value. promptfoo never calls the target.
- `ragas/<metric>` computes a RAGAS metric (`faithfulness`, `answer-relevancy`, `context-precision`, `context-recall`, `factual-correctness`, `response-groundedness`, `exact-match`, `bleu`, `rouge`, …) from the case's question (`params.question`), the output (`params.path`), the results of the tools in `params.contextsFrom` as retrieved contexts, and `expected` as the reference (`params.reference`). A case passes at `params.passScore` (default 0.7). Metrics that need a model use the metric's `judge`.

Results SHOULD be reported with the OpenTelemetry `gen_ai.evaluation.*` attribute names (`gen_ai.evaluation.name`, `gen_ai.evaluation.score.value`, `gen_ai.evaluation.score.label`, `gen_ai.evaluation.explanation`).

## 8. Build targets

`uaps build --target <t>` turns a valid project into a runnable application for one framework. A target:

1. MUST declare which portable features it supports natively, supports by emulation, or does not support.
2. MUST fail the build, naming the feature and the file, when the project uses a feature the target does not support. It MUST NOT drop it silently.
3. MUST write a build report listing every emulated feature and every permission it could not enforce.
4. MUST apply the effective approval rules of section 5.2.
5. MUST read only its own `x-<target>` extensions.

The portable feature set and each target's support are listed in [docs/portability.md](docs/portability.md).

### 8.1 Long-term memory

An agent with `memory.longTerm.enabled: true` MUST be given two tools: `remember` (`{text}`: save one fact) and `recall` (`{query, k}`: return up to `k` saved facts, most relevant first). `scope` decides who shares facts: `agent` (default; this agent, every user), `user` (this agent and user), `session` (one run of the application) or `global` (every agent). Facts older than `retentionDays` MUST NOT be returned. Where facts are stored is a runtime choice; the reference runtime keeps one JSON Lines file per scope under `.uaps/memory/`. When `longTerm.store` names a `pipeline:`, `recall` MUST rank facts with that pipeline's index (BM25, or its embedding model).

### 8.2 Knowledge pipelines

A `Pipeline` names documents (`sources`, glob patterns relative to the project root; text, Markdown or JSON Lines), how to split them (`chunking`: `paragraph` or `fixed`, with `size` and `overlap` in characters), how to index them (`index.type`: `bm25`, or `embedding` with an embedding model profile) and how much to return (`retrieval.k`, `minScore`). An agent that lists `pipeline:<name>` in `knowledge` MUST be given one read-only tool, `search_<name>` (`{query, k}`), that returns up to `k` passages with their `source`, `chunk` and `score`, best first. A source that matches no files is a warning (AS226); an embedding index with no model is an error (AS227). The reference runtime caches embeddings under `.uaps/index/` and reindexes when a source changes.

### 8.3 A2A

An agent with `a2a.expose: true` is published as an [A2A 1.0](https://a2a-protocol.org/) agent. Its Agent Card MUST have `name`, `description`, `supportedInterfaces` (one `JSONRPC` interface at `<base>/a2a/<agent>`, `protocolVersion` `1.0`), `version`, `capabilities`, `defaultInputModes`, `defaultOutputModes` and `skills` (from `a2a.skills`, or one skill named after the agent). `uaps a2a card <agent>` prints it; builds write every exposed agent's card to `agent-cards/<agent>.json` with `${UAPS_PUBLIC_URL}` as the base.

`uaps serve` runs a project as an HTTP service:

| Method and path | Purpose |
|---|---|
| `GET /healthz` | liveness, project, target and exposed agents |
| `POST /run` | `{"target", "input"}` → `{"output", "steps", "usage"}` |
| `GET /.well-known/agent-card.json` | the card of the entrypoint agent if exposed, else the first exposed agent |
| `GET /a2a/<agent>/.well-known/agent-card.json` | the agent's card |
| `POST /a2a/<agent>` | JSON-RPC: `SendMessage` (A2A 1.0, header `A2A-Version: 1.0`) and `message/send` (A2A 0.3, no header) |

A `SendMessage` returns a completed or failed `Task` with the agent's output as one artifact (a `data` part for structured output, else `text`). Human approvals in a service MUST be denied unless the operator started it with `--yes`.

A client (handoffs with `a2a:` and `remote-agent` steps) MUST fetch the card, pick its `JSONRPC` interface, send the input as a `data` part (or `text` for a string), and return the task's artifact. It MUST speak 1.0 to a card that lists `protocolVersion` 1.0 and 0.3 otherwise. A network or protocol error MUST fail the step, so `onError` applies. A handoff to an A2A agent is a tool `transfer_to_remote_<host>` whose result is the agent's final answer.

### 8.4 Deployments

A `Deployment` says how a build runs as a service: `target`, `environment`, `platforms` (`docker-compose`, `kubernetes`), `image`, `port`, `publicUrl`, `replicas`, `resources`, `approvals` (`deny` or `approve-all`) and `kubernetes` options. `uaps deploy render <name>` MUST build the target and write `docker-compose.yaml` and `kubernetes.yaml` (a `Deployment` and a `Service`) that run `uaps serve` with health checks on `/healthz`. Environment variables are written as values; secrets MUST only be named (Compose passes them through from the caller's shell, Kubernetes reads them from a `Secret`, default `<deployment>-secrets`). An environment the manifest does not define is an error (AS228); `approve-all` is a warning (AS229).

### 8.5 Oracle Agent Spec export

`uaps export oracle-agentspec` (also `uaps build --target oracle-agentspec`) writes [Open Agent Specification](https://oracle.github.io/agent-spec/) JSON, one file per agent (`agents/<name>.json`) and workflow (`flows/<name>.json`), loadable with Oracle's `pyagentspec`:

| UAPS | Agent Spec |
|---|---|
| Agent | `Agent` (`system_prompt`, `llm_config`, `tools`, `inputs`, `outputs`); a `Swarm` when it hands off |
| A2A handoff, `remote-agent` step | `A2AAgent` |
| Model profile | `OpenAiConfig`, `OllamaConfig`, `VllmConfig`, or `OpenAiCompatibleConfig` |
| Python tool, HTTP tool, MCP tool | `ServerTool`, `RemoteTool` (`{x}` becomes `{{x}}`), `MCPTool` with a stdio or streamable HTTP transport |
| approval other than `never` | `requires_confirmation: true` |
| Workflow | `Flow`: `StartNode`, then `AgentNode`, `ToolNode`, `FlowNode` or `InputMessageNode` per step in dependency order, `EndNode` |
| `with` and `output.from` | data-flow edges for single references (following `state` to the step that writes it); literals become input defaults |

Agent Spec fills an agent's inputs into `{{placeholders}}` in its system prompt, so inputs the prompt does not mention are appended as an `Input` list. Features with no Agent Spec field (guardrails, limits, memory, knowledge, skills, policies, `when`, `loop`, `onError`, expressions that are not one reference, approve steps) MUST be listed in `EXPORT_REPORT.md` and are kept in each component's `metadata.uaps`. Secret values and `api_key` are never written. `uaps import oracle-agentspec <file-or-folder>` reads Agent, Swarm and Flow components back; with `metadata.uaps` it restores the original documents exactly, and without it it maps Agent Spec fields to UAPS and writes a stub for each `ServerTool`, whose code Agent Spec does not carry.

## 9. Validation rules

A conforming validator MUST report every rule below with its code. **Errors** make the project invalid; **warnings** do not. Codes `AS7xx` come from a build target's check (`uaps validate --target` and `uaps build`).

| Code | Severity | Rule |
|---|---|---|
| `AS001` | error | File could not be read or parsed |
| `AS002` | error | Unknown or missing kind |
| `AS003` | error | Unsupported apiVersion |
| `AS010` | error | Project manifest (agent-project.yaml) not found |
| `AS011` | error | Duplicate component name |
| `AS012` | error | More than one Project document |
| `AS100` | error | Document does not match its JSON Schema |
| `AS101` | warning | metadata.name does not match the file or folder name |
| `AS102` | error | SKILL.md has no valid YAML frontmatter |
| `AS103` | error | Skill name does not match its folder |
| `AS104` | warning | UAPS document outside the discovery paths |
| `AS105` | error | Embedded input/output schema is not a valid JSON Schema |
| `AS201` | error | Model alias not declared in the manifest |
| `AS202` | error | Native tool not found |
| `AS203` | error | MCP server not declared in the manifest |
| `AS204` | error | MCP tool not listed in the server's allowTools |
| `AS205` | error | Skill not found |
| `AS206` | error | Agent not found |
| `AS207` | error | Workflow not found |
| `AS208` | error | Prompt not found or version mismatch |
| `AS209` | error | Pipeline not found |
| `AS210` | error | Instructions file not found |
| `AS211` | error | Tool implementation file not found |
| `AS212` | error | Eval dataset file not found |
| `AS213` | error | Entrypoint does not resolve |
| `AS214` | error | Agent hands off to itself |
| `AS215` | warning | Reference kind not allowed or not supported here |
| `AS220` | error | Approval override is looser than the tool's own rule |
| `AS221` | warning | MCP tool has no declared side-effect class; treated as external |
| `AS222` | warning | toolPolicies names a tool that allowTools does not list |
| `AS223` | warning | HTTP tool's host is not in the agent's permissions.network.allow |
| `AS224` | error | Policy not found |
| `AS225` | error | A policy forbids binding this tool |
| `AS226` | warning | Pipeline source matches no files |
| `AS227` | error | Embedding index has no model |
| `AS228` | error | Deployment environment is not defined in the manifest |
| `AS229` | warning | Deployment approves every request |
| `AS300` | error | Duplicate step id |
| `AS301` | error | Step needs an unknown step |
| `AS302` | error | Step dependencies form a cycle |
| `AS303` | error | Expression syntax error |
| `AS304` | error | Expression references an unknown or non-upstream step |
| `AS305` | error | Unknown state key |
| `AS306` | warning | Workflow input field not declared |
| `AS307` | error | Step input key not declared by its target |
| `AS308` | warning | Required input of the step's target is not provided |
| `AS309` | error | Literal step input does not match the target's input schema |
| `AS310` | error | Workflow calls itself |
| `AS311` | warning | State key is read before any upstream step writes it |
| `AS312` | error | Unknown expression root or function |
| `AS401` | error | Unknown built-in metric |
| `AS402` | error | Judge metric has no judge model |
| `AS403` | warning | Requirement id not found in specs |
| `AS404` | warning | Metric needs a runner other than the suite's |
| `AS405` | error | Dataset line is not valid |
| `AS406` | error | Duplicate dataset case id |
| `AS500` | error | Value looks like an inline secret |
| `AS501` | warning | Environment variable is not defined in any environment |
| `AS502` | warning | Secret is not listed by any environment |
| `AS600` | warning | Skill requires a tool the agent does not bind |
| `AS700` | error | The build target does not support a feature the project uses |
| `AS701` | info | The build target emulates a feature the project uses |
| `AS702` | warning | The build target cannot enforce a declared permission |
| `AS703` | warning | The build target is not listed in the manifest's targets |

`AS101` is a warning for agents, tools, workflows and eval suites and an error for skills (reported as `AS103`), because Agent Skills requires it.

## 10. Versioning and compatibility

- The `apiVersion` carries the specification version. `v1alpha1` documents stay readable by every `0.x` release of the reference tooling; later alphas will ship a converter.
- The manifest's `spec.uaps` is the range of tooling versions the project was written for (PEP 440 specifier). Tools SHOULD warn when they are outside it.
- Once `v1` is published, a field or rule is removed only after a deprecation period of at least 12 months, following MCP's practice.

## 11. Conformance

- A **document** conforms when it validates against its kind's schema.
- A **project** conforms when `uaps validate` reports no errors.
- A **validator** conforms when it passes `tests/test_validator.py` (one case per rule in section 9).
- A **build target** conforms when it passes the conformance suite in `uaps.conformance` (`uaps conformance --target <t>`); see [docs/conformance.md](docs/conformance.md).
