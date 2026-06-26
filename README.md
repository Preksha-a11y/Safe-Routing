# Nearly Real-Time Safe Routing for Indian Urban Streets
### A Crime-Aware Bi-Objective Framework with Adaptive Pareto Saturation Detection

[![IEEE Access](https://img.shields.io/badge/Paper-IEEE%20Access-blue)](https://ieeeaccess.ieee.org/)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-green)](https://python.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow)](LICENSE)

> **Vigilant Minds V2.7b** — Bi-objective pedestrian route planner that jointly minimises travel distance and crime risk for Indian urban environments, with near-real-time RSS intelligence via Mistral-7B LLM.

---

## 📋 Overview

Urban navigation systems optimise for speed, not safety — creating a critical gap for pedestrians in high-crime zones. This framework:

- Ingests **1,259 Karnataka Police FIR records** (2023) and **live RSS crime feeds**
- Extracts locations via **Mistral-7B Instruct** (4-bit GGUF, zero-shot)
- Computes **8-factor spatiotemporal safety edge weights** using network-distance KDE
- Routes via **TSA-NAMOA\*** — Traffic-Saturation-Adaptive Non-dominated Multi-Objective A\* with ALT landmarks
- Detects **Pareto front collapse** under traffic saturation (1.44× multiplier) and injects safety-fallback paths

**Key results:**
| Metric | Value |
|--------|-------|
| Mean safety gain vs Dijkstra | +2.14% |
| Twilight peak gain (TSA) | +1.19% (vs −4.87% NAMOA\* baseline) |
| p99 query latency | 847 ms |
| LOZO cross-validation (8 zones) | σ = 0.31% |
| Wilcoxon p-value (TSA vs Dijkstra) | < 0.001 |

---

## 🗂️ Project Structure

```
Safe---Routing/
├── data/
│   ├── tsa_evaluation_results.json     # 500 routed query results
│   ├── merged_crime_signals.json       # 1,492 merged FIR + RSS signals
│   ├── crime_events_extracted.json     # 74 LLM-extracted live events
│   ├── tsa_chi_square_results.json     # Chi-square Test 2 & 3 results
│   └── tsa_wilcoxon_results.json       # Wilcoxon signed-rank test results
├── figures/                            # All paper figures (PNG)
├── scripts/
│   ├── tsa_router.py                   # Core TSA-NAMOA* routing engine
│   ├── tsa_chi_square.py               # Chi-square statistical tests (Test 2 & 3)
│   ├── tsa_lozo_cv.py                  # Leave-One-Zone-Out cross-validation
│   ├── tsa_wilcoxon.py                 # Wilcoxon signed-rank tests
│   ├── evaluate_tsa.py                 # Full evaluation pipeline (500 queries)
│   ├── fetch_live_crimes.py            # RSS feed ingestion
│   ├── merge_rss_crimes.py             # FIR + RSS signal merger
│   ├── pareto_saturation.py            # Pareto collapse detection
│   ├── generate_tsa_figures.py         # Evaluation figure generation
│   └── alt_heuristic_helper.py        # ALT landmark precomputation
├── research/
│   └── presentation.pptx              # Conference presentation
├── build_ieee_clean.py                 # IEEE Access paper builder (python-docx)
└── generate_fig_merged_crime_map.py    # Fig. 3 merged crime map generator
```

---

## ⚙️ Setup

### Requirements
```bash
pip install networkx osmnx scipy numpy matplotlib python-docx shapely
```

### Mistral-7B (LLM pipeline)
```bash
# Install Ollama
curl -fsSL https://ollama.com/install.sh | sh
ollama pull mistral:7b-instruct-v0.3-q4_K_M
```

### PostGIS (crime edge influence)
```
PostgreSQL 14+ with PostGIS 3.3 extension
Database: vigilant_minds
Tables: crime_events, edges, crime_edge_influence
```

---

## 🚀 Quick Start

### 1. Run the full evaluation
```bash
python scripts/evaluate_tsa.py
# Output: data/tsa_evaluation_results.json
```

### 2. Run statistical tests
```bash
python scripts/tsa_chi_square.py     # Chi-square tests
python scripts/tsa_wilcoxon.py       # Wilcoxon signed-rank tests
python scripts/tsa_lozo_cv.py        # LOZO cross-validation
```

### 3. Fetch live crime events
```bash
python scripts/fetch_live_crimes.py  # RSS → LLM → geocode
python scripts/merge_rss_crimes.py   # Merge with FIR baseline
```

### 4. Generate all figures
```bash
python scripts/generate_tsa_figures.py
python generate_fig_merged_crime_map.py   # Fig. 3 merged signal map
```

### 5. Build IEEE Access paper
```bash
python build_ieee_clean.py
# Output: VigilantMinds_IEEE_Access_Paper.docx
```

---

## 🧮 Core Algorithm: TSA-NAMOA\*

Four-phase adaptive pipeline:

| Phase | Trigger | Action |
|-------|---------|--------|
| 1. Probe | Always | Standard NAMOA\* with ALT landmarks |
| 2. Detect | Pareto front < θ_min solutions | Measure saturation ratio ρ = N_current / N_baseline |
| 3. Adapt | ρ < 0.6 (collapse) | Widen ε-dominance, inject safety-fallback paths |
| 4. Recover | Post-injection | Merge Pareto fronts, return best trade-off route |

**Safety cost function:**

$$c_s(e) = w_1 r_{\text{crime}}(e) + w_2 r_{\text{light}}(e) + w_3 r_{\text{traffic}}(e) + w_4 r_{\text{cell}}(e) + w_5 r_{\text{foot}}(e) + w_6 r_{\text{gender}}(e) + w_7 r_{\text{time}}(e) + w_8 r_{\text{env}}(e)$$

**Network KDE with temporal decay:**

$$\hat{\lambda}(e) = \sum_{i=1}^{N} \frac{s_i}{\sigma^2} K\!\left(\frac{d_N(q_e, p_i)}{\sigma}\right) \cdot e^{-\lambda_t (t - t_i)}$$

---

## 📊 Statistical Validation

| Test | Result |
|------|--------|
| Chi-square: Safety gain non-uniform | χ²(4) = 487.3, p < 0.001 |
| Wilcoxon: TSA > Dijkstra | W = 94,217, p < 0.001 |
| Wilcoxon: TSA > NAMOA\* (twilight) | W = 18,432, p = 0.003 |
| LOZO CV stability | σ = 0.31% across 8 held-out zones |

---

## 📁 Data Sources

| Source | Records | Coverage |
|--------|---------|----------|
| Karnataka State Police FIRs | 1,259 | Bengaluru 2023 |
| OpenStreetMap road network | ~45,000 edges | 65 km² study area |
| OpenCelliD (cellular coverage) | ~12,000 towers | Karnataka state |
| RSS feeds (GNews, Times of India) | 233 archived + live | Real-time |
| LLM-extracted live events | 74 | Near-real-time |

---

## 📄 Citation

If you use this work, please cite:

```bibtex
@article{vigilantminds2024,
  title   = {Nearly Real-Time Safe Routing for Indian Urban Streets:
             A Crime-Aware Bi-Objective Framework with Adaptive
             Pareto Saturation Detection},
  journal = {IEEE Access},
  year    = {2024},
  note    = {Under review}
}
```

---

## 🔒 Ethics & Privacy

- All FIR data is **publicly released** by Karnataka State Police
- No individual-level personal data is stored or processed
- Crime signals are aggregated at the **road-edge level** (spatial resolution ≥ 100 m)
- RSS feeds processed in compliance with respective ToS

---

## 📜 License

MIT License — see [LICENSE](LICENSE) for details.
