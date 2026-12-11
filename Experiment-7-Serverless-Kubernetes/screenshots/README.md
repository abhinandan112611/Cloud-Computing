# Experiment 7 — Screenshots

Each screenshot below is the actual terminal/UI output captured while performing the step on the lab machine. They are numbered in the order the steps were performed. See the main [`README.md`](../README.md) for the full narrative with these images embedded inline.

| # | File | What it shows |
|---|---|---|
| 01 | `01-winver-windows11-and-virtualization-enabled.png` | `winver` dialog confirming Windows 11, 26H2 |
| 02 | `02-wsl-install-ubuntu-already-present.png` | `wsl --install` — Ubuntu distro already present |
| 03 | `03-wsl-list-verbose-ubuntu-v2.png` | `wsl -l -v` — Ubuntu running on WSL version 2 |
| 04 | `04-lsb-release-ubuntu-26-04-lts.png` | `lsb_release -a` — Ubuntu 26.04 LTS |
| 05 | `05-apt-update-output.png` | `sudo apt update` |
| 06 | `06-apt-install-basic-utilities.png` | `sudo apt install curl wget git nano ca-certificates` |
| 07 | `07-docker-not-found-in-ubuntu.png` | Confirming Docker isn't installed in WSL yet |
| 08 | `08-docker-desktop-download-options.png` | Docker Desktop download page (Windows AMD64 chosen) |
| 09 | `09-docker-desktop-install-configuration-wsl2.png` | Installer configuration — Per-user, WSL 2 backend |
| 10 | `10-docker-desktop-welcome-screen.png` | Docker Desktop first-run welcome (skipped sign-in) |
| 11 | `11-docker-desktop-engine-running.png` | Docker Desktop — Engine running |
| 12 | `12-docker-desktop-settings-general.png` | Settings → General |
| 13 | `13-docker-desktop-settings-sidebar.png` | Settings — full sidebar navigation |
| 14 | `14-docker-desktop-vm-resources-page.png` | Settings → VM resources |
| 15 | `15-docker-desktop-wsl-integration-before.png` | WSL integration page, before enabling Ubuntu |
| 16 | `16-docker-desktop-wsl-integration-ubuntu-enabled.png` | WSL integration — Ubuntu toggled on |
| 17 | `17-docker-desktop-wsl-integration-applied.png` | WSL integration applied, Engine running |
| 18 | `18-docker-version-and-hello-world-success.png` | `docker --version` + `docker run hello-world` success |
| 19 | `19-kubectl-install-and-version.png` | kubectl downloaded, installed, verified |
| 20 | `20-kind-install-and-version.png` | Kind downloaded, installed, verified (v0.33.0) |
| 21 | `21-helm-install-and-version.png` | Helm installed via get-helm-3 script, verified (v3.22.2) |
| 22 | `22-kind-create-cluster-serverless-lab.png` | `kind create cluster --name serverless-lab` |
| 23 | `23-cluster-verify-nodes-pods-cluster-info.png` | Cluster verification — nodes Ready, system pods Running |
| 24 | `24-arkade-install-and-faas-cli-download.png` | arkade installed, faas-cli downloaded |
| 25 | `25-faas-cli-moved-to-path-and-version.png` | faas-cli moved to `/usr/local/bin`, version confirmed |
| 26 | `26-arkade-install-openfaas-ce.png` | `arkade install openfaas-ce` — OpenFaaS CE installed |
| 27 | `27-openfaas-pods-container-creating.png` | OpenFaaS pods — still `ContainerCreating` |
| 28 | `28-openfaas-pods-gateway-still-creating.png` | OpenFaaS pods — only `gateway` still pulling |
| 29 | `29-openfaas-pods-all-running.png` | All 5 OpenFaaS pods `Running` |
| 30 | `30-openfaas-gateway-port-forward.png` | `kubectl port-forward svc/gateway 8080:8080` |
| 31 | `31-faas-cli-login-and-empty-function-list.png` | faas-cli login succeeded, empty function list |
| 32 | `32-project-folder-and-python3-http-template.png` | Project folder created, `python3-http` template pulled |
| 33 | `33-faas-cli-new-hello-cloud-function-created.png` | `faas-cli new hello-cloud` — function scaffolded |
| 34 | `34-handler-edit-mistake-merged-content.png` | First `nano` edit mistake — old + new code merged |
| 35 | `35-handler-py-corrected-first-version.png` | `handler.py` corrected (first version) |
| 36 | `36-stack-yaml-function-configuration.png` | `stack.yaml` showing the function + image configuration |
| 37 | `37-docker-login-succeeded.png` | `docker login` succeeded |
| 38 | `38-faas-cli-build-first-attempt.png` | `faas-cli build` — image built |
| 39 | `39-faas-cli-push-first-attempt.png` | `faas-cli push` — image pushed to Docker Hub |
| 40 | `40-faas-cli-deploy-first-attempt-checkpoint5.png` | `faas-cli deploy` — Checkpoint 5: function deployed |
| 41 | `41-invoke-function-empty-body-bug.png` | First invocation — 200 OK but empty body (bug found) |
| 42 | `42-curl-verbose-content-length-zero.png` | `curl -v` showing `Content-Length: 0` |
| 43 | `43-function-logs-showing-0b-responses.png` | Function logs confirming repeated 0B responses |
| 44 | `44-template-index-py-format-response-logic.png` | Template `index.py` — `format_response` logic |
| 45 | `45-template-index-py-format-status-body-logic.png` | Template `index.py` — `format_status_code` / `format_body` logic |
| 46 | `46-handler-py-fixed-statuscode-body.png` | `handler.py` fixed — wrapped with `statusCode` / `body` |
| 47 | `47-rebuild-push-redeploy-after-fix.png` | Rebuild, push, redeploy after the fix |
| 48 | `48-invoke-function-correct-json-response.png` | Correct JSON response received |
| 49 | `49-invoke-function-five-times-success.png` | 5 consecutive successful invocations |
| 50 | `50-function-logs-seven-successful-requests.png` | Function logs — 7 successful 123B responses |
| 51 | `51-scale-deployment-1-to-2-replicas.png` | Scaling the deployment from 1 to 2 replicas |
| 52 | `52-experiment-a-one-replica-20-requests.png` | Experiment A — 1 replica, 20 timed requests |
| 53 | `53-experiment-a-docker-stats-one-replica.png` | Experiment A — `docker stats` (1 replica) |
| 54 | `54-experiment-b-two-replicas-20-requests-and-stats.png` | Experiment B — 2 replicas, 20 timed requests + `docker stats` |
| 55 | `55-cleanup-remove-uninstall-delete-cluster.png` | Cleanup — function removed, OpenFaaS uninstalled, cluster deleted |
