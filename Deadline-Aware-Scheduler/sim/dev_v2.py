"""Development check for PDRR v2 - uses ONLY the development seeds (1-20).

    python -m sim.dev_v2

The final results use fresh seeds (1001-1030) and are produced by
sim.experiments after v2 is frozen. See docs/PDRR_V2_DEVLOG.md.
"""
import pandas as pd

from sim.experiments import run_setting, summarise

DEV_SEEDS = list(range(1, 21))
ALGOS = ["pdrr2", "edf_late", "pdrr", "prr"]


def main():
    rows = []
    for load in ["light", "heavy", "overloaded"]:
        for dl in ["tight", "loose"]:
            rows += run_setting(DEV_SEEDS, ALGOS, load=load, deadlines=dl)
    for ts in [0.25, 4.0]:
        rows += run_setting(DEV_SEEDS, ALGOS, load="heavy", deadlines="tight", time_slice=ts)
    for e in [0.5]:
        rows += run_setting(DEV_SEEDS, ALGOS, load="heavy", deadlines="tight", estimate_error=e)
    df = pd.DataFrame(rows)
    s = summarise(df, ["load", "deadlines", "time_slice", "estimate_error", "algorithm"])
    pd.set_option("display.width", 200)
    print(s[["load", "deadlines", "time_slice", "estimate_error", "algorithm",
             "weighted_miss_rate", "miss_rate", "avg_tardiness", "switches"]].round(3).to_string(index=False))


if __name__ == "__main__":
    main()
