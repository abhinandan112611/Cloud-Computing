# PDRR v2 development log

**Rule followed:** v2 was developed and tuned on the **development seeds 1–20 only**
(`python -m sim.dev_v2`). It was then frozen, and the final results were produced once on the
**fresh seeds 1001–1030** (`python -m sim.experiments`). v2 was not changed after the final results were seen.

Frozen code fingerprint (SHA-256 of the v2 source, checked by a unit test, `scheduler_core/freeze.py`):
`adb380bea52581e2c8ff61bcb81b17160292f42ad869c817f7e84ceada06325c`

Unless stated otherwise, the dev settings were 4 workers, 150 jobs, time slice 1 and switch cost 0.1.
The main measure is the priority-weighted miss rate (WMR); the second is the miss rate (MR).

## v2.0: the specification as written
Implemented exactly as specified: late group → earliest-deadline order (ties: the job the deciding worker
just ran, then least recently run) → list-scheduled plan over all workers, which starts busy workers
at their job's estimated end and adds the switching cost → when a job would miss, remove the planned
job with the lowest priority / estimated remaining → order = planned, set aside (highest priority first),
late. Nothing is remembered between decisions.

Victim tie-break (not given in the brief): on equal priority/remaining, the job with the later deadline is set aside, then by id.

Dev-seed results (mean of 20 seeds):

| Setting | v2.0 WMR | EDF+late WMR | v2.0 MR | EDF+late MR | v1 WMR |
|---|---|---|---|---|---|
| light / tight | 0.4 % | 0.5 % | 0.4 % | 0.4 % | 2.6 % |
| heavy / tight | 4.8 % | 6.3 % | 6.1 % | 6.0 % | 28.3 % |
| heavy / loose | 0.2 % | 0.2 % | 0.2 % | 0.2 % | 5.4 % |
| overloaded / tight | 13.7 % | 16.1 % | 17.0 % | 16.0 % | 53.7 % |
| overloaded / loose | 4.3 % | 6.5 % | 6.9 % | 6.5 % | 37.4 % |

## Change 1: identity bug fix (kept)
While testing, `test_schedulers_never_read_actual_runtime[pdrr2]` failed. Removing the victim with
`list.remove()` compares jobs with the dataclass `==`, which reads **every** field, including the actual
runtime. The fix removes the victim by object identity. The scheduling result is identical, so the
dev numbers are unchanged, but the scheduler no longer touches the actual runtime at all.

## Change 2 trial: planning safety margin of ×1.1 on estimates (rejected)
Idea: estimates can be too low, so plan with 10 % extra work. Dev seeds, tight deadlines:

| Setting | v2.0 WMR | with margin |
|---|---|---|
| heavy, 0 % error | 4.8 % | 5.9 % |
| heavy, 50 % error | 10.4 % | 12.3 % |
| overloaded, 0 % error | 13.7 % | 14.6 % |
| overloaded, 50 % error | 21.6 % | 23.6 % |

It was worse everywhere (it sets aside jobs that would in fact have fitted), so it was **not kept**.

## Freeze
v2 = v2.0 + change 1. Frozen before any run on seeds 1001–1030.
