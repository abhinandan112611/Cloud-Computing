"""Fingerprint of the frozen PDRR v2 code.

PDRR v2 was frozen before the final results were run on fresh seeds
(see docs/PDRR_V2_DEVLOG.md). tests/test_algorithms.py checks that the code
still matches this fingerprint, so any later change to v2 is detected.
"""
import hashlib
import inspect

from scheduler_core import algorithms as a

FROZEN_V2_SHA256 = "adb380bea52581e2c8ff61bcb81b17160292f42ad869c817f7e84ceada06325c"


def v2_fingerprint():
    parts = (a.PDRR2, a.Context, a.least_recently_run, a.Scheduler.remaining,
             a.Scheduler.is_late, a.Scheduler.time_left)
    return hashlib.sha256("".join(inspect.getsource(p) for p in parts).encode()).hexdigest()
