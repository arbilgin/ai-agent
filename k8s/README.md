# Deploying KubeCheck Locally (k3d)

Backend (LangGraph + FastAPI), frontend (Next.js chat UI), and Postgres for durable state running
in a local `k3d` Kubernetes cluster.

---

## Prerequisites

- Docker running locally
- `k3d` and `kubectl`
- A **Google Gemini API key** (`GEMINI_API_KEY`) and/or an **OpenRouter API key** (`OPENROUTER_API_KEY`)

---

## 1. Create the local k3d cluster

`cluster.yaml` creates a 1-server, 2-agent `k3d` cluster named `ai-agent-local` (with `local-path`
default StorageClass and `metrics-server` built in):

```sh
k3d cluster create --config cluster.yaml
kubectl get nodes
kubectl get storageclass
```

To tear down the cluster later:

```sh
k3d cluster delete ai-agent-local
```

---

## 2. Build and import images locally

No remote registry push is required — build locally and import directly into `k3d`:

```sh
docker build -t ai-agent-backend:local agent-backend/
docker build -t ai-agent-frontend:local agent-interface/

k3d image import ai-agent-backend:local ai-agent-frontend:local -c ai-agent-local
```

The frontend needs no build-time config — the browser calls relative `/api/*` paths and a Next.js
Route Handler proxies them server-side, reading `BACKEND_URL` per request.

Whenever you rebuild images after code changes, re-run `k3d image import` and restart the
deployment:

```sh
kubectl -n ai-agent rollout restart deploy/ai-agent-backend deploy/ai-agent-frontend
```

---

## 3. Configure LLM credentials

Create the `ai-agent` namespace and store your API key(s) in the `ai-agent-llm-secrets` Secret
(kept out of git so keys are never committed):

```sh
kubectl create namespace ai-agent --dry-run=client -o yaml | kubectl apply -f -

kubectl -n ai-agent create secret generic ai-agent-llm-secrets \
  --from-literal=GEMINI_API_KEY="your-gemini-api-key" \
  --from-literal=OPENROUTER_API_KEY="your-openrouter-api-key" \
  --dry-run=client -o yaml | kubectl apply -f -
```

You can include one or both keys. Storing both lets you switch between Gemini and OpenRouter (or
mix them across diagnostics vs. remediation) by editing only `k8s/kustomization.yaml`.

### Switching between Gemini and OpenRouter

In `k8s/kustomization.yaml` under `configMapGenerator`:

- **Hybrid (default — cheap/fast Gemini diagnostics + free OpenRouter remediation):**
  ```yaml
  - LLM_PROVIDER=gemini
  - DIAGNOSTICS_PROVIDER=gemini
  - DIAGNOSTICS_MODEL_ID=gemini-3.5-flash-lite
  - REMEDIATION_PROVIDER=openrouter
  - REMEDIATION_MODEL_ID=nvidia/nemotron-3-ultra-550b-a55b:free
  ```
- **Gemini only (faster or stronger reasoning):**
  ```yaml
  - LLM_PROVIDER=gemini
  - DIAGNOSTICS_MODEL_ID=gemini-3.5-flash-lite   # or gemini-3.8-flash
  - REMEDIATION_MODEL_ID=gemini-3.8-flash
  ```
- **OpenRouter only (free):**
  ```yaml
  - LLM_PROVIDER=openrouter
  - DIAGNOSTICS_MODEL_ID=nvidia/nemotron-3-ultra-550b-a55b:free
  - REMEDIATION_MODEL_ID=nvidia/nemotron-3-ultra-550b-a55b:free
  ```

After editing `k8s/kustomization.yaml`, apply and restart the backend so it picks up the new env:

```sh
kubectl apply -k k8s/
kubectl -n ai-agent rollout restart deploy/ai-agent-backend
```

---

## 4. Deploy

```sh
kubectl kustomize k8s/          # render, change nothing
kubectl apply -k k8s/           # create/update everything
kubectl diff -k k8s/            # what would change
kubectl delete -k k8s/          # tear down resources (keeps cluster)
```

Check pods and logs:

```sh
kubectl -n ai-agent get pods
kubectl -n ai-agent logs deploy/ai-agent-backend -f
```

The backend may restart once or twice on a fresh install while Postgres finishes initializing.

---

## 5. Open the UI

Both Services are `ClusterIP`, so forward the frontend port locally:

```sh
kubectl -n ai-agent port-forward svc/ai-agent-frontend 3000:3000
```

Then open <http://localhost:3000>.

For the backend API directly:

```sh
kubectl -n ai-agent port-forward svc/ai-agent-backend 8000:8000
curl -sS http://localhost:8000/healthz
curl -sS http://localhost:8000/readyz
```

**Expose the frontend only, never the backend.** The API has no authentication — anyone who reaches
it can make the agent change your cluster.

---

## What is configurable where

| Where | What |
|---|---|
| `kustomization.yaml` | `LLM_PROVIDER`, optional `DIAGNOSTICS_PROVIDER`/`REMEDIATION_PROVIDER`, model IDs, prices, `REQUIRE_APPROVAL`, image tags, replicas, Postgres passwords |
| `ai-agent-llm-secrets` Secret | `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `OPENAI_API_KEY`, or `LLM_API_KEY` |
| `manifests/configmap.yaml` | Database host/port/name/user, `BACKEND_URL`, CORS, `LOG_LEVEL`, `MAX_REMEDIATION_ATTEMPTS` |

---

## Security boundaries

The agent has broad write access on purpose — it exists to fix real problems. Three things bound it.

**RBAC makes Secrets unreadable.** The core API group is enumerated with `secrets` left out, so no
`get`/`list` verb exists for them. The agent can create or replace a Secret, never read one back.

**Code guards** in `app/tools/guards.py` cover what RBAC cannot express (there is no deny rule):

- It cannot touch its own RBAC — ServiceAccount, ClusterRole/Binding, anything in its own namespace,
  or any binding whose subject is the agent.
- System namespaces (`kube-system`, `kube-public`, `kube-node-lease`, its own) are left alone while
  healthy, and writable once something there is genuinely broken.
- Destructive actions are refused: deleting a standalone Pod, a Bound PersistentVolume or a Node,
  and restarts that cannot help (an `ImagePullBackOff` pod comes back identical).

**Human approval is the real control.** `interrupt_before` in `app/agent/graph.py` stops the graph before
every write until someone approves it. Setting `REQUIRE_APPROVAL: "false"` removes that gate
entirely — an LLM changing your cluster unsupervised. Leave it `"true"` unless you have a reason.
