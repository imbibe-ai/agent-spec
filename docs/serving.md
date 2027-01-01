# Serving, A2A and deployments

A UAPS project can run as an HTTP service. Agents you mark as exposed are published as [A2A 1.0](https://a2a-protocol.org/) agents, and other A2A agents can be called from handoffs and workflow steps. A `Deployment` document turns all of it into Docker Compose and Kubernetes files. The rules are in SPECIFICATION.md §8.3 and §8.4.

## Serve a project

```bash
uaps serve --target langgraph --port 8080 --env dev
curl localhost:8080/healthz
curl -X POST localhost:8080/run -d '{"target": "agent:writer", "input": {"papers": [], "topic": "rag"}}'
```

`POST /run` takes `{"target", "input"}` (the target defaults to the manifest's entrypoint) and returns `{"output", "steps", "usage"}`. A service has nobody to ask, so tool approvals are **denied** unless you start it with `--yes`, which approves everything and is only for trusted, internal deployments.

A build folder serves too: `python app.py serve --host 0.0.0.0`, or `docker run -p 8080:8080 <image> serve --host 0.0.0.0`. The generated Dockerfile runs as a non-root user.

## Expose an agent over A2A

```yaml
# agents/writer/agent.yaml
spec:
  a2a:
    expose: true
    skills:
      - { id: summarise, name: Summarise, description: Write a short summary with citations., tags: [writing] }
```

`uaps serve` then publishes:

| Path | What it is |
|---|---|
| `GET /.well-known/agent-card.json` | The card of the entrypoint agent if it is exposed, else the first exposed agent |
| `GET /a2a/writer/.well-known/agent-card.json` | The writer's card |
| `POST /a2a/writer` | JSON-RPC: `SendMessage` (A2A 1.0, header `A2A-Version: 1.0`) and `message/send` (A2A 0.3) |

The card's URL comes from `--public-url`, or `UAPS_PUBLIC_URL`, or the address the server listens on. `uaps a2a card writer --url https://agents.example.com` prints a card without a server, and builds write `agent-cards/<agent>.json` with `${UAPS_PUBLIC_URL}` as the base. A request's `data` part becomes the agent's input (a `text` part for a string), and the reply is a completed task whose artifact holds the agent's output; a failure is a failed task with the error as its status message.

## Call remote agents

Hand off to a remote agent by its card URL, or call it as a workflow step:

```yaml
# an agent
spec:
  handoffs:
    - agent:writer
    - a2a: https://review.example.com/.well-known/agent-card.json

# a workflow step
- id: review
  type: remote-agent
  remoteAgent: { card: "https://review.example.com/.well-known/agent-card.json", skill: review }
  with: { text: "${{ steps.write.output.summary }}" }
```

The client reads the card, speaks A2A 1.0 when the card lists it and 0.3 otherwise, and returns the task's artifact. A handoff becomes a tool `transfer_to_remote_<host>` whose result is the final answer. A network or protocol error fails the step, so `onError: {strategy: retry}` applies. Check that the card URL's host is one you trust: the agent's input is sent there.

## Deployments

```yaml
# deployment/service.yaml
apiVersion: uaps.imbibe.ai/v1alpha1
kind: Deployment
metadata: { name: service }
spec:
  target: langgraph
  environment: dev
  port: 8080
  publicUrl: https://research.example.com
  replicas: 2
  resources: { cpu: 500m, memory: 512Mi }
  kubernetes: { namespace: research }
```

```bash
uaps deploy render service
# wrote build/deploy/service/docker-compose.yaml
# wrote build/deploy/service/kubernetes.yaml
# build: build/langgraph
# secrets to supply: ANTHROPIC_API_KEY, OPENAI_API_KEY
```

The files run `uaps serve` from the target's build folder, with health checks on `/healthz`. The environment's variables are written as values; secrets are only named. Compose passes them through from your shell (`export OPENAI_API_KEY=...; docker compose up --build`), and Kubernetes reads them from a Secret (`<deployment>-secrets` unless `kubernetes.secretName` says otherwise), so create it first:

```bash
kubectl create secret generic service-secrets -n research --from-literal=OPENAI_API_KEY=...
docker build -t research-assistant-langgraph:0.1.0 build/langgraph   # push it to your registry, or set spec.image
kubectl apply -f build/deploy/service/kubernetes.yaml
```

The validator reports a deployment environment the manifest does not define (AS228) and warns about `approvals: approve-all` (AS229).
