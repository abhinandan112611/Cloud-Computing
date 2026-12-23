# 📚 Table of Contents

- [Deadline-Aware Scheduler](#-deadline-aware-scheduler)

---

# ⏰ Deadline-Aware Scheduler

A cloud batch-job scheduler that compares eight scheduling algorithms, including the project's own PDRR v2, in a SimPy simulator and in a live Docker Compose system with Redis, a FastAPI backend, three worker containers and a signed-in web dashboard. PDRR v2 plans jobs by earliest deadline and, when not every job can finish on time, sets aside the least important work per second, with results reported honestly over 30 fresh seeds.

➡️ See the project folder: [`Deadline-Aware-Scheduler/`](Deadline-Aware-Scheduler/)
