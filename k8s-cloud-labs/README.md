# Kubernetes, Cloud & Infrastructure Labs

A consolidated repository of cloud computing, virtualization, container orchestration, and Infrastructure-as-Code (IaC) labs—covering hypervisor benchmarking, Docker microservices load testing, Kubernetes scheduling/preemption policies, and Terraform provisioning with captured `kubectl` and benchmark evidence.

![Empirical Cloud and Virtualization Benchmark Highlights](assets/cloud-labs-summary.svg)

---

## Key Findings

| Domain | Lab | Measured / Verified Result | Evidence |
|---|---|---|---|
| **Type-1 vs. Type-2 Hypervisors** | [`01-hypervisor-benchmark-proxmox-vs-vmware`](./01-hypervisor-benchmark-proxmox-vs-vmware) | Proxmox VE (KVM) achieved **`1,716.69 events/s`** vs VMware's **`1,364.78 events/s`** (**`+25.79%`** throughput, **`-20.55%`** avg latency) | `sysbench` 20k primes |
| **Docker Microservices Scaling** | [`03-docker-microservices-loadtest`](./03-docker-microservices-loadtest) | `16×` concurrency (`C=1 → C=16`) grew total memory only **`+18.0%`** (`90.44 → 106.72 MiB`); CPU peaked at `27.01%` in `enrollment-service` | [`resource_analysis.csv`](./03-docker-microservices-loadtest/results/resource_analysis.csv) |
| **Edge vs. Cloud `nodeSelector`** | [`05-k8s-edge-vs-cloud-scheduling`](./05-k8s-edge-vs-cloud-scheduling) | Deterministic placement on labeled Kind workers (`node-type=edge`/`cloud`); removing label blocks rescheduling (`Pending`) | [`05-node-selector-strict-test.txt`](./05-k8s-edge-vs-cloud-scheduling/results/05-node-selector-strict-test.txt) |
| **K8s Priority Preemption** | [`06-k8s-priority-pod-preemption`](./06-k8s-priority-pod-preemption) | At `89%` memory (`6946Mi`), priority `1000` evicted priority `100`; `preemptionPolicy: Never` avoided eviction while still jumping queue ahead of older priority `100` pod | [`observations.md`](./06-k8s-priority-pod-preemption/results/observations.md) |
| **Terraform Docker IaC** | [`07-terraform-docker-iac`](./07-terraform-docker-iac) | End-to-end declarative `plan`/`apply`/`destroy` lifecycle across Nginx (`:8080`) & Python (`:8081`) containers | [`05-verify-containers-and-http.txt`](./07-terraform-docker-iac/results/05-verify-containers-and-http.txt) |

Read the complete cross-lab analysis in [`docs/KEY_FINDINGS.md`](docs/KEY_FINDINGS.md).

---

## Modules

| # | Directory | Focus | Key Highlights |
|---|---|---|---|
| 01 | [`01-hypervisor-benchmark-proxmox-vs-vmware`](./01-hypervisor-benchmark-proxmox-vs-vmware) | Type-1 vs. Type-2 Hypervisor CPU Study | Empirical CPU performance comparison between bare-metal Proxmox VE (KVM) and hosted VMware Workstation on identical Ubuntu VMs. |
| 02 | [`02-hypervisor-throughput-latency`](./02-hypervisor-throughput-latency) | Virtualization Throughput & Latency | Follow-up evaluation of computational throughput and scheduling latency across Type-1 and Type-2 hypervisors. |
| 03 | [`03-docker-microservices-loadtest`](./03-docker-microservices-loadtest) | Containerized Microservices Load Testing | 3 containerized REST microservices on a user-defined Docker bridge network load-tested at 1–16 concurrent workloads. |
| 04 | [`04-k8s-flask-microservices`](./04-k8s-flask-microservices) | Two-Tier Kubernetes Microservices | Containerized Python Flask frontend + catalog API deployed on a 3-node Kind cluster with DNS service discovery, replica scaling, and resource limits. |
| 05 | [`05-k8s-edge-vs-cloud-scheduling`](./05-k8s-edge-vs-cloud-scheduling) | Edge vs. Cloud Pod Placement | 3-node Kind cluster using `node-type=edge` / `node-type=cloud` labels and `nodeSelector` to enforce scheduling and cross-node Service discovery. |
| 06 | [`06-k8s-priority-pod-preemption`](./06-k8s-priority-pod-preemption) | Kubernetes PriorityClass & Preemption | Demonstrates `kube-scheduler` pod prioritization and preemption behavior under cluster resource contention. |
| 07 | [`07-terraform-docker-iac`](./07-terraform-docker-iac) | Terraform Infrastructure as Code | Provisioning and managing multiple independent Docker containers (Nginx & Python HTTP) using Terraform and the `kreuzwerker/docker` provider. |

## Regenerating the Summary Chart

```bash
python scripts/build_summary_chart.py
```

## Core Technologies
`Kubernetes (Kind)` · `Docker` · `Terraform (HCL)` · `Python (Flask)` · `Proxmox VE` · `Linux`
