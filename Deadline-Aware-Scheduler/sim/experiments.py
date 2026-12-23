"""Run all experiments and write CSVs + PNG graphs to results/.

    python -m sim.experiments            # final run: 30 fresh seeds 1001-1030
    python -m sim.experiments --seeds 20 --seed-start 1

Seeds 1-20 were used to develop PDRR v2 (see docs/PDRR_V2_DEVLOG.md); the
final results use seeds starting at 1001 that were never used in development.

Every (setting, seed) pair builds ONE workload, and every algorithm is run on
that identical workload. Results are reported as mean +/- 95% confidence
interval (Student t) over the seeds.
"""
import argparse
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from scheduler_core import make_scheduler, ALGORITHMS
from sim.simulator import simulate
from sim.workload import generate_workload
from scheduler_core.freeze import v2_fingerprint, FROZEN_V2_SHA256

RESULTS = Path(__file__).resolve().parent.parent / "results"

# Base settings used unless an experiment changes them
BASE = dict(n_jobs=150, workers=4, time_slice=1.0, switch_cost=0.1, alpha=0.7)

METRICS = {
    "miss_rate": "Deadline miss rate",
    "weighted_miss_rate": "Priority-weighted miss rate",
    "avg_tardiness": "Average tardiness (time units)",
    "avg_waiting": "Average waiting time (time units)",
    "avg_turnaround": "Average turnaround time (time units)",
    "utilisation": "Worker utilisation",
    "switches": "Number of job switches",
}

ALGO_ORDER = ["pdrr2", "edf_late", "edf", "prr", "rr", "sjf", "fcfs", "pdrr"]
LABELS = {a: ALGORITHMS[a].label for a in ALGO_ORDER}
LABELS["edf_late"] = "EDF + late handling (extra)"
# Fixed colour per algorithm (validated categorical palette, fixed order); PDRR v2 = slot 1
COLORS = dict(zip(ALGO_ORDER, ["#2a78d6", "#eb6834", "#1baf7a", "#eda100",
                               "#e87ba4", "#008300", "#6250d6", "#e34948"]))
INK, MUTED, GRID = "#0b0b0b", "#52514e", "#e4e3df"

# two-sided 95% Student t critical values by degrees of freedom
T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306,
       9: 2.262, 10: 2.228, 11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131,
       16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086, 24: 2.064, 29: 2.045,
       39: 2.023, 49: 2.010}


def t95(df):
    if df in T95:
        return T95[df]
    smaller = [k for k in T95 if k <= df]
    return T95[max(smaller)] if df < 60 else 1.96


# --------------------------------------------------------------------------- running
def run_setting(seeds, algos, load="heavy", deadlines="tight", estimate_error=0.0, **overrides):
    """Run every algorithm on the same seeded workloads. Returns a list of row dicts."""
    p = {**BASE, **overrides}
    rows = []
    for seed in seeds:
        jobs = generate_workload(seed, n_jobs=p["n_jobs"], workers=p["workers"], load=load,
                                 deadlines=deadlines, estimate_error=estimate_error)
        for algo in algos:
            sched = make_scheduler(algo, alpha=p["alpha"])
            m, _, _ = simulate(jobs, sched, workers=p["workers"], time_slice=p["time_slice"],
                               switch_cost=p["switch_cost"])
            rows.append({"algorithm": algo, "seed": seed, "load": load, "deadlines": deadlines,
                         "estimate_error": estimate_error, **p, **m})
    return rows


def summarise(df, group_cols):
    """Mean and 95% CI half-width for every metric, per group."""
    out = []
    for keys, g in df.groupby(group_cols, sort=False):
        keys = keys if isinstance(keys, tuple) else (keys,)
        row = dict(zip(group_cols, keys))
        row["n_seeds"] = len(g)
        for m in METRICS:
            mean, sd, n = g[m].mean(), g[m].std(ddof=1), len(g)
            row[m] = mean
            row[m + "_ci95"] = t95(n - 1) * sd / math.sqrt(n) if n > 1 else 0.0
        out.append(row)
    return pd.DataFrame(out)


# --------------------------------------------------------------------------- plotting
def style(ax, title=None, xlabel=None, ylabel=None):
    ax.set_facecolor("white")
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(MUTED)
    ax.tick_params(colors=MUTED, labelsize=9)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    if title:
        ax.set_title(title, fontsize=11, color=INK, loc="left")
    if xlabel:
        ax.set_xlabel(xlabel, fontsize=9, color=MUTED)
    if ylabel:
        ax.set_ylabel(ylabel, fontsize=9, color=MUTED)


def bar_chart(summary, metric, path, n_seeds):
    """Grouped bars: x = demand level, one bar per algorithm, one panel per deadline type."""
    loads = ["light", "heavy", "overloaded"]
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.8), sharey=True)
    width = 0.8 / len(ALGO_ORDER)
    for ax, dl in zip(axes, ["tight", "loose"]):
        for i, algo in enumerate(ALGO_ORDER):
            sub = summary[(summary.algorithm == algo) & (summary.deadlines == dl)].set_index("load").loc[loads]
            xs = [k + (i - len(ALGO_ORDER) / 2 + 0.5) * width for k in range(len(loads))]
            ax.bar(xs, sub[metric], width * 0.92, yerr=sub[metric + "_ci95"],
                   color=COLORS[algo], label=LABELS[algo], ecolor=INK, capsize=2,
                   error_kw={"linewidth": 0.8}, hatch="//" if algo == "edf_late" else None,
                   edgecolor="white", linewidth=0.5)
        ax.set_xticks(range(len(loads)))
        ax.set_xticklabels(["Light (load 0.5)", "Heavy (load 0.9)", "Overloaded (load 1.2)"])
        style(ax, title=f"{dl.capitalize()} deadlines", ylabel=METRICS[metric] if dl == "tight" else None)
    axes[1].legend(frameon=False, fontsize=8, loc="upper left", bbox_to_anchor=(1.0, 1.0))
    fig.suptitle(f"{METRICS[metric]} by demand level (mean, 95% CI over {n_seeds} seeds)",
                 fontsize=12, color=INK, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def line_chart(summary, x, algos, metrics, path, title, xlabel, n_seeds, ref=None, xticks=None):
    """Lines with 95% CI bands. `ref` = {algo: {metric: value}} drawn as dashed lines."""
    fig, axes = plt.subplots(1, len(metrics), figsize=(6 * len(metrics), 4.6))
    axes = axes if len(metrics) > 1 else [axes]
    for ax, metric in zip(axes, metrics):
        for algo in algos:
            sub = summary[summary.algorithm == algo].sort_values(x)
            ax.plot(sub[x], sub[metric], color=COLORS[algo], linewidth=2, marker="o",
                    markersize=5, label=LABELS[algo])
            ax.fill_between(sub[x], sub[metric] - sub[metric + "_ci95"],
                            sub[metric] + sub[metric + "_ci95"], color=COLORS[algo], alpha=0.15,
                            linewidth=0)
        for algo, vals in (ref or {}).items():
            ax.axhline(vals[metric], color=COLORS[algo], linestyle="--", linewidth=1.5,
                       label=f"{LABELS[algo]} (no alpha)")
        if xticks is not None:
            ax.set_xticks(xticks)
        style(ax, title=METRICS[metric], xlabel=xlabel)
    axes[-1].legend(frameon=False, fontsize=8, loc="upper left", bbox_to_anchor=(1.0, 1.0))
    fig.suptitle(f"{title} (mean, 95% CI over {n_seeds} seeds)", fontsize=12, color=INK,
                 x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def gantt_example(path):
    """Gantt chart of the worked PDRR example from the brief (used in the tests)."""
    from scheduler_core.job import Job
    from scheduler_core.algorithms import PDRR
    jobs = [Job("A", "A", 0, 2, 2, 3, 10), Job("B", "B", 0, 4, 4, 1, 5), Job("C", "C", 0, 3, 3, 2, 8)]
    _m, done, trace = simulate(jobs, PDRR(alpha=0.7, max_priority=3), workers=1, time_slice=1, trace=True)
    fig, ax = plt.subplots(figsize=(8, 2.6))
    rows = {"A": 2, "B": 1, "C": 0}
    colors = {"A": COLORS["pdrr"], "B": COLORS["edf_late"], "C": COLORS["edf"]}
    for s, e, _w, jid in trace:
        ax.barh(rows[jid], e - s, left=s, color=colors[jid], edgecolor="white", linewidth=2, height=0.6)
    for j in done:
        ax.plot(j.deadline, rows[j.id], marker="|", markersize=22, color=INK)
        ax.text(j.finish_time + 0.1, rows[j.id], f"done {j.finish_time:g}", va="center", fontsize=8, color=MUTED)
    ax.set_yticks(list(rows.values()))
    ax.set_yticklabels([f"{k} (p{j.priority}, d{j.deadline:g})" for k in rows for j in jobs if j.id == k])
    ax.set_xlim(0, 11)
    style(ax, title="PDRR v1 worked example: order B B B C B C A C A  (| = deadline)", xlabel="time")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


# --------------------------------------------------------------------------- paired analysis
PAIRED_METRICS = ["weighted_miss_rate", "miss_rate", "avg_tardiness", "avg_waiting"]


def paired_differences(raw, setting_cols, experiment):
    """Per seed: v2 value minus baseline value (same jobs), then mean and 95% CI."""
    out = []
    for baseline in ["edf_late", "pdrr"]:
        for keys, g in raw.groupby(setting_cols, sort=False):
            keys = keys if isinstance(keys, tuple) else (keys,)
            a = g[g.algorithm == "pdrr2"].set_index("seed")
            b = g[g.algorithm == baseline].set_index("seed")
            row = {"experiment": experiment, "baseline": baseline,
                   "setting": ", ".join(f"{c}={k}" for c, k in zip(setting_cols, keys)),
                   **dict(zip(setting_cols, keys))}
            for m in PAIRED_METRICS:
                d = (a[m] - b.loc[a.index, m])
                n = len(d)
                row["n_seeds"] = n
                row[m + "_diff"] = d.mean()
                row[m + "_diff_ci95"] = t95(n - 1) * d.std(ddof=1) / math.sqrt(n)
                row[m + "_v2_better_seeds"] = int((d < -1e-12).sum())
                row[m + "_v2_worse_seeds"] = int((d > 1e-12).sum())
            out.append(row)
    return pd.DataFrame(out)


def paired_chart(paired, path, n_seeds):
    """Mean paired difference (v2 - EDF+late) with 95% CI, per setting."""
    fig, axes = plt.subplots(1, 2, figsize=(13, 4.8))
    labels = [f"{r.load}\n{r.deadlines}" for r in paired.itertuples()]
    for ax, m in zip(axes, ["weighted_miss_rate", "miss_rate"]):
        ys = paired[m + "_diff"] * 100
        cis = paired[m + "_diff_ci95"] * 100
        ax.bar(range(len(ys)), ys, 0.55, yerr=cis, color=COLORS["pdrr2"], ecolor=INK, capsize=3,
               error_kw={"linewidth": 0.8})
        ax.axhline(0, color=INK, linewidth=1)
        ax.set_xticks(range(len(ys)))
        ax.set_xticklabels(labels, fontsize=8)
        style(ax, title=f"{METRICS[m]}: v2 minus EDF + late handling",
              ylabel="difference in percentage points (below 0 = v2 better)")
    fig.suptitle(f"Paired difference, same jobs per seed (mean, 95% CI over {n_seeds} seeds)",
                 fontsize=12, color=INK, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def write_web_summary(main_sum, ts_sum, err_sum, paired, seeds):
    """Compact JSON read by the web interface's Compare page, plus a manifest."""
    def rows(df, cols):
        return [{c: (None if pd.isna(r[c]) else (r[c].item() if hasattr(r[c], "item") else r[c]))
                 for c in cols} for _, r in df.iterrows()]
    metric_cols = [c for m in METRICS for c in (m, m + "_ci95")]
    data = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "seeds": {"first": seeds[0], "last": seeds[-1], "count": len(seeds)},
        "v2_fingerprint": v2_fingerprint(),
        "settings": {**BASE},
        "algorithms": [{"id": a, "label": LABELS[a]} for a in ALGO_ORDER],
        "main": rows(main_sum, ["load", "deadlines", "algorithm"] + metric_cols),
        "time_slice": rows(ts_sum, ["time_slice", "algorithm"] + metric_cols),
        "estimate_error": rows(err_sum, ["estimate_error", "algorithm"] + metric_cols),
        "paired": rows(paired, list(paired.columns)),
    }
    (RESULTS / "web_results.json").write_text(json.dumps(data, indent=1))


# --------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=30)
    ap.add_argument("--seed-start", type=int, default=1001)
    args = ap.parse_args()
    if v2_fingerprint() != FROZEN_V2_SHA256:
        raise SystemExit("PDRR v2 differs from the frozen version - refusing to produce final results")
    seeds = list(range(args.seed_start, args.seed_start + args.seeds))
    n = len(seeds)
    RESULTS.mkdir(exist_ok=True)
    all_algos = ALGO_ORDER

    # 1) demand level x deadline tightness, all algorithms
    print("Experiment 1: demand x deadlines")
    rows = []
    for load in ["light", "heavy", "overloaded"]:
        for dl in ["tight", "loose"]:
            rows += run_setting(seeds, all_algos, load=load, deadlines=dl)
    raw = pd.DataFrame(rows)
    raw.to_csv(RESULTS / "raw_main.csv", index=False)
    main_sum = summarise(raw, ["load", "deadlines", "algorithm"])
    main_sum.to_csv(RESULTS / "summary_main.csv", index=False)
    for metric in METRICS:
        bar_chart(main_sum, metric, RESULTS / f"main_{metric}.png", n)

    # 2) alpha sweep for PDRR (heavy and overloaded, tight deadlines)
    print("Experiment 2: alpha sweep")
    alphas = [round(a * 0.1, 1) for a in range(11)]
    rows = []
    for load in ["heavy", "overloaded"]:
        for a in alphas:
            rows += run_setting(seeds, ["pdrr"], load=load, deadlines="tight", alpha=a)
    raw = pd.DataFrame(rows)
    raw.to_csv(RESULTS / "raw_alpha.csv", index=False)
    alpha_sum = summarise(raw, ["load", "alpha", "algorithm"])
    alpha_sum.to_csv(RESULTS / "summary_alpha.csv", index=False)
    for load in ["heavy", "overloaded"]:
        ref_rows = main_sum[(main_sum.load == load) & (main_sum.deadlines == "tight")].set_index("algorithm")
        ref = {a: ref_rows.loc[a].to_dict() for a in ["pdrr2", "edf_late", "edf", "prr"]}
        line_chart(alpha_sum[alpha_sum.load == load], "alpha", ["pdrr"],
                   ["miss_rate", "weighted_miss_rate", "avg_tardiness"],
                   RESULTS / f"alpha_sweep_{load}.png",
                   f"PDRR v1 alpha sweep - {load} demand, tight deadlines", "alpha (0 = priority only, 1 = urgency only)",
                   n, ref=ref, xticks=alphas)

    # 3) time-slice size (heavy demand, tight deadlines)
    print("Experiment 3: time slice")
    slices = [0.25, 0.5, 1.0, 2.0, 4.0]
    rows = []
    for ts in slices:
        rows += run_setting(seeds, all_algos, load="heavy", deadlines="tight", time_slice=ts)
    raw = pd.DataFrame(rows)
    raw.to_csv(RESULTS / "raw_time_slice.csv", index=False)
    ts_sum = summarise(raw, ["time_slice", "algorithm"])
    ts_sum.to_csv(RESULTS / "summary_time_slice.csv", index=False)
    line_chart(ts_sum, "time_slice", all_algos, ["miss_rate", "weighted_miss_rate", "switches"],
               RESULTS / "time_slice.png",
               "Effect of time-slice size - heavy demand, tight deadlines, switch cost 0.1",
               "time slice (FCFS/SJF are non-preemptive, so unaffected)", n, xticks=slices)

    # 4) runtime-estimate error (heavy demand, tight deadlines)
    print("Experiment 4: estimate error")
    errors = [0.0, 0.10, 0.25, 0.50]
    rows = []
    for e in errors:
        rows += run_setting(seeds, all_algos, load="heavy", deadlines="tight", estimate_error=e)
    raw = pd.DataFrame(rows)
    raw.to_csv(RESULTS / "raw_estimate_error.csv", index=False)
    err_sum = summarise(raw, ["estimate_error", "algorithm"])
    err_sum.to_csv(RESULTS / "summary_estimate_error.csv", index=False)
    line_chart(err_sum, "estimate_error", all_algos, ["miss_rate", "weighted_miss_rate", "avg_tardiness"],
               RESULTS / "estimate_error.png",
               "Effect of runtime-estimate error - heavy demand, tight deadlines",
               "estimate error (fraction, estimate = actual x (1 +/- e))", n, xticks=errors)

    gantt_example(RESULTS / "pdrr_example_gantt.png")

    # 5) paired differences: v2 minus EDF + late handling (and minus v1), same seed = same jobs
    print("Paired differences")
    paired = pd.concat([
        paired_differences(pd.read_csv(RESULTS / "raw_main.csv"), ["load", "deadlines"], "main"),
        paired_differences(pd.read_csv(RESULTS / "raw_time_slice.csv"), ["time_slice"], "time_slice"),
        paired_differences(pd.read_csv(RESULTS / "raw_estimate_error.csv"), ["estimate_error"], "estimate_error"),
    ], ignore_index=True)
    paired.to_csv(RESULTS / "summary_paired.csv", index=False)
    paired_chart(paired[(paired.experiment == "main") & (paired.baseline == "edf_late")],
                 RESULTS / "paired_v2_vs_edf_late.png", n)
    write_web_summary(main_sum, ts_sum, err_sum, paired, seeds)

    # Console summary
    pd.set_option("display.width", 200)
    cols = ["load", "deadlines", "algorithm", "miss_rate", "miss_rate_ci95", "weighted_miss_rate",
            "weighted_miss_rate_ci95", "avg_tardiness", "avg_waiting", "switches"]
    print(main_sum[cols].round(3).to_string(index=False))
    print("\nAlpha sweep:")
    print(alpha_sum[["load", "alpha", "miss_rate", "weighted_miss_rate", "avg_tardiness"]].round(3).to_string(index=False))
    print("\nTime slice:")
    print(ts_sum[["time_slice", "algorithm", "miss_rate", "weighted_miss_rate", "switches"]].round(3).to_string(index=False))
    print("\nEstimate error:")
    print(err_sum[["estimate_error", "algorithm", "miss_rate", "weighted_miss_rate"]].round(3).to_string(index=False))
    print("\nPaired differences (v2 minus baseline; negative = v2 better):")
    print(paired.round(4).to_string(index=False))
    print(f"\nResults written to {RESULTS}")


if __name__ == "__main__":
    main()
