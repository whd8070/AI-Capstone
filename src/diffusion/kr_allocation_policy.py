"""Deterministic post-optimization allocation rules, in percentage points."""
from __future__ import annotations
import math
import numpy as np


def validate_min_weight(value):
    """0 disables; 0.5 means 0.5% of one fully invested sleeve."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("최소 편입 비중은 숫자(%)여야 합니다.")
    value = float(value)
    if not math.isfinite(value) or not 0 <= value <= 10:
        raise ValueError("최소 편입 비중은 0~10% 범위여야 합니다.")
    return value


def apply_min_weight(weights, min_weight_pct):
    """Remove strictly sub-threshold positives once, scale surviving weights.

    No new assets, no rounding, no silent fallback when all are excluded.
    This is NOT a reoptimization or a guarantee of the optimizer's risk target.
    """
    pct = validate_min_weight(min_weight_pct)
    w = np.asarray(weights, dtype=float)
    if (w.ndim != 1 or not len(w) or not np.isfinite(w).all() or
            w.min() < -1e-10 or abs(w.sum()-1) > 1e-9):
        raise ValueError("비중은 유한한 long-only 합계 100% 벡터여야 합니다.")
    if pct == 0:
        return w.copy(), None
    keep = w >= pct / 100
    if not keep.any():
        raise ValueError("최소 비중 기준을 충족하는 종목이 없습니다. 기준을 낮춰 다시 실행하세요.")
    out = np.where(keep, w, 0.)
    out /= out.sum()
    return out, dict(min_weight_pct=pct, method="proportional_redistribution",
                     original_count=int((w > 1e-10).sum()),
                     final_count=int(keep.sum()),
                     removed_count=int(((w > 1e-10) & ~keep).sum()),
                     removed_weight_pct=float(100*w[(w > 0) & ~keep].sum()))
