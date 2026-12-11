# Experiment 7 — Deploy and Evaluate Serverless Framework on Kubernetes

**Cloud Computing Lab**

**Starting point:** A Windows 11 laptop with internet access and no development tools installed.
**Target:** A Python serverless function deployed and invoked using **OpenFaaS** on a local **Kubernetes** cluster (Kind), then scaled and benchmarked.

This folder documents the full, real run of the experiment — including the two real bugs that came up (a `nano` editing mistake and an empty-response issue caused by the OpenFaaS Python template's expected return format) and exactly how they were diagnosed and fixed. Every step below is backed by an actual terminal/UI screenshot taken during the run; see [`screenshots/`](screenshots) for the full set and [`screenshots/README.md`](screenshots/README.md) for a flat index.

## Tech stack

Windows 11 · WSL2 · Ubuntu 26.04 · Docker Desktop (WSL2 backend) · kubectl · Kind · Helm · OpenFaaS CE · arkade · faas-cli · Python 3 (`python3-http` template) · Docker Hub

## Table of contents

- [Part 1 — System requirements check](#part-1--system-requirements-check)
- [Part 2 — Install all required tools](#part-2--install-all-required-tools)
- [Part 3 — Create the Kubernetes cluster](#part-3--create-the-kubernetes-cluster)
- [Part 4 — Install OpenFaaS](#part-4--install-openfaas)
- [Part 5 — Create the serverless Python function](#part-5--create-the-serverless-python-function)
- [Part 6 — Build and deploy the function](#part-6--build-and-deploy-the-function)
- [Part 7 — Invoke and test the function (and fix a real bug)](#part-7--invoke-and-test-the-function-and-fix-a-real-bug)
- [Part 8 — Scale the serverless function](#part-8--scale-the-serverless-function)
- [Part 9 — Performance evaluation](#part-9--performance-evaluation)
- [Part 10 — Observation tables](#part-10--observation-tables)
- [Part 11 — Cleanup](#part-11--cleanup)
- [Lessons learned / troubleshooting notes](#lessons-learned--troubleshooting-notes)

---

## Part 1 — System requirements check

| Component | Recommended | Actual |
|---|---|---|
| OS | Windows 10 22H2 / Windows 11 | **Windows 11 Home**, version 26H2 (Build 26300.10248) |
| RAM | 16 GB recommended | 8 GB (lab note: OpenFaaS can be less reliable on 8 GB, but it worked) |
| Virtualization | Enabled in BIOS | **Enabled** |

`winver` confirmed the Windows version, and Task Manager → Performance → CPU confirmed virtualization was enabled:

![winver and virtualization](screenshots/01-winver-windows11-and-virtualization-enabled.png)

---

## Part 2 — Install all required tools

### Step 1–3: WSL2 and Ubuntu

Ubuntu/WSL2 was already present on the machine from a previous setup, so `wsl --install` reported it already existed. Verified it was on WSL version 2 and running Ubuntu 26.04 LTS.

```powershell
wsl --install
wsl -l -v
```
![wsl install](screenshots/02-wsl-install-ubuntu-already-present.png)
![wsl -l -v](screenshots/03-wsl-list-verbose-ubuntu-v2.png)

```bash
lsb_release -a
```
![lsb_release](screenshots/04-lsb-release-ubuntu-26-04-lts.png)

Updated Ubuntu and installed basic utilities:

```bash
sudo apt update
sudo apt install -y curl wget git nano ca-certificates
```
![apt update](screenshots/05-apt-update-output.png)
![apt install](screenshots/06-apt-install-basic-utilities.png)

### Step 4: Docker Desktop

Docker wasn't available inside Ubuntu yet — expected, since Kind needs **Docker Desktop for Windows** (not the Linux `docker.io` package), so it can integrate with WSL2:

```bash
docker --version
```
![docker not found](screenshots/07-docker-not-found-in-ubuntu.png)

Downloaded Docker Desktop for Windows (AMD64 build), installed it with **Per-user installation** and the **WSL 2** backend:

![download options](screenshots/08-docker-desktop-download-options.png)
![configuration dialog](screenshots/09-docker-desktop-install-configuration-wsl2.png)
![welcome screen](screenshots/10-docker-desktop-welcome-screen.png)
![engine running](screenshots/11-docker-desktop-engine-running.png)

Enabled WSL integration for Ubuntu under **Settings → Resources → WSL integration**:

![settings general](screenshots/12-docker-desktop-settings-general.png)
![settings sidebar](screenshots/13-docker-desktop-settings-sidebar.png)
![vm resources page](screenshots/14-docker-desktop-vm-resources-page.png)
![wsl integration before](screenshots/15-docker-desktop-wsl-integration-before.png)
![wsl integration ubuntu enabled](screenshots/16-docker-desktop-wsl-integration-ubuntu-enabled.png)
![wsl integration applied](screenshots/17-docker-desktop-wsl-integration-applied.png)

Verified from inside Ubuntu:

```bash
docker --version
docker run hello-world
```
![docker version and hello world](screenshots/18-docker-version-and-hello-world-success.png)

**Checkpoint 1: Ubuntu and Docker ready ✅**

### Step 5–7: kubectl, Kind, Helm

```bash
curl -LO "https://dl.k8s.io/release/$(curl -L -s https://dl.k8s.io/release/stable.txt)/bin/linux/amd64/kubectl"
sudo install -o root -g root -m 0755 kubectl /usr/local/bin/kubectl
kubectl version --client
```
![kubectl install](screenshots/19-kubectl-install-and-version.png)

```bash
curl -Lo ./kind https://kind.sigs.k8s.io/dl/v0.33.0/kind-linux-amd64
chmod +x ./kind
sudo mv ./kind /usr/local/bin/kind
kind version
```
![kind install](screenshots/20-kind-install-and-version.png)

```bash
curl -fsSL -o get_helm.sh https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3
chmod 700 get_helm.sh
./get_helm.sh
helm version
```
![helm install](screenshots/21-helm-install-and-version.png)

**Checkpoint 2: All basic tools installed ✅** — Docker 29.10.1, kubectl v1.37.4, Kind v0.33.0, Helm v3.22.2

---

## Part 3 — Create the Kubernetes cluster

```bash
kind create cluster --name serverless-lab --image kindest/node:v1.35.0
```
![kind create cluster](screenshots/22-kind-create-cluster-serverless-lab.png)

```bash
kind get clusters
kubectl get nodes
kubectl get pods -A
kubectl cluster-info
```
![cluster verify](screenshots/23-cluster-verify-nodes-pods-cluster-info.png)

Node `serverless-lab-control-plane` was `Ready`, all system pods `Running`.

**Checkpoint 3: Kubernetes cluster ready ✅**

---

## Part 4 — Install OpenFaaS

> **Licensing note:** OpenFaaS Community Edition is documented for personal use, with a 60-day limit for commercial use per organisation. For institutional/classroom reuse, the applicable license should be confirmed with OpenFaaS.

### Step 11: Install arkade and faas-cli

```bash
curl -sSL https://get.arkade.dev | sudo -E sh
arkade get faas-cli
sudo mv ~/.arkade/bin/faas-cli /usr/local/bin/
faas-cli version
```
![arkade install](screenshots/24-arkade-install-and-faas-cli-download.png)
![faas-cli moved](screenshots/25-faas-cli-moved-to-path-and-version.png)

### Step 12: Install OpenFaaS

```bash
arkade install openfaas-ce
```
![openfaas ce installed](screenshots/26-arkade-install-openfaas-ce.png)

### Step 13: Verify OpenFaaS pods

```bash
kubectl get pods -n openfaas
```
Pods took about a minute to finish pulling images:

![pods creating](screenshots/27-openfaas-pods-container-creating.png)
![gateway still creating](screenshots/28-openfaas-pods-gateway-still-creating.png)
![all pods running](screenshots/29-openfaas-pods-all-running.png)

### Step 14: Access the gateway and log in

```bash
kubectl port-forward -n openfaas svc/gateway 8080:8080
```
![port forward](screenshots/30-openfaas-gateway-port-forward.png)

In another terminal tab:

```bash
export OPENFAAS_URL=http://127.0.0.1:8080
PASSWORD=$(kubectl get secret -n openfaas basic-auth -o jsonpath="{.data.basic-auth-password}" | base64 --decode)
echo -n "$PASSWORD" | faas-cli login --gateway "$OPENFAAS_URL" --username admin --password-stdin
faas-cli list
```
![login and empty list](screenshots/31-faas-cli-login-and-empty-function-list.png)

**Checkpoint 4: OpenFaaS ready ✅**

---

## Part 5 — Create the serverless Python function

### Step 15–17: Project folder and template

```bash
mkdir -p ~/serverless-experiment
cd ~/serverless-experiment
faas-cli template store pull python3-http
faas-cli new --list
```
![project folder and template](screenshots/32-project-folder-and-python3-http-template.png)

### Step 18: Scaffold the function

```bash
faas-cli new --lang python3-http hello-cloud --prefix abhi112611
ls
```
![function created](screenshots/33-faas-cli-new-hello-cloud-function-created.png)

### Step 19: Write the handler (first attempt — and a real mistake)

The first `nano` edit didn't clear the template's default content before typing the new code, so the file ended up with both the old and new `handle()` functions merged together:

![handler mistake](screenshots/34-handler-edit-mistake-merged-content.png)

Fixed by overwriting the file cleanly with a heredoc instead of `nano`:

```bash
cat > hello-cloud/handler.py << 'EOF'
def handle(event, context):
    return {
        "message": "Hello from Serverless Computing!",
        "platform": "OpenFaaS",
        "orchestration": "Kubernetes",
        "function": "hello-cloud"
    }
EOF
```
![handler corrected first version](screenshots/35-handler-py-corrected-first-version.png)

> Note: this faas-cli version names the stack file `stack.yaml`, not `hello-cloud.yml` as in older OpenFaaS documentation.

```bash
cat stack.yaml
```
![stack.yaml](screenshots/36-stack-yaml-function-configuration.png)

---

## Part 6 — Build and deploy the function

### Step 21: Docker Hub login

```bash
docker login
```
![docker login](screenshots/37-docker-login-succeeded.png)

### Step 22–24: Build, push, deploy (first attempt)

```bash
faas-cli build -f stack.yaml
```
![build first attempt](screenshots/38-faas-cli-build-first-attempt.png)

```bash
faas-cli push -f stack.yaml
```
![push first attempt](screenshots/39-faas-cli-push-first-attempt.png)

```bash
faas-cli deploy -f stack.yaml
faas-cli list
kubectl get pods -n openfaas-fn
kubectl get deployments -n openfaas-fn
```
![deploy first attempt](screenshots/40-faas-cli-deploy-first-attempt-checkpoint5.png)

**Checkpoint 5: Serverless function deployed ✅** (pod `Running` 1/1)

---

## Part 7 — Invoke and test the function (and fix a real bug)

### Step 26: First invocation — an empty response

```bash
PASSWORD=$(kubectl get secret -n openfaas basic-auth -o jsonpath="{.data.basic-auth-password}" | base64 --decode)
curl -u "admin:$PASSWORD" http://127.0.0.1:8080/function/hello-cloud
```
Got **HTTP 200 OK but an empty body**:

![empty body bug](screenshots/41-invoke-function-empty-body-bug.png)

Investigated with `curl -v` — confirmed `Content-Length: 0`:

```bash
curl -v -u "admin:$PASSWORD" http://127.0.0.1:8080/function/hello-cloud
```
![curl verbose content length 0](screenshots/42-curl-verbose-content-length-zero.png)

Checked the function logs — no errors, just repeated `200 OK — ContentLength: 0B`:

```bash
kubectl logs deployment/hello-cloud -n openfaas-fn
```
![logs 0b](screenshots/43-function-logs-showing-0b-responses.png)

### Root cause

Inspected the `python3-http` template's `index.py` to see how it turns the handler's return value into an HTTP response:

```bash
cat template/python3-http/index.py
head -40 template/python3-http/index.py
```
![format_response logic](screenshots/44-template-index-py-format-response-logic.png)
![format_status_code and format_body logic](screenshots/45-template-index-py-format-status-body-logic.png)

This template version's `format_body()` only returns content if the handler's returned dict has a **`body`** key — otherwise it returns an empty string, regardless of what other keys are present. The handler was returning a flat dict (`message`, `platform`, …) with no `body` key, so the response body was always empty.

### Fix

```bash
cat > hello-cloud/handler.py << 'EOF'
def handle(event, context):
    return {
        "statusCode": 200,
        "body": {
            "message": "Hello from Serverless Computing!",
            "platform": "OpenFaaS",
            "orchestration": "Kubernetes",
            "function": "hello-cloud"
        }
    }
EOF
```
![handler fixed](screenshots/46-handler-py-fixed-statuscode-body.png)

Rebuilt, pushed, and redeployed:

```bash
faas-cli build -f stack.yaml
faas-cli push -f stack.yaml
faas-cli deploy -f stack.yaml
```
![rebuild push redeploy](screenshots/47-rebuild-push-redeploy-after-fix.png)

### Step 26 (retry): Correct invocation

```bash
curl -u "admin:$PASSWORD" http://127.0.0.1:8080/function/hello-cloud
```
```json
{"function":"hello-cloud","message":"Hello from Serverless Computing!","orchestration":"Kubernetes","platform":"OpenFaaS"}
```
![correct json response](screenshots/48-invoke-function-correct-json-response.png)

### Step 27: Invoke multiple times

```bash
for i in {1..5}
do
  curl -s -u "admin:$PASSWORD" http://127.0.0.1:8080/function/hello-cloud
  echo
done
```
![invoke 5 times](screenshots/49-invoke-function-five-times-success.png)

### Step 28: Check function logs

```bash
kubectl logs deployment/hello-cloud -n openfaas-fn
```
![logs success](screenshots/50-function-logs-seven-successful-requests.png)

All 7 cumulative requests returned `200 OK` with `ContentLength: 123B`.

---

## Part 8 — Scale the serverless function

```bash
kubectl get deployments -n openfaas-fn        # Step 29: initial replicas
kubectl scale deployment hello-cloud --replicas=2 -n openfaas-fn   # Step 30
kubectl get pods -n openfaas-fn               # Step 31: verify scaling
kubectl get deployments -n openfaas-fn
```
![scale 1 to 2](screenshots/51-scale-deployment-1-to-2-replicas.png)

Scaled from **1 → 2** replicas; both pods `Running`, deployment `2/2`.

> This is manual replica scaling, not automatic autoscaling.

---

## Part 9 — Performance evaluation

### Experiment A: 1 replica

```bash
kubectl scale deployment hello-cloud --replicas=1 -n openfaas-fn
sleep 5
curl -s -u "admin:$PASSWORD" http://127.0.0.1:8080/function/hello-cloud -o /dev/null   # warm-up
for i in {1..20}
do
  curl -s -u "admin:$PASSWORD" -o /dev/null -w "Request $i: %{time_total} seconds\n" http://127.0.0.1:8080/function/hello-cloud
done
```
![experiment a timings](screenshots/52-experiment-a-one-replica-20-requests.png)

```bash
kubectl top pods -n openfaas-fn     # Metrics API not available (no metrics-server in Kind by default)
docker stats --no-stream            # used as fallback
```
![experiment a docker stats](screenshots/53-experiment-a-docker-stats-one-replica.png)

### Experiment B: 2 replicas

```bash
kubectl scale deployment hello-cloud --replicas=2 -n openfaas-fn
sleep 8
kubectl get pods -n openfaas-fn
curl -s -u "admin:$PASSWORD" http://127.0.0.1:8080/function/hello-cloud -o /dev/null   # warm-up
for i in {1..20}
do
  curl -s -u "admin:$PASSWORD" -o /dev/null -w "Request $i: %{time_total} seconds\n" http://127.0.0.1:8080/function/hello-cloud
done
docker stats --no-stream
```
![experiment b timings and stats](screenshots/54-experiment-b-two-replicas-20-requests-and-stats.png)

> **Note:** these are sequential requests, so this doesn't prove throughput scaling — it mainly shows both replicas each handle individual requests fine. A concurrent-load test would be needed to properly evaluate load distribution and throughput.

---

## Part 10 — Observation tables

### Table 1: Deployment observations

| Parameter | Observation |
|---|---|
| Kubernetes cluster | serverless-lab |
| Node status | Ready |
| Framework | OpenFaaS (CE) |
| Function | hello-cloud |
| Programming language | Python |
| Initial replicas | 1 |
| Scaled replicas | 2 |
| Function status | Running |

### Table 2: Performance observations

| Measurement | One replica | Two replicas |
|---|---|---|
| Number of requests | 20 | 20 |
| Average response time | 0.0139 s | 0.0110 s |
| Minimum response time | 0.0098 s | 0.0095 s |
| Maximum response time | 0.0507 s | 0.0184 s |
| CPU usage (`docker stats`, node) | 21.15% | 27.42% |
| Memory usage (`docker stats`, node) | 935.6 MiB (26.04%) | 970.8 MiB (27.02%) |

> CPU/memory figures are for the whole Kind node container (via `docker stats`), since `metrics-server` is not installed in this Kind cluster by default — not per-pod figures.

---

## Part 11 — Cleanup

```bash
faas-cli remove hello-cloud
helm uninstall openfaas -n openfaas
kubectl delete namespace openfaas openfaas-fn
kind delete cluster --name serverless-lab
```
![cleanup](screenshots/55-cleanup-remove-uninstall-delete-cluster.png)

All resources removed: function undeployed, OpenFaaS uninstalled, both namespaces deleted, and the Kind cluster destroyed.

---

## Lessons learned / troubleshooting notes

1. **`nano` doesn't clear existing file content by default.** When editing a template-generated file, select-all-and-delete (or just overwrite with `cat > file << 'EOF' ... EOF`) before typing new content, otherwise old and new code merge.
2. **faas-cli version matters for the stack file name.** Newer faas-cli writes `stack.yaml`; older OpenFaaS docs refer to `<function>.yml`.
3. **The `python3-http` template expects a specific return shape.** The handler must return `{"statusCode": ..., "body": ...}` — a flat dict without a `body` key silently produces an empty (but still `200 OK`) response. Always check the template's `index.py` (`format_status_code` / `format_body`) if the response looks wrong but no error is logged.
4. **`kubectl top` needs `metrics-server`,** which Kind doesn't install by default. `docker stats --no-stream` is a reasonable fallback for resource usage on a single-node Kind cluster, though it reports node-level, not per-pod, usage.
5. **Sequential load testing doesn't demonstrate concurrency benefits.** Scaling replicas helps with concurrent load, not necessarily sequential single-client request latency — a proper throughput test needs concurrent requests (e.g. `hey`, `ab`, or `wrk`).

## Source files

- [`source/handler.py`](source/handler.py) — the final, working function handler
- [`source/stack.yaml`](source/stack.yaml) — the OpenFaaS function stack definition

## Final result

The OpenFaaS serverless framework was deployed on Kubernetes (via Kind). A Python-based serverless function (`hello-cloud`) was created, packaged into a Docker image, pushed to Docker Hub, and deployed successfully. The function was invoked through HTTP requests (after diagnosing and fixing a template-related empty-response bug), manually scaled from 1 to 2 replicas using Kubernetes, and evaluated based on response time and resource utilization.
