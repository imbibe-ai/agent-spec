# Policies

A policy is a reusable set of rules that tightens what agents may do. Put house rules in one file instead of repeating them in every agent.

```yaml
# policies/house-rules.yaml
apiVersion: uaps.imbibe.ai/v1alpha1
kind: Policy
metadata:
  name: house-rules
spec:
  description: Rules every agent in this project follows.
  permissions:
    requireApprovalFor: [write, external]
    network: { allow: ["*.internal.example.com"] }
    limits: { maxToolCalls: 20, maxTokensPerRun: 100000, timeoutSeconds: 300 }
  tools:
    deny: [mcp:github/delete_repo, mcp:payments/*]
    maxSideEffects: write
  guardrails:
    - { name: builtin/no-secrets, stage: input }
    - { name: builtin/pii-redaction, stage: output }
```

Apply it to every agent in the manifest, or to one agent:

```yaml
# agent-project.yaml            # agents/<name>/agent.yaml
spec:                            spec:
  policies: [policy:house-rules]   policies: [policy:support-desk]
```

`uaps add-policy house-rules --all` (or `--agent <name>`) writes a starter file and applies it.

## How rules combine

Policies only tighten. For each rule the strictest of the agent and every policy wins:

- `requireApprovalFor`: every class listed anywhere.
- `limits`: the smallest value.
- `network.allow`, `filesystem.read` and `filesystem.write`: only what every list that is set allows.
- `guardrails`: the agent's, then each policy's.
- `tools.deny` and `tools.maxSideEffects`: the validator reports a forbidden binding (AS225), and a run fails before the model is called.

The full rules are in [SPECIFICATION.md §5.4](../SPECIFICATION.md#54-policies).
