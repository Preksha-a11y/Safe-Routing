# 🔬 TRISP Algorithm Evolution: Complete Chronological Pivot Log

> **Sources:** Git history (80+ commits), Notion architecture docs (V2.6, V2.7, V2.8, V3.0), [`ceus_paper(1).tex`](file:///c:/Desktop/CCBD%20Internship/Safe-Routing/Safe---Routing/ceus_paper(1).tex), source code ([`router.py`](file:///c:/Desktop/CCBD%20Internship/Safe-Routing/Safe---Routing/src/router.py), [`tsa_router.py`](file:///c:/Desktop/CCBD%20Internship/Safe-Routing/Safe---Routing/scripts/tsa_router.py), [`pareto_saturation.py`](file:///c:/Desktop/CCBD%20Internship/Safe-Routing/Safe---Routing/scripts/pareto_saturation.py))

---

## Phase 0: Baseline NAMOA* with Fixed ε

**Commits:** `c53668c` → `4eb786b` → `014737a`
**Time:** Weeks 1–3

### What existed
- 8-factor risk engine (crime, lighting, traffic, weather, coverage, police, hospital, crowd)
- Bi-objective NAMOA\* on the full 46,428-node Bengaluru graph
- **Fixed ε per time-of-day** — static, hardcoded:
  - Day/Twilight: `ε = 0.005`
  - Night: `ε = 0.003`
- No saturation detection, no fallback, no probes
- 600-query factorial evaluation (50 OD × 3 TOD × 4 modes)
- Result: `+0.58%` normalised safety gain, Pareto front size avg `1.33`

### Key observation (the research gap discovery)
- **Traffic weights were too high** — the TomTom live traffic multiplier (`~1.44×` at twilight rush) was compressing the safety-cost differences between routes
- NAMOA\* collapsed to **a single route** in a huge fraction of queries
- The `ε = 0.005` was aggressively pruning away marginally sub-optimal paths that would have been the safe alternatives
- Quote from [`router.py` L51-53](file:///c:/Desktop/CCBD%20Internship/Safe-Routing/Safe---Routing/src/router.py#L50-L53): *"Reducing traffic weight prevents traffic-multiplier from collapsing the Pareto front at twilight (was the main cause of −1.02% safety gain)."*

> [!IMPORTANT]
> **Paper status:** The paper documents the **discovery** of this failure mode extensively (Abstract, Intro §1.1, Results §5). It reports: *"standard NAMOA\*'s Pareto front collapses to a single route in up to 62.7% of queries"* and *"mean front size drops to 1.97 labels at twilight."*

---

## Pivot 1: Twilight Weight Rebalancing (Initial Mitigation)

**Commits:** `ea56554`, `1571c91`
**What changed:**
- Rebalanced the 8-factor safety weight profiles — **crime elevated to primary factor across all modes** (0.25–0.28), **traffic weight reduced** to prevent the traffic multiplier from dominating the composite score
- Added pre-computed `safe_weight_twilight` and corrected the twilight crowd density proxy
- Corrected the crowd density model for twilight rush-hour conditions

### Why
The traffic factor's weight was so high that when TomTom returned a `1.44×` congestion multiplier at twilight, the traffic term dominated `C_safety(e)`, making all edges look equally dangerous. This mathematically compressed the Pareto front to near-zero spread.

### What it fixed / didn't fix
Reduced the severity of collapse but **did not eliminate it**. The fundamental issue — a fixed ε pruning routes in a compressed objective space — remained.

> [!NOTE]
> **Paper status:** The rebalanced weight profiles are the ones used throughout the paper (Tab A1). The **reason** they were rebalanced (traffic-induced collapse) is mentioned implicitly but the original weights and the rebalancing decision are **not documented as a pivot** in the paper. Could strengthen the motivation section.

---

## Pivot 2: Post-Hoc Saturation Detection + Safety-A\* Fallback ("Option 1+2")

**Commit:** `366b3cc` — *"Add TSA-NAMOA\* Option 1+2: pareto_saturation.py, tsa_router.py, evaluate_tsa.py"*

This was the first **TSA (Temporal Safety-Adaptive) framework**, introducing two mechanisms simultaneously:

### Option 1 — Post-hoc σ detection
- **Run NAMOA\* first** (full search, fixed ε)
- **After** it returns, compute σ (saturation score) from the resulting Pareto front:

$$\text{spread}(S) = \max_{L_1, L_2 \in S} \sqrt{(f_{1,1} - f_{1,2})^2 + (f_{2,1} - f_{2,2})^2}$$

$$\sigma = 1 - \frac{\text{spread}(S)}{\text{max\\_possible\\_spread}}$$

- `max_possible_spread` was a **hardcoded constant** (`_EMPIRICAL_MAX_SPREAD = 35000.0`), calibrated from the 600-query evaluation's 95th-percentile spread
- σ → 0 = well-spread front; σ → 1 = full collapse

### Option 2 — Safety-A\* fallback injection
- If σ > threshold (initially **hardcoded `0.85`**) → inject a **Safety-A\* route**
- The fallback is [`a_star_safety_only()`](file:///c:/Desktop/CCBD%20Internship/Safe-Routing/Safe---Routing/src/router.py#L446-L509): single-objective search minimising `g_safe + 0.001 × g_time` (99.9% safety, 0.1% time as tiebreaker)
- Technically A\* but with **no admissible heuristic** (h=0), so effectively a **safety-weighted Dijkstra**
- The fallback route was added to the Pareto set if it offered a novel safety extreme

### Problem with this approach
- σ was only available **after** running the expensive NAMOA\* — you've already paid the full latency cost
- The hardcoded `_EMPIRICAL_MAX_SPREAD` was city-specific and went stale when weight profiles changed
- No way to avoid the NAMOA\* cost on saturated queries

> [!WARNING]
> **Paper status:** The Option 1+2 names and this intermediate architecture are **NOT in the paper**. The paper jumps directly to the Twin-Probe design. The Safety-A\* function still exists in the codebase but is **not called** in the v2.0 flow. The paper's fallback is the **probe route injection** (not a separate A\*). **Consider adding this as a "Design Evolution" paragraph if you want to show the methodological journey.**

---

## Pivot 3: Adaptive σ Threshold (per TOD + per Mode)

**Commit:** `fd59585` — *"feat: adaptive sigma threshold + temporal decay for live crimes"*

### What changed
The hardcoded `σ > 0.85` threshold was replaced with **context-aware thresholds**:

| TOD | σ_thresh | Rationale |
|-----|----------|-----------|
| Twilight | 0.80 | Rush hour — trigger fallback **earlier** (more aggressive) |
| Day | 0.85 | Baseline |
| Night | 0.95 | Low crowd, deserted streets — trust NAMOA\* more |

Plus **per-mode offsets** (more vulnerable modes trigger sooner):

| Mode | Offset | Effective twilight thresh |
|------|--------|--------------------------|
| Pedestrian | −0.03 | 0.77 |
| Two-wheeler | −0.01 | 0.79 |
| Auto-rickshaw | ±0.00 | 0.80 |
| Car | +0.02 | 0.82 |

### Why
- A single fixed threshold was too conservative at twilight (collapse happened at σ ≈ 0.75–0.80) and too aggressive at night (where NAMOA\* naturally produces good fronts)
- Vulnerable modes (pedestrians) need fallback more urgently than enclosed vehicles

> [!IMPORTANT]
> **Paper status:** ✅ **Fully documented** in Eq. 11 and surrounding text. The exact thresholds and mode offsets are in the paper (§4, Phase 3). Future work mentions *"replacing the fixed 0.85 cutoff with a per-city threshold learned from historical traffic variance data."*

---

## Pivot 4: Predictive σ + Adaptive ε + Parallel Fallback

**Commit:** `9b89151` — *"perf: latency fixes 1-4 (cache + parallel fallback + epsilon + predictor)"*

This was the most complex intermediate iteration, bundling four latency fixes:

### Fix 1 — LRU Route Cache
- 500-entry cache with 6h TTL for repeat queries (~0ms on hit)

### Fix 2 — Parallel Fallback Thread
- Pre-launch the Safety-A\* fallback in a **parallel thread alongside NAMOA\*** so the fallback result is ready immediately if σ > threshold
- Goal: always finish in `4.8s` regardless of whether fallback is needed

### Fix 3 — Logistic Regression σ Predictor (`train_saturation_predictor.py`)
- Trained on 599 query results to **predict** σ **before** running NAMOA\*
- Features: TOD, mode, OD distance, traffic multiplier, time-of-day
- If predicted σ was high → use a **tighter ε** for the NAMOA\* pass, trying to avoid collapse
- This is the **"Predictive sigma model"** referenced in the [`tsa_router.py` docstring](file:///c:/Desktop/CCBD%20Internship/Safe-Routing/Safe---Routing/scripts/tsa_router.py#L8-L10): *"It replaces the 'Predictive' sigma model with a 'Probing' model"*

### Fix 4 — ε tuning
- Changed ε from `0.001` → `0.01` and time limit from `10s` → `7s` to reduce per-fallback latency

### Why this approach failed
**Commit `c19cd29`** — *"fix: remove parallel thread (GIL regression). Fix4+Fix1 sufficient"*

- Python's **GIL** (Global Interpreter Lock) caused the parallel thread to actually **slow down** the primary NAMOA\* thread rather than running independently
- The predictor had non-trivial prediction error — a wrong σ prediction meant either running NAMOA\* with too loose ε (collapse) or too tight ε (wasted computation)
- Fell back to just Fix 1 (cache) + Fix 4 (ε tuning) as "sufficient"

> [!WARNING]
> **Paper status:** The predictive σ model, parallel fallback thread, and GIL regression are **NOT in the paper at all**. These are tried-and-rejected intermediate steps. The paper presents the Twin-Probe as if it was the first saturation-aware solution. **Could be valuable as a "Design Rationale" or "Approaches Considered" paragraph** to justify why the Twin-Probe was necessary — prediction was unreliable, parallelism didn't work, so you needed a fast exact probe.

---

## Pivot 5: Bidirectional NAMOA\* (Tried and Reverted)

**Commits:** `5595148` (feat), `c8a62e9` (revert)

### What was tried
- Implemented **bidirectional (meet-in-the-middle) NAMOA\*** in [`bidir_namoa.py`](file:///c:/Desktop/CCBD%20Internship/Safe-Routing/Safe---Routing/src/bidir_namoa.py) — search from both source and target simultaneously
- Goal: halve the search space and labels expanded

### Why it was reverted
- *"bidir NAMOA\* slower than unidir"* — on the dense Bengaluru graph, the overhead of maintaining two open sets and checking for meeting conditions exceeded the savings
- `bidir_namoa.py` still exists in the codebase but `bidirectional=False` is the default

> [!NOTE]
> **Paper status:** **Not mentioned.** This is a dead-end experiment. Could be cited in a "Limitations/Future Work" section as a direction explored. The paper currently uses only unidirectional NAMOA\*.

---

## Pivot 6: BBox Filter + Live Cache ("TSA-NAMOA\* v2.8")

**Commit:** `78fa373` — *"feat: TSA-NAMOA\* v2.8 BBox filter + live cache + 600-query evaluation results"*

### What was added

| Fix | Description | Impact |
|-----|-------------|--------|
| **Adaptive Ellipse BBox** | Rectangular pre-filter (<1ms) + Haversine ellipse. Reduces search graph from 46,428 → ~8,000 nodes | ~5× speedup |
| **Live Factor Cache** | Eager pre-fetch: TomTom every 3 min, OWM every 30 min | 0ms API overhead per query |
| **Safety-A\* on G_sub** | Fallback runs on pruned subgraph, not full city | 0.4s vs ~2s previously |
| **`math.asin` domain protection** | `min(1.0, max(0.0, sqrt(a)))` in Haversine | Prevents `ValueError` on FP edge cases |

### 600-query results at this point
- TSA vs plain NAMOA\*: **+2.15% mean safety delta**
- Fallback rate: 423/590 = 71.7%
- NAMOA\* latency: 4.31s → TSA-NAMOA\* latency: 11.33s (within 15s hard timeout)

### Why this was eventually removed
The BBox filter was rendered unnecessary by the Twin-Probe short-circuit (Pivot 7) — if 33% of queries skip NAMOA\* entirely, the subgraph pruning is less impactful and adds complexity.

> [!WARNING]
> **Paper status:** BBox is **explicitly removed** — commit `295d70e` *"refactor: remove ALT and BBox, introduce ACR"*. The paper does NOT mention BBox at all. This is another tried-and-superseded approach.

---

## Pivot 7: ALT Landmark Heuristic (Tried and Dropped)

**Commits:** `4978592` (added), `295d70e` (removed)

### What was tried
- Integrated **ALT (A\*, Landmarks, Triangle Inequality)** heuristic with K=16 pre-computed landmarks
- Combined heuristic: `h = max(h_time, h_ALT)` tightened the NAMOA\* search bound
- Full 600-query evaluation with ALT completed + 8 landmark `.pkl` files generated

### Why it was dropped
From the [paper, line 411](file:///c:/Desktop/CCBD%20Internship/Safe-Routing/Safe---Routing/ceus_paper(1).tex):

> *"once the Twin-Probe short-circuit was in place its precomputation and storage overhead no longer translated into a net latency gain, so we dropped it in the v2.0 latency-focused release in favour of the lighter Euclidean-only pair, which still reduces label expansions by roughly 40%"*

### What replaced it
Euclidean-only heuristic: `h_time = d_Eucl / v_max`, `h_safety = 0`. Negligible precomputation cost, still 40% label reduction.

> [!IMPORTANT]
> **Paper status:** ✅ **Documented** — the paper explicitly says ALT was tried and dropped (§4, one paragraph). This IS in the paper.

---

## Pivot 8: 🏆 Twin-Probe Architecture (THE Major Pivot — v2.0)

**Commit:** `1736f0f` — *"Upgrade TSA-NAMOA\* to v2.0 Twin-Probe Architecture and add evaluate_tsa_live.py"*

This is the architecture described in the paper. It replaced ALL previous approaches.

### The core insight
The Predictive σ model (Pivot 4) was **conditional** — it could be wrong, requiring re-runs or fallbacks. Probes are **unconditional** — they always run, always produce useful extreme routes, and give you exact σ.

From [`tsa_router.py` docstring](file:///c:/Desktop/CCBD%20Internship/Safe-Routing/Safe---Routing/scripts/tsa_router.py#L19-L22):
> *"Benefits over v1.0: Zero prediction error (100% accurate sigma every time), Massive latency reduction for saturated queries, Single NAMOA\* pass (no re-run with tighter epsilon)"*

### The 5-Phase Architecture

```
Phase 1 → Twin Probes (two fast bidirectional Dijkstra)
Phase 2 → Pareto Saturation Detection (σ via EMA)
Phase 3 → Short-Circuit Decision (σ > τ_thresh?)
Phase 4 → Adaptive Epsilon NAMOA* (ε(τ,σ))
Phase 5 → Knee-Point Selection (α=0.4)
```

#### Phase 1 — Twin Probes
- **Probe 1 (Time-Optimal):** Bidirectional Dijkstra on `edge_time_cost` → P_time (~0.05s)
- **Probe 2 (Safety-Optimal):** Bidirectional Dijkstra on `edge_safe_cost + dynamic_safe_delta` → P_safe (~0.3s)
- Both walk the path to compute BOTH objectives (g_time AND g_safe)
- Uses NetworkX's optimized `bidirectional_dijkstra()` — not NAMOA\*, just single-objective

#### Phase 2 — σ via EMA (Self-Calibrating)
Replaced the hardcoded `_EMPIRICAL_MAX_SPREAD = 35000.0` with an **Exponential Moving Average**:

$$\text{spread} = \sqrt{(g_t^{\text{safe}} - g_t^{\text{time}})^2 + (g_s^{\text{time}} - g_s^{\text{safe}})^2}$$

$$\sigma = \max\!\left(0,\; 1 - \frac{\text{spread}}{\text{EMA}[\text{tod}]}\right)$$

- `α = 0.2` (adapts in ~10 queries)
- `seed = 400.0` (initial estimate, washes out quickly)
- State persisted to `data/ema_probe_state.json`
- **No hardcoded constants** — works on any city/graph

#### Phase 3 — Short-Circuit
If σ > τ_thresh (adaptive per TOD + mode, from Pivot 3):
- **Return probe routes directly**, skip NAMOA\* entirely
- Short-circuit rate: **33.3% overall** (37.9% twilight, 34.7% day, 27.4% night)

#### Phase 4 — Adaptive ε NAMOA\*
When short-circuit doesn't trigger:

$$\varepsilon(\tau, \sigma) = \varepsilon_{\text{base}}(\tau) \times \max(0.4,\; 1 - \sigma \times 0.6)$$

- σ=0.0: ε = ε_base (standard, 0.005/0.003)
- σ=0.5: ε = 0.7 × ε_base (tighter)
- σ=1.0: ε = 0.4 × ε_base (floor, much tighter)
- Guarantees: ε(τ,σ) ≤ ε_base(τ) always → **never worse solution quality than standard NAMOA\***

#### Phase 5 — Knee-Point Selection
Safety-biased weighted Chebyshev distance with α=0.4 (was 0.5 equal weight → changed to bias toward safety).

### Key properties
- **Subsumption:** Setting σ=0 recovers standard NAMOA\* exactly
- **ε-Optimality:** Every route satisfies ε(τ,σ)-dominance
- **Zero worst-case failure:** TRISP min ACR = 0.00% (never loses to Dijkstra)

> [!IMPORTANT]
> **Paper status:** ✅ **This IS the paper's main contribution.** Fully documented across §4 (Algorithm), §5 (Evaluation), with Theorems 1–2. The five phases, all equations, and all thresholds are in the paper.

---

## Pivot 9: Remove ALT + BBox, Introduce ACR Metric

**Commit:** `295d70e` — *"refactor: remove ALT and BBox, introduce ACR safety metrics, and update evaluations"*

### Removals
- **ALT landmark heuristic** — precomputation + storage overhead no longer worth it with Twin-Probe
- **Adaptive Ellipse BBox filter** — subgraph pruning unnecessary with short-circuit skipping 33% of NAMOA\* entirely

### Addition: ACR (Absolute Cost Reduction)
Replaced percentage-based safety gain with:

$$\text{ACR}(\%) = \frac{B1_{\text{safety\_cost}} - \text{Model}_{\text{safety\_cost}}}{B1_{\text{safety\_cost}}} \times 100$$

**Why:** Percentage metrics were misleading in dense traffic. ACR measures raw reduction vs Dijkstra baseline.

> [!IMPORTANT]
> **Paper status:** ✅ **ACR is the primary metric in the paper** (all results tables use it). The ALT removal is documented (one paragraph in §4). BBox removal is NOT mentioned (it was never in the paper to begin with).

---

## Pivot 10: Rebranding to TRISP + Final Paper Architecture

**Commits:** `c7472e2` (rename to CRISP), `0f93b8d` (correct TSA acronym), then paper submission

### Name evolution
| Stage | Name | Acronym |
|-------|------|---------|
| Initial | Vigilant Minds V2.7b | — |
| Rename 1 | CRISP v1.0 | (not expanded in commits) |
| Rename 2 | TSA-NAMOA\* | Traffic-Saturation-Adaptive → Temporal Safety-Adaptive |
| **Final** | **TRISP** | **Twin-probe Real-time Infrastructure-aware Safe Pathfinding** |

### 4-Baseline Evaluation Framework (paper version)
| Baseline | Description | ε | Factors |
|----------|-------------|---|---------|
| B1 (Dijkstra) | Pure travel time | — | 0 |
| B2 (Standard NAMOA\*) | Fixed ε, Euclidean heuristic, full graph | 0.005 | 8 |
| B3 (5-Factor Literature) | NAMOA\* with 5 factors (no coverage/police/hospital) | 0.005 | 5 |
| **TRISP (Ours)** | Twin-Probe + adaptive ε + short-circuit | adaptive | 8 |

### Paper Results (4,200 queries: 200 OD × 3 TOD × 7 runs)

| TOD | TRISP ACR | B2 ACR | B3 ACR | TRISP min | B3 min |
|-----|-----------|--------|--------|-----------|--------|
| Day | **+2.56%** | +2.50% | +1.65% | **0.00%** | −16.09% |
| Twilight | **+2.32%** | +2.28% | +1.47% | **0.00%** | −14.42% |
| Night | **+1.28%** | +1.24% | +0.64% | **0.00%** | −12.70% |
| **Overall** | **+2.05%** | +2.01% | +1.25% | **0.00%** | **−16.09%** |

Key breakthrough: **TRISP is FASTER than both baselines** (previously 3–4× slower):

| TOD | TRISP | B2 (NAMOA\*) | B3 (5F) |
|-----|-------|-------------|---------|
| Day | **1.753s** | 1.811s | 1.949s |
| Twilight | **0.857s** | 0.942s | 0.909s |
| Night | 0.901s | **0.844s** | 1.077s |

Pareto collapse elimination:

| Metric | B2 (NAMOA\*) | TRISP |
|--------|-------------|-------|
| Collapses to 1 route | 49.6–62.7% | **0.0%** |
| Mean front size | 1.92 | **2.86** |

---

## Summary: The Complete Algorithmic Journey

```mermaid
graph TD
    A["Phase 0: Fixed ε NAMOA*<br/>ε=0.005/0.003 static<br/>❌ Collapse at twilight 62.7%"] --> B
    B["Pivot 1: Weight Rebalancing<br/>↓ traffic weight, ↑ crime weight<br/>⚠️ Reduced but didn't eliminate collapse"] --> C
    C["Pivot 2: Post-hoc σ + Safety-A* Fallback<br/>Run NAMOA* → compute σ → inject fallback if σ>0.85<br/>❌ Latency cost already paid"] --> D
    D["Pivot 3: Adaptive σ Threshold<br/>0.80 twi / 0.85 day / 0.95 night + mode offsets<br/>✅ Better triggers, still post-hoc"] --> E
    E["Pivot 4: Predictive σ + Parallel Fallback<br/>Logistic regression predicts σ before NAMOA*<br/>Parallel thread runs Safety-A* alongside<br/>❌ GIL regression, prediction errors"] --> F
    F["Pivot 5: Bidirectional NAMOA*<br/>Meet-in-the-middle search<br/>❌ Slower than unidirectional on dense graph"] --> G
    G["Pivot 6: BBox + Live Cache (v2.8)<br/>Adaptive ellipse prunes 46k→8k nodes<br/>⚠️ Worked but complex, superseded"] --> H
    H["Pivot 7: ALT Landmark Heuristic<br/>K=16 landmarks, triangle inequality<br/>❌ Precomputation overhead not worth it with short-circuit"] --> I
    I["Pivot 8: 🏆 Twin-Probe (v2.0)<br/>Two Dijkstra probes → exact σ → short-circuit 33%<br/>→ adaptive ε → single NAMOA* pass<br/>✅ THE architecture"] --> J
    J["Pivot 9: Remove ALT+BBox, Add ACR<br/>Simplify to essentials<br/>✅ Cleaner, faster"] --> K
    K["Pivot 10: TRISP Paper<br/>4,200 queries, 4 baselines<br/>+2.05% ACR, 0% worst case, <2s latency"]

    style A fill:#ff6b6b,color:#fff
    style I fill:#51cf66,color:#fff
    style K fill:#339af0,color:#fff
```

---

## Paper Coverage Matrix

| Pivot | In Paper? | Section | Notes |
|-------|-----------|---------|-------|
| Phase 0 (Fixed ε baseline) | ✅ | B2 baseline, §5 | Documented as the baseline being compared against |
| Pivot 1 (Weight rebalancing) | ⚠️ Implicit | Tab A1 | Weights shown but the **reason** for rebalancing (traffic-induced collapse) not explicitly called out as a design decision |
| Pivot 2 (Post-hoc σ + Safety-A\*) | ❌ | — | Not mentioned. The `a_star_safety_only()` function still exists in code but isn't called in v2.0 |
| Pivot 3 (Adaptive σ threshold) | ✅ | §4 Phase 3, Eq 11 | Fully documented with exact values |
| Pivot 4 (Predictive σ + parallel fallback) | ❌ | — | Not mentioned. The logistic regression predictor, parallel thread, and GIL regression are all undocumented |
| Pivot 5 (Bidirectional NAMOA\*) | ❌ | — | Not mentioned. `bidir_namoa.py` exists but disabled |
| Pivot 6 (BBox filter + live cache) | ❌ | — | Removed before paper. Live cache may still be active |
| Pivot 7 (ALT heuristic) | ✅ | §4 ¶1 | One paragraph explicitly says it was tried and dropped |
| Pivot 8 (Twin-Probe) | ✅ | §4 (core) | **The main contribution** — fully documented |
| Pivot 9 (ACR metric) | ✅ | §5 (all tables) | Primary evaluation metric |
| Pivot 10 (TRISP branding) | ✅ | Title, throughout | Consistent naming |

> [!CAUTION]
> **What to add to the paper (recommended):**
> 1. **Design Rationale paragraph (§4 or §3):** Briefly mention that predictive σ was tried first (logistic regression on 599 queries) but abandoned because (a) prediction error led to wrong ε choices, and (b) Python GIL prevented effective parallel fallback. This motivates WHY the Twin-Probe is the right answer — it gives **exact** σ with **zero prediction error** at the cost of two fast Dijkstra probes.
> 2. **Weight rebalancing note (§3 or §4):** Mention that the original weight profiles had high traffic weights that amplified the TomTom congestion multiplier's effect on `C_safety`, and that rebalancing crime to be the primary factor was a prerequisite for effective Pareto diversity.
> 3. **Approaches considered (§4 or Appendix):** A brief enumeration of the approaches tried and rejected — bidirectional NAMOA\* (slower), BBox subgraph pruning (superseded by short-circuit), ALT heuristic (already documented), predictive σ (unreliable). This shows thorough engineering and strengthens the contribution claim.

---

## Key Equations (Final State, as in Paper)

| Eq | Formula | Where |
|----|---------|-------|
| σ (saturation) | $\sigma = \max(0,\; 1 - \text{spread} / \text{EMA}[\text{tod}])$ | Eq 10 |
| σ_thresh | $\tau_{\text{thresh}} = \{0.80_{\text{twi}}, 0.85_{\text{day}}, 0.95_{\text{night}}\} + \text{mode\_offset}$ | Eq 11 |
| ε (adaptive) | $\varepsilon(\tau, \sigma) = \varepsilon_{\text{base}}(\tau) \cdot \max(0.4,\; 1 - \sigma \cdot 0.6)$ | Eq 12 |
| ε_base | $\varepsilon_{\text{base}} = \{0.005_{\text{day/twi}}, 0.003_{\text{night}}\}$ | Eq 13 |
| Knee-point | Safety-biased Chebyshev, $\alpha = 0.4$ | Eq 14 |
