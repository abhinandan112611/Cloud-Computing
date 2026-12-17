# Key Findings & Empirical Observations

This document synthesizes measured findings across all seven virtualization, containerization, Kubernetes scheduling, and Infrastructure-as-Code (IaC) labs in `k8s-cloud-labs`.

## 1. Bare-Metal vs. Hosted Virtualization (Labs 01–02)
- Under identical guest specifications (`2 vCPU`, `2 GB RAM`, `Ubuntu 24.04`) running `sysbench --cpu-max-prime=20000`, **Proxmox VE (Type-1 KVM)** achieved **`1,716.69 events/sec`** versus **`1,364.78 events/sec`** on **VMware Workstation (Type-2)**.
- Eliminating the intermediate desktop host OS scheduler delivered a **`+25.79%` CPU throughput gain** and a **`20.55%` reduction in average latency**.

## 2. Containerized Microservices Resource Footprint (Lab 03)
- Load-testing three isolated Docker bridge services (`student-service`, `course-service`, `enrollment-service`) from `C=1` to `C=16` concurrent requests (`03-docker-microservices-loadtest/results/resource_analysis.csv`):
  - **Memory efficiency:** Aggregate memory rose modestly from **`90.44 MiB`** (`C=1`) to **`106.72 MiB`** (`C=16`) — only **`+18.0%`** growth for a `16×` increase in concurrency.
  - **Bottleneck localization:** `enrollment-service` accounted for >99% of aggregate CPU (`16.68% → 27.01%`) because it orchestrates cross-service calls to `student-service` and `course-service`.

## 3. Kubernetes Scheduling & Placement Controls (Labs 04–06)
- **DNS Service Discovery & Scaling (Lab 04):** Verified two-tier Flask microservices on a 3-node Kind cluster with `EndpointSlices`, replica scaling, and CPU/memory `requests` & `limits`.
- **Hard Edge vs. Cloud Placement (Lab 05):** Applying `node-type=edge` and `node-type=cloud` labels with `nodeSelector` placed workloads deterministically across workers (`edge-cloud-worker` vs `edge-cloud-worker2`). Removing `node-type=edge` caused replacement pods to stay `Pending` (`FailedScheduling`), proving strict placement enforcement.
- **PriorityClass Preemption & Queue Ordering (Lab 06):**
  - Saturating node memory to `6946Mi (89%)` with priority-`100` pods and submitting a priority-`1000` (`PreemptLowerPriority`) pod triggered immediate eviction of one low-priority pod.
  - Submitting a priority-`1000` pod with `preemptionPolicy: Never` did **not** evict running pods, yet `kube-scheduler` still prioritized it ahead of an 18-second-older priority-`100` pod as soon as `2Gi` of memory became free.

## 4. Declarative Infrastructure as Code (Lab 07)
- Using Terraform with the `kreuzwerker/docker` provider enforced deterministic `init → validate → plan → apply → destroy` lifecycle management across multi-container Nginx (`:8080`) and Python HTTP (`:8081`) stacks with zero manual container drift.
