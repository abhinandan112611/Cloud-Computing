# Deadline-Aware Scheduling for Cloud Batch Jobs

Cloud computing lab project. It compares scheduling algorithms on identical workloads.
The project's own algorithm is **Priority-Deadline Round Robin (PDRR)**, now in a second version, **PDRR v2**.
There are three parts:

1. **Simulator** (SimPy): seeded workloads, 8 algorithms, several experiments, and results as CSV and PNG in `results/`.
2. **Live system** (Docker Compose): Redis, a FastAPI backend, one scheduler and three
   worker containers that do real CPU work, pause and resume.
3. **Web interface** at **http://localhost:8000**: sign in, watch the real scheduler order and why each
   job is where it is, submit jobs, browse jobs and compare the final simulator results.

All three use **the same scheduling code** (`scheduler_core/`). The browser never decides anything;
every order and explanation comes from the backend.

### Screenshots

**Dashboard**: the real scheduler order on the left, the selected job and why it is there in the middle,
controls on the right, then the workers and a timeline.

![Dashboard](screenshots/desktop-4-dashboard.png)

**Compare algorithms**: the final simulator results, including the paired comparison of PDRR v2
against EDF with late-job handling.

![Compare algorithms](screenshots/desktop-7-compare.png)

**Phone layout** and **sign-in protection** (CAPTCHA after repeated failures):

<img src="screenshots/phone-4b-dashboard-top.png" alt="Dashboard on a phone" width="300"> <img src="screenshots/phone-3-login-captcha.png" alt="Sign-in with CAPTCHA on a phone" width="300">

All page screenshots at 1440 px and 390 px are in [`screenshots/`](screenshots/).

---

## 1. Algorithms

| Name (id) | Rule | Preemptive |
|---|---|---|
| FCFS (`fcfs`) | by arrival time | no |
| SJF (`sjf`) | shortest **estimated** runtime first | no |
| Round Robin (`rr`) | one time slice each, in turn | yes |
| Priority RR (`prr`) | highest priority level first, round robin within a level | yes |
| EDF (`edf`) | earliest deadline first, re-checked every slice | yes |
| EDF + late handling (`edf_late`), **extra comparison** | EDF, but jobs that can no longer finish on time are set aside | yes |
| PDRR v1 (`pdrr`) | score = α·urgency + (1−α)·priority/5, late jobs last (kept unchanged with its results) | yes |
| **PDRR v2 (`pdrr2`), ours, live default** | plan by deadline, give way by priority per second of work (below) | yes |

### PDRR v2, at every scheduling decision (estimates only, nothing remembered)

1. **Late group**: a job is late if its deadline has passed or its estimated remaining work exceeds its time left.
2. **Earliest-deadline order** of the other jobs. Ties: the job the deciding worker is already running
   (avoids a pointless switch), then the least recently run.
3. **Planned schedule across all workers** (list scheduling): busy workers become free at their
   running job's estimated end; switching to a different job adds the switch cost.
4. **When a planned job would miss**, remove the job with the lowest **priority ÷ estimated remaining
   work** (the running job included) and plan again. Repeat until every planned job finishes on time.
5. **Run order** = planned jobs (deadline order) → set-aside jobs (highest priority first) → late jobs.

When there is enough time for everything, v2 is exactly EDF (a unit test checks this).
Every algorithm also explains its decision in plain words (`explain()`), which the dashboard shows
under "Why is this job here?".

Rules every algorithm follows:
* An algorithm only sees `estimated_runtime`. A unit test makes reading `actual_runtime` raise an error to prove this.
* With several workers, each free worker gets the next best waiting job; a job can never be on two workers at once.
* Tie-breaks are deterministic.

### How v2 was developed and frozen
v2 was developed on **development seeds 1–20 only** (`python -m sim.dev_v2`), with every change and its
numbers recorded in [`docs/PDRR_V2_DEVLOG.md`](docs/PDRR_V2_DEVLOG.md) (one bug fix kept; one safety-margin
trial rejected because it was worse). The code was then **frozen**: `scheduler_core/freeze.py` holds the
SHA-256 of the v2 source, a unit test checks it, and `sim.experiments` refuses to run if it does not match.
The final results were produced once on **fresh seeds 1001–1030** and v2 was not changed afterwards
(output in `docs/final_run_log.txt`).

---

## 2. Architecture

```
                    scheduler_core/   (shared by everything below)
                    ├─ job.py         Job record
                    ├─ algorithms.py  Scheduler interface: order / pick / explain(jobs, now, context)
                    ├─ freeze.py      fingerprint of the frozen v2 code
                    └─ metrics.py     miss rate, weighted miss rate, tardiness, ...
                         ▲                                ▲
          ┌──────────────┘                                └───────────────┐
   PART 1: SIMULATOR                                       PART 2: LIVE SYSTEM (Docker Compose)
   sim/workload.py     seeded jobs                          ┌──────────────┐  HTTP  ┌─────────┐
   sim/simulator.py    SimPy: arrivals + N worker           │ api (FastAPI)│◄──────►│ browser │
                       processes, time slices,              │ + web pages  │        └─────────┘
                       switch cost                          │ + sign-in    │ 127.0.0.1:8000 only
   sim/experiments.py  all experiments → results/           └──┬────────┬──┘
   sim/dev_v2.py       development seeds only                  │        │ SQLite users (Docker volume)
                                                        ┌──────▼──────┐
                                                        │   Redis     │ jobs, config, workers, timeline
                                                        └──▲───────▲──┘
                                                 every 0.1 s│       │progress every 0.1 s
                                                 ┌──────────┴┐  ┌───┴───────────────────┐
                                                 │ scheduler │  │ worker1/2/3           │
                                                 └───────────┘  │ SHA-256 CPU work      │
                                                                └───────────────────────┘
```

* **Scheduler** (`live/scheduler_service.py`): every 0.1 s it reads all jobs *without* the actual runtime.
  For each idle worker in turn it builds the context (busy workers' estimated free times, the job this
  worker last ran), calls the shared `explain()`, assigns the top job with an atomic Lua script, and stores the reason.
* **Worker** (`live/worker.py`): real CPU work in 0.1 s steps, progress saved after each step under an
  ownership check, so a "zombie" worker can never add work to a job that has moved. Each slice is recorded for the timeline.
* **Failure handling**: a worker without a heartbeat for 3 s is marked dead and its job goes back to the
  queue, resuming on another worker from its last saved progress.
* **Priority and config changes** apply at the very next decision.

---

## 3. Setup from a fresh clone

Needs Python 3.12 and Docker Desktop (with Docker Compose). Windows PowerShell:

```powershell
git clone https://github.com/abhinandan112611/Cloud-Computing.git
cd Cloud-Computing\Deadline-Aware-Scheduler
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python -m playwright install msedge    # optional: only for the browser test and screenshots
```

**Create `.env` (required before starting Docker).** Either generate it, which writes a random `SECRET_KEY`:

```powershell
.\.venv\Scripts\python scripts\make_env.py
```

or copy the example and replace `SECRET_KEY` with your own random value of at least 32 characters:

```powershell
Copy-Item .env.example .env
notepad .env
```

macOS / Linux: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/python scripts/make_env.py`
(or `cp .env.example .env` and edit it).

`.env` holds the secret and the sign-in protection settings. It is ignored by Git and Docker and must never
be committed. There is **no default account**: create one on the register page.

| Setting in `.env` | Default | Meaning |
|---|---|---|
| `SECRET_KEY` | generated | signs session tokens and CAPTCHA answers (≥ 32 characters, required) |
| `DELAY_AFTER_FAILURES` | 2 | failed sign-ins before waiting starts (1 s, 2 s, 4 s … up to 30 s) |
| `CAPTCHA_AFTER_FAILURES` | 3 | failed sign-ins before an image CAPTCHA is required |
| `LOCKOUT_AFTER_FAILURES` | 5 | failed sign-ins before the username is locked |
| `LOCKOUT_SECONDS` | 120 | lock length |
| `SESSION_IDLE_MINUTES` | 30 | session ends after this long without activity |
| `COOKIE_SECURE` | 0 | set to 1 when served over HTTPS |

## 4. Run commands

| What | Command |
|---|---|
| **Start everything** | `docker compose up -d --build` |
| **Open** | **http://localhost:8000** |
| **Stop** (users are kept) | `docker compose down` |
| Stop and delete all user accounts | `docker compose down -v` |
| Container status / logs | `docker compose ps` / `docker compose logs -f api scheduler` |
| All tests | `.\.venv\Scripts\python -m pytest tests -v` |
| Final experiments (≈ 2.5 min, seeds 1001–1030) | `.\.venv\Scripts\python -m sim.experiments` |
| Development evaluation of v2 (seeds 1–20) | `.\.venv\Scripts\python -m sim.dev_v2` |
| Screenshots of every page (1440 px and 390 px) | `.\.venv\Scripts\python scripts\screenshots.py` |

Run these from the `Deadline-Aware-Scheduler` folder. The live end-to-end and browser tests are skipped
automatically when the live system is not running, so `pytest` works on a fresh clone without Docker.
The browser test and screenshots use Microsoft Edge through Playwright.

---

## 5. Using the web interface (≈ 3 minutes)

1. Open **http://localhost:8000**. You get the sign-in page; choose **Create an account**
   (username, email, password of at least 8 characters), then sign in.
2. **Dashboard**: the figures at the top show waiting, running, completed, missed and busy workers.
   Press **Load demo workload**: 24 jobs arrive over about 100 seconds.
3. The left column is the **real scheduler order**: Running now, Next in line, Arriving later, Finished.
   Select a job to see its details and **Why is this job here?** in the middle.
4. On the right, change the selected job's **priority** and watch the order change within a second;
   **Cancel job** asks for confirmation.
5. **Algorithm**: switch to another algorithm (for example EDF + late handling) and press **Use this algorithm**.
   Time slice and urgency weight are under **Scheduler settings**.
6. Below: three **worker panels** and a **timeline** of which job ran where over the last 3 minutes.
7. Kill a worker: `docker compose pause worker1`. After about 3 s its panel says **Not responding** and
   its job continues on another worker. `docker compose unpause worker1` brings it back.
8. **Submit a job**: name, estimated runtime, priority (1 Lowest – 5 Highest) and deadline. It warns when
   the deadline is shorter than the runtime.
9. **Jobs**: searchable table of every job and whether it met its deadline.
10. **Compare algorithms**: the final simulator results with bars, a full table, the paired comparison
    of v2 against EDF + late handling, and sentences explaining each.
11. **Reset demo** clears jobs (accounts are never touched). **Log out** ends the session on the server.

### Sign-in security
* Passwords are stored with **bcrypt** in SQLite on the Docker volume `userdata`.
* Protection is **per username, not per IP address**: after 2 failures each attempt must wait
  (1, 2, 4 … s, shown as a live countdown), after 3 an image CAPTCHA is required, after 5 the username is locked
  for 2 minutes. Unknown usernames get the same answers and timing as real ones.
* Session cookie: random token, **HttpOnly, SameSite=Strict**, stored hashed on the server, ends after
  30 minutes without activity (the dashboard's automatic refresh does not count as activity).
* Every page and API call needs a signed-in session, checked on the server, except sign-in, register,
  CAPTCHA, health and static files. Unauthenticated API calls get 401; pages redirect to sign-in.
* All user text is inserted into pages as text, never as HTML. Ports are published on 127.0.0.1 only.
* If the backend cannot be reached, the sign-in page shows **Server not available** with **Try again**.

---

## 6. API reference

All endpoints are under `/api` and need a signed-in session cookie unless marked public. The pages use
them; `/docs` is available only when signed in and is not linked from the interface.

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` (public) | Redis reachable |
| POST | `/api/auth/register` (public) | `{username, email, password}` |
| POST | `/api/auth/login` (public) | `{username, password, captcha_id?, captcha_answer?}` → sets the session cookie |
| GET | `/api/auth/captcha` (public) | new CAPTCHA image (PNG as data URL) and id |
| POST | `/api/auth/logout` | ends the session on the server |
| GET | `/api/auth/me` | current username |
| GET | `/api/dashboard` | summary, scheduler order, job cards with reasons, workers, timeline |
| GET / POST | `/api/jobs` | list / submit `{name, estimated_runtime, priority 1-5, deadline_in}` |
| GET | `/api/jobs/{id}` | one job |
| PATCH | `/api/jobs/{id}/priority` | `{priority}` |
| POST | `/api/jobs/{id}/cancel` | cancel |
| GET | `/api/queue`, `/api/workers`, `/api/metrics` | queue order, worker status, live metrics |
| GET / PUT | `/api/config` | `{algorithm?, alpha? 0-1, time_slice? 0.5-30}` |
| GET | `/api/algorithms` | ids, labels and descriptions |
| POST | `/api/demo/load`, `/api/demo/reset` | load the 24-job demo / clear all jobs (users are kept) |
| GET | `/api/results` | final simulator results (`results/web_results.json`) |

---

## 7. Experiments

Setting: 4 workers, 150 jobs per run, actual runtime ~ U(1, 15), priority uniform 1–5, Poisson arrivals.
Demand: light 0.5, heavy 0.9, overloaded 1.2. Deadline = arrival + runtime × slack, slack ~ U(1.2, 2.5)
(tight) or U(2.5, 6) (loose). Time slice 1, switch cost 0.1, α = 0.7 for v1. **30 fresh seeds (1001–1030)
per setting**; every algorithm gets the identical job list per seed. Mean ± 95 % CI (Student t).

Main measure: **priority-weighted miss rate** (WMR, a missed priority-5 job counts five times a priority-1 job).
Second measure: **miss rate** (MR).

| Experiment | Files |
|---|---|
| Demand × deadlines, all algorithms | `summary_main.csv`, `main_<metric>.png` |
| Paired v2 − EDF + late handling (and v2 − v1) | `summary_paired.csv`, `paired_v2_vs_edf_late.png` |
| α sweep for v1 (v2 shown as a reference line) | `summary_alpha.csv`, `alpha_sweep_*.png` |
| Time slice 0.25 – 4 | `summary_time_slice.csv`, `time_slice.png` |
| Estimate error 0, 10, 25, 50 % | `summary_estimate_error.csv`, `estimate_error.png` |
| Worked PDRR v1 example | `pdrr_example_gantt.png` |

## 8. Final results (seeds 1001–1030, not tuned)

**WMR / MR in %, mean of 30 seeds:**

| Algorithm | Light tight | Light loose | Heavy tight | Heavy loose | Overloaded tight | Overloaded loose |
|---|---|---|---|---|---|---|
| **PDRR v2** | 0.2 / 0.2 | 0.0 / 0.0 | **4.3** / 5.6 | 0.1 / 0.2 | **11.9** / 15.6 | **4.0** / 6.4 |
| EDF + late handling | 0.2 / 0.3 | 0.0 / 0.0 | 5.3 / 5.6 | 0.1 / 0.1 | 14.8 / **15.0** | 5.9 / **5.9** |
| EDF | 0.3 / 0.4 | 0.0 / 0.0 | 23.3 / 23.5 | 0.7 / 0.7 | 75.0 / 75.5 | 37.2 / 36.8 |
| Priority RR | 1.9 / 3.9 | 0.2 / 0.6 | 13.4 / 25.8 | 5.3 / 13.0 | 26.5 / 44.4 | 15.4 / 31.7 |
| Round Robin | 5.4 / 5.7 | 0.2 / 0.2 | 67.3 / 67.8 | 32.4 / 32.4 | 93.2 / 93.5 | 79.8 / 80.4 |
| SJF | 2.8 / 3.0 | 0.2 / 0.1 | 20.5 / 20.8 | 2.1 / 2.2 | 40.2 / 40.0 | 12.0 / 12.4 |
| FCFS | 3.7 / 3.9 | 0.4 / 0.4 | 37.9 / 38.2 | 9.7 / 9.9 | 82.8 / 83.1 | 52.3 / 52.1 |
| PDRR v1 | 2.2 / 3.0 | 0.0 / 0.0 | 24.6 / 30.2 | 4.7 / 6.7 | 50.6 / 58.9 | 35.2 / 42.2 |

**Paired differences, v2 − EDF + late handling** (percentage points, 95 % CI; negative = v2 better).
"Clear" means the whole interval is on one side of zero.

| Setting | WMR | MR |
|---|---|---|
| Light / tight | −0.06 ± 0.10 (tie) | −0.02 ± 0.10 (tie) |
| Light / loose | 0.00 (identical) | 0.00 (identical) |
| Heavy / tight | **−0.97 ± 0.34 (v2 wins)** | +0.07 ± 0.20 (tie) |
| Heavy / loose | −0.01 ± 0.05 (tie) | +0.04 ± 0.06 (tie) |
| Overloaded / tight | **−2.92 ± 0.60 (v2 wins)** | **+0.53 ± 0.44 (v2 loses)** |
| Overloaded / loose | **−1.89 ± 0.56 (v2 wins)** | **+0.56 ± 0.25 (v2 loses)** |
| Time slice 0.25 / 0.5 / 2 / 4 s (heavy/tight) | **−0.74 / −0.92 / −1.36 / −1.02, all v2 wins** | all ties |
| Estimate error 10 / 25 / 50 % (heavy/tight) | −0.32 ± 0.45 / −0.40 ± 0.41 / −0.17 ± 0.50 (ties) | **+0.56 ± 0.38 and +0.36 ± 0.33 (v2 loses at 10 % and 25 %)**, tie at 50 % |

**Where v2 wins**: on the main measure it beats EDF + late handling whenever there is not enough
time for every job (heavy/tight and both overloaded settings) and at every time slice. It protects
high-priority work: in overloaded/tight it was better on all 30 seeds.

**Where it ties**: light demand and heavy/loose, where there is (almost) enough time for everything and v2 behaves like EDF;
and the main measure when estimates are wrong by 10–50 %.

**Where v2 loses**: it misses slightly **more jobs** when overloaded (+0.5 points) and with 10–25 % estimate
errors, because it gives up low-priority jobs to save higher-priority ones. Its average lateness and waiting
time are also slightly higher than EDF + late handling (heavy/tight: lateness +0.19 ± 0.18 s, waiting +0.23 ± 0.18 s;
overloaded/tight: +1.4 s each). SJF has a lower plain waiting time at heavy and overloaded demand.

**v2 against v1**: v2 is clearly better on both measures in 5 of 6 settings and ties at light/loose
(for example overloaded/tight WMR −38.7 ± 2.1 points). v1's score kept switching to whichever job was closest to
becoming infeasible, which wasted time; the earlier v1 findings (that EDF + late handling beat it everywhere) still hold.

**Live demo**: one live run of the demo is a single run, not a statistical result; use the simulator numbers for comparisons.

---

## 9. Tests

`.\.venv\Scripts\python -m pytest tests -v` — **90 tests** (all passing with the live system running):

* `tests/test_algorithms.py` (56): the worked PDRR v1 example (order `B B B C B C A C A`, finish times
  B=5, C=8, A=9), every algorithm's rules, and for v2: all-feasible = EDF order, a low-priority job gives way
  under overload, the victim is the lowest priority per remaining work, set-aside and late order, several
  workers and busy workers' free times, switch cost and keep-running ties, live priority changes, no
  double-running, plain-word explanations for every algorithm, the freeze fingerprint, and that no
  scheduler reads the actual runtime.
* `tests/test_auth.py` (29): registration and validation, bcrypt storage, cookie flags, wrong password,
  same answers for unknown users, delays, CAPTCHA, lockout and its expiry, per-username (not per-IP)
  protection, logout ends the session, idle expiry (background refresh does not extend it), blocked pages and API.
* `tests/test_live_e2e.py` (4, needs Docker): signs in, submits jobs, changes priorities and sees the order
  and the "set aside" reason update, cancels, waits for all jobs to finish on three workers, checks errors.
* `tests/test_ui_flow.py` (1, needs Docker and Edge): in a real browser, register → sign in → load demo →
  change priorities → order updates and the selected job explains why it was set aside → switch algorithm →
  checks no internal names or raw data are shown → log out → access is refused.

## 10. Project layout

```
scheduler_core/   job.py, algorithms.py, metrics.py, freeze.py       shared logic
sim/              workload.py, simulator.py, experiments.py, dev_v2.py
live/             api.py, auth.py, common.py, scheduler_service.py, worker.py
live/web/         HTML pages; static/ css, js, fonts (Source Sans 3 + OFL.txt), favicon
tests/            test_algorithms.py, test_auth.py, test_live_e2e.py, test_ui_flow.py
scripts/          make_env.py, screenshots.py
docs/             PDRR_V2_DEVLOG.md, final_run_log.txt
results/          CSVs, PNGs and web_results.json from sim.experiments
```

## 11. Limitations

* Live "work" is seconds of CPU hashing; a busy host does not change how many seconds a job needs.
* There is one scheduler process, a single point of failure. Workers can fail; the scheduler is assumed not to.
* Redis has no persistence: stopping the stack clears jobs (user accounts are kept on the `userdata` volume).
* All signed-in users share one workspace (one scheduler, one set of jobs); there are no roles.
* The interface is light theme only and served over plain HTTP on localhost; set `COOKIE_SECURE=1` behind HTTPS.
