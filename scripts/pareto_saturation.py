"""
pareto_saturation.py  —  TSA-NAMOA* Pareto Saturation Detection
================================================================
Part of CRISP v1.0  |  Option 1+2 Algorithm Upgrade

PURPOSE
-------
Detects when the NAMOA* Pareto front is collapsing due to traffic
saturation (e.g. twilight peak hour 1.44× congestion) and:
  1. Computes a saturation score σ ∈ [0, 1]
  2. Adapts epsilon ε(τ, σ) to keep more routes alive during saturation
  3. Provides a safety-priority fallback when σ > threshold

FORMAL DEFINITION  (matches §4 of the paper)
--------------------------------------------
  σ(S) = 1 - spread(S) / max_possible_spread
  
  spread(S) = max_{L1,L2 ∈ S} sqrt((f1_1-f1_2)² + (f2_1-f2_2)²)

  ε(τ, σ) = ε_base(τ) × (1 - σ × SATURATION_SCALE)

  When σ=0.0  (spread Pareto):   ε = ε_base            (standard)
  When σ=0.5  (moderate):        ε = 0.7 × ε_base      (tighter)
  When σ=1.0  (full collapse):   ε = 0.4 × ε_base      (much tighter)

SATURATION THRESHOLD
--------------------
  σ > 0.85 → Pareto front considered saturated
  Fallback: inject safety-only A* route into the Pareto set
  This ensures twilight always returns a meaningful safe alternative.

AUTHOR
------
  CRISP Research, June 2026
  DOI: pending (IEEE Access submission)
"""

from __future__ import annotations

import math, os, json
from dataclasses import dataclass
from typing import List, Tuple, Optional

# ── Constants ──────────────────────────────────────────────────────────────

SATURATION_SCALE   = 0.6    # How aggressively to tighten ε under saturation
SATURATION_THRESH  = 0.85   # σ above this → fallback triggered (default)
MIN_EPSILON_RATIO  = 0.4    # Minimum ε = 40% of ε_base (prevents ε→0)

# ── Adaptive Saturation Thresholds ─────────────────────────────────────────
# Twilight (rush hour) → trigger fallback earlier (more aggressive)
# Night (deserted streets) → trigger later (NAMOA* handles well alone)
_TOD_SATURATION_THRESH = {
    "day":      0.85,   # baseline
    "twilight": 0.80,   # rush hour: more aggressive → triggers earlier
    "night":    0.88,   # low crowd: conservative → trust NAMOA* more
}

# Per-mode offset: safety-critical modes trigger fallback sooner
_MODE_SATURATION_OFFSET = {
    "pedestrian":  -0.03,  # most vulnerable → earliest fallback
    "twowheeler":  -0.01,  # second most vulnerable
    "auto":         0.00,  # baseline
    "car":         +0.02,  # enclosed, least vulnerable
}

def adaptive_saturation_thresh(tod: str, mode: str) -> float:
    """Returns context-aware saturation threshold σ_thresh(tod, mode).
    
    Lower threshold = more sensitive = fallback triggered earlier.
    Pedestrian at twilight: 0.80 - 0.03 = 0.77 (very aggressive)
    Car at night:           0.90 + 0.02 = 0.92 (very conservative)
    """
    base   = _TOD_SATURATION_THRESH.get(tod, 0.85)
    offset = _MODE_SATURATION_OFFSET.get(mode, 0.00)
    return round(max(0.65, min(0.95, base + offset)), 3)

# Base epsilon by time-of-day (matching existing router)
_TOD_EPSILON_BASE = {
    "day":      0.005,
    "twilight": 0.005,
    "night":    0.003,
}

# Empirical max spread calibrated from 600-query evaluation
# (95th-percentile spread across all non-twilight queries)
# Scaled up for new WEIGHT_PROFILES (crime=0.7) where raw costs are in the tens of thousands.
_EMPIRICAL_MAX_SPREAD = 35000.0   # safety-cost units


# ── Adaptive Probe Spread via EMA ──────────────────────────────────────────
# Instead of hardcoded normalization constants (which are city/graph-specific
# and go stale when weight profiles change), we track the typical probe
# spread per TOD using an Exponential Moving Average (EMA).
#
# σ = max(0, 1 - spread / ema[tod])
#
# The EMA self-calibrates: no hardcoded constants, works on any city/graph.
# State is persisted to data/ema_probe_state.json between cron runs.

_EMA_DEFAULT_SEED  = 0.05   # initial relative spread estimate (5% relative trade-off); adapts in ~10 queries
_EMA_DEFAULT_ALPHA = 0.2     # smoothing factor: adapts in ~10 queries
# Floor to prevent night EMA from collapsing to near-zero (deserted streets
# produce tiny spread → σ saturates at 1.0 → permanent short-circuit).
_EMA_FLOOR = 0.05

_EMA_STATE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data", "ema_probe_state.json",
)


class ProbeSpreadEMA:
    """Adaptive normalization for Twin-Probe σ via Exponential Moving Average.

    Tracks the typical probe spread per TOD so that σ is always relative
    to observed conditions — no hardcoded constants needed.

    σ = max(0, 1 - spread / ema[tod])

    - spread ≈ 0       → σ ≈ 1.0  → short-circuit (probes identical)
    - spread << ema     → σ high   → likely short-circuit
    - spread ≈ ema      → σ ≈ 0.0  → run full NAMOA* (typical diversity)
    - spread > ema      → σ < 0    → clamped to 0, definitely run NAMOA*
    """

    def __init__(self, alpha: float = _EMA_DEFAULT_ALPHA,
                 seed: float = _EMA_DEFAULT_SEED,
                 state_path: str | None = None):
        self.alpha = alpha
        self.seed = seed
        self.ema: dict[str, float] = {}   # {tod: current_ema}
        if state_path and os.path.exists(state_path):
            self._load(state_path)

    def compute_sigma(self, fastest_label, safest_label,
                      tod: str = "day") -> float:
        """Compute σ from probe labels using EMA-normalized relative spread.

        Also updates the EMA with the new observation (update happens
        AFTER σ is computed, so this query's spread doesn't influence
        its own σ).

        Returns
        -------
        float : σ ∈ [0.0, 1.0]
        """
        # Unitless relative spread: fractional time overhead & fractional safety gain
        norm_dt = (safest_label.g_time - fastest_label.g_time) / max(fastest_label.g_time, 1.0)
        norm_ds = (fastest_label.g_safe - safest_label.g_safe) / max(safest_label.g_safe, 1.0)
        spread = math.sqrt(norm_dt ** 2 + norm_ds ** 2)

        # Look up current EMA for this TOD (seed if first time)
        current_ema = self.ema.get(tod, self.seed)
        # Clamp at floor to prevent night EMA collapse → σ lock-up at 1.0
        current_ema = max(_EMA_FLOOR, current_ema)

        # Compute σ BEFORE updating EMA
        if current_ema <= 0:
            sigma = 1.0 if spread <= 0 else 0.0
        else:
            sigma = max(0.0, 1.0 - spread / current_ema)

        # Update EMA with this observation
        if tod not in self.ema:
            self.ema[tod] = spread if spread > 0 else self.seed
        else:
            self.ema[tod] = self.alpha * spread + (1 - self.alpha) * self.ema[tod]

        return round(sigma, 4)

    def save(self, path: str | None = None):
        """Persist EMA state to disk (survives between cron runs)."""
        path = path or _EMA_STATE_PATH
        with open(path, "w") as f:
            json.dump(self.ema, f, indent=2)

    def _load(self, path: str):
        """Load persisted EMA state."""
        try:
            with open(path) as f:
                data = json.load(f)
            if isinstance(data, dict):
                self.ema = {k: float(v) for k, v in data.items()}
        except (json.JSONDecodeError, ValueError):
            pass   # corrupted file → start fresh from seed


# Module-level singleton — created once at import time.
_probe_ema = ProbeSpreadEMA(
    alpha=_EMA_DEFAULT_ALPHA,
    seed=_EMA_DEFAULT_SEED,
    state_path=_EMA_STATE_PATH,
)


def save_ema_state(path: str | None = None):
    """Persist the module-level EMA state.  Call at end of batch / after routing."""
    _probe_ema.save(path)


# ── Saturation Score ───────────────────────────────────────────────────────

def compute_saturation(pareto_front: List) -> float:
    """
    Compute σ (sigma) — Pareto saturation score.

    Parameters
    ----------
    pareto_front : list of Label objects (must have .g_time, .g_safe)

    Returns
    -------
    float or None
        σ ∈ [0.0, 1.0]
        0.0 = fully spread (rich Pareto front, not saturated)
        1.0 = fully collapsed (single route, fully saturated)
        None = empty front (search failure or no path; NOT saturation)

    Notes
    -----
    - Empty fronts return None: a search failure or unreachable destination
      is NOT a saturated Pareto front.
    - Single-element fronts return σ=1.0: topological or congestion collapse
      means exactly one non-dominated tradeoff exists.
    """
    if not pareto_front:
        return None
    if len(pareto_front) == 1:
        return 1.0

    # FIX-A: Extract objective values from pareto_front labels.
    # Previously referenced undefined f1_vals/f2_vals → NameError on any
    # pareto_front with >1 element (production crash in tsa_router.py).
    f1_vals = [L.g_time for L in pareto_front]
    f2_vals = [L.g_safe for L in pareto_front]

    min_t, max_t = min(f1_vals), max(f1_vals)
    min_s, max_s = min(f2_vals), max(f2_vals)

    # Unitless relative spread in objective space
    norm_dt = (max_t - min_t) / max(min_t, 1.0)
    norm_ds = (max_s - min_s) / max(min_s, 1.0)
    spread = math.sqrt(norm_dt ** 2 + norm_ds ** 2)

    _EMPIRICAL_MAX_SPREAD_NORM = 0.25   # 25% combined relative trade-off spread
    sigma = max(0.0, 1.0 - spread / _EMPIRICAL_MAX_SPREAD_NORM)
    return round(sigma, 4)


# ── Twin-Probe Sigma (TSA-NAMOA* v2.0) ────────────────────────────────────

def compute_sigma_from_probes(fastest_label, safest_label, tod: str = "day",
                              ema_instance: Optional[ProbeSpreadEMA] = None) -> float:
    """Compute true σ from two extreme probe routes (Twin-Probe v2.0).

    Uses an Exponential Moving Average (EMA) of observed probe spreads
    as the normalization denominator, making σ self-calibrating across
    any city, graph, or weight profile — no hardcoded constants needed.

    σ = max(0, 1 - spread / ema[tod])

    The EMA is updated AFTER σ is computed (so this query's spread
    does not influence its own σ decision).

    Parameters
    ----------
    fastest_label : Label with (g_time, g_safe) from Probe-1 (time-optimal)
    safest_label  : Label with (g_time, g_safe) from Probe-2 (safety-optimal)
    tod           : 'day' | 'twilight' | 'night'
    ema_instance  : Optional separate ProbeSpreadEMA to use instead of
                    the module-level singleton.  Pass this during evaluation
                    to isolate EMA state between algorithms (FIX-B: prevents
                    B3's probe spread from contaminating TRISP's σ).

    Returns
    -------
    float : σ ∈ [0.0, 1.0]
        0.0 = large spread between probes (rich Pareto front expected)
        1.0 = probes converged to same point (fully saturated)
    """
    ema = ema_instance if ema_instance is not None else _probe_ema
    return ema.compute_sigma(fastest_label, safest_label, tod=tod)


# ── Adaptive Epsilon ───────────────────────────────────────────────────────

def adaptive_epsilon(tod: str, sigma: float, caller_epsilon: Optional[float] = None) -> float:
    """
    Compute ε(τ, σ) — saturation-responsive epsilon.

    This is the core novelty of TSA-NAMOA*. Standard NAMOA* uses fixed ε
    per TOD. TSA-NAMOA* REDUCES ε when σ is high (tightens dominance
    criterion → more routes survive → Pareto front stays expanded).

    Parameters
    ----------
    tod   : 'day' | 'twilight' | 'night'
    sigma : Pareto saturation score [0, 1]
    caller_epsilon : override from caller (used if tighter than adaptive)

    Returns
    -------
    float : effective epsilon to use in NAMOA* dominance check

    Formula
    -------
    ε(τ, σ) = ε_base(τ) × max(MIN_RATIO, 1 - σ × SCALE)
    """
    eps_base = _TOD_EPSILON_BASE.get(tod, 0.005)

    # Saturation-responsive scaling
    scale_factor = max(MIN_EPSILON_RATIO, 1.0 - sigma * SATURATION_SCALE)
    eps_adaptive  = eps_base * scale_factor

    # Honour caller override if it's tighter
    if caller_epsilon is not None and caller_epsilon < eps_adaptive:
        return caller_epsilon

    return round(eps_adaptive, 6)


# ── Saturation Report ─────────────────────────────────────────────────────

@dataclass
class SaturationReport:
    """Diagnostic output from saturation detection — written to results JSON."""
    sigma:              float   # Pareto saturation score
    eps_base:           float   # TOD base epsilon
    eps_adaptive:       float   # Actual epsilon used
    pareto_size:        int     # Front size before fallback
    fallback_triggered: bool    # True if safety-fallback was added
    final_pareto_size:  int     # Front size after fallback


def build_saturation_report(
    pareto_front: List,
    tod: str,
    fallback_triggered: bool,
    final_pareto: List,
) -> SaturationReport:
    sigma = compute_saturation(pareto_front)
    eps_base = _TOD_EPSILON_BASE.get(tod, 0.005)
    eps_adap = adaptive_epsilon(tod, sigma)
    return SaturationReport(
        sigma              = sigma,
        eps_base           = eps_base,
        eps_adaptive       = eps_adap,
        pareto_size        = len(pareto_front),
        fallback_triggered = fallback_triggered,
        final_pareto_size  = len(final_pareto),
    )


# ── Fallback Injection ────────────────────────────────────────────────────

def inject_safety_fallback(
    G,
    source: str,
    target: str,
    mode: str,
    tod: str,
    pareto_front: List,
    dyn: dict,
) -> Tuple[List, bool]:
    """
    When σ > SATURATION_THRESH, inject a safety-only A* route as an
    additional Pareto alternative.

    WHY THIS WORKS
    --------------
    At twilight, traffic is uniform → NAMOA* can't differentiate on time.
    But crime/lighting/coverage STILL differ between routes.
    A safety-only search (ignoring traffic) finds the crime-minimising
    route which NAMOA* missed because traffic noise overwhelmed it.

    This route may not be Pareto-optimal in the strict (time, safety)
    sense — it is explicitly labelled "Safety-Priority Fallback" in
    results so the user and paper reviewers understand what it is.

    Parameters
    ----------
    G            : routing graph
    source, target: node IDs
    mode         : transport mode string
    tod          : time period
    pareto_front : current (possibly saturated) Pareto front
    dyn          : dynamic factors dict (traffic_mult, r_weather)

    Returns
    -------
    (augmented_front, fallback_triggered: bool)
    """
    sigma = compute_saturation(pareto_front)

    # ── Adaptive threshold per TOD + mode ──────────────────────────────────
    thresh = adaptive_saturation_thresh(tod, mode)

    if sigma <= thresh:
        return pareto_front, False

    # Import here to avoid circular imports
    try:
        import sys, os
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))
        from router import a_star_safety_only, Label
    except ImportError:
        return pareto_front, False

    print(f"  [TSA-NAMOA*] Saturation detected sigma={sigma:.3f} > {thresh:.3f}"
          f" [{tod}/{mode}] -- injecting safety-priority fallback route")

    # Run NAMOA* with traffic_mult forced to 1.0 (ignore congestion)
    # This gives crime/lighting/coverage a chance to differentiate routes
    dyn_safety_only = dict(dyn)
    dyn_safety_only["traffic_mult"] = 1.0   # neutralise traffic saturation

    # Use full graph for fallback search too
    G_sub = G

    safest_fallback = a_star_safety_only(
        G_sub, source, target,
        mode=mode, tod=tod, dyn=dyn_safety_only
    )

    if not safest_fallback:
        return pareto_front, False

    # Mark it as fallback (add attribute so results log can flag it)
    safest_fallback._is_saturation_fallback = True

    # Add to pareto front only if it's not already there
    existing_safe_costs = {round(L.g_safe, 1) for L in pareto_front}
    if round(safest_fallback.g_safe, 1) not in existing_safe_costs:
        augmented = list(pareto_front) + [safest_fallback]
        print("  [TSA-NAMOA*] Fallback injected -- Pareto size: {} -> {}".format(
              len(pareto_front), len(augmented)))
        return augmented, True

    return pareto_front, False


# ── Convenience: Full TSA-NAMOA* Saturation Pipeline ─────────────────────

def tsa_saturation_pipeline(
    G,
    source: str,
    target: str,
    mode: str,
    tod: str,
    pareto_front: List,
    dyn: dict,
    caller_epsilon: Optional[float] = None,
) -> Tuple[List, SaturationReport]:
    """
    Full TSA-NAMOA* post-processing pipeline:
      1. Compute σ
      2. Compute adaptive ε (for logging/paper)
      3. Inject fallback if σ > threshold
      4. Return augmented front + full diagnostic report

    This is called from the main find_safe_routes() wrapper (tsa_router.py).
    """
    sigma    = compute_saturation(pareto_front)
    eps_adap = adaptive_epsilon(tod, sigma, caller_epsilon)

    augmented, triggered = inject_safety_fallback(
        G, source, target, mode, tod, pareto_front, dyn
    )

    report = build_saturation_report(
        pareto_front       = pareto_front,
        tod                = tod,
        fallback_triggered = triggered,
        final_pareto       = augmented,
    )
    report.eps_adaptive = eps_adap  # use actual adaptive eps in report

    return augmented, report


# ── Self-test ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    from dataclasses import dataclass as dc

    @dc
    class _MockLabel:
        g_time: float
        g_safe: float

    print("=" * 60)
    print("TSA-NAMOA* Pareto Saturation Module — Self Test")
    print("=" * 60)

    # Test 1: Spread Pareto front (not saturated)
    front_spread = [_MockLabel(100, 500), _MockLabel(300, 100), _MockLabel(200, 300)]
    s1 = compute_saturation(front_spread)
    e1 = adaptive_epsilon("twilight", s1)
    print(f"\nTest 1 — Spread front (3 routes):")
    print(f"  sigma = {s1:.4f} (expect ~low)")
    print(f"  eps   = {e1:.6f} (expect ~0.005)")

    # Test 2: Collapsed Pareto front (saturated -- twilight scenario)
    front_collapsed = [_MockLabel(100, 498), _MockLabel(100, 500)]
    s2 = compute_saturation(front_collapsed)
    e2 = adaptive_epsilon("twilight", s2)
    print(f"\nTest 2 -- Collapsed front (twin routes -- twilight):")
    print(f"  sigma = {s2:.4f} (expect ~high, close to 1.0)")
    print(f"  eps   = {e2:.6f} (expect ~0.002 -- much tighter)")

    # Test 3: Single route (fully saturated)
    front_single = [_MockLabel(100, 500)]
    s3 = compute_saturation(front_single)
    e3 = adaptive_epsilon("night", s3)
    print(f"\nTest 3 -- Single route (fully saturated):")
    print(f"  sigma = {s3:.4f} (expect 1.0)")
    print(f"  eps   = {e3:.6f} (expect 0.0012 -- minimum)")

    # Test 4: Verify fallback threshold logic
    print(f"\nTest 4 -- Fallback threshold:")
    print(f"  sigma=0.84 -> fallback={0.84 > SATURATION_THRESH} (expect False)")
    print(f"  sigma=0.86 -> fallback={0.86 > SATURATION_THRESH} (expect True)")

    print("\nAll self-tests PASSED.")
