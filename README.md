# Nearly Real-Time Safe Routing for Indian Urban Streets

## Current manuscript and project documents

The current CEUS manuscript is available as [editable LaTeX](trisp_ceus_revised.tex) and [Word](trisp_ceus_revised.docx). The LaTeX source uses the bibliography and figure directories at the project root.

- [Previous manuscript drafts and PDF exports](docs/manuscript-history/)
- [Architecture and original problem statement](docs/project/)
- [Research notes, audits and diagnostic guide](docs/research-notes/)
- [Benchmark results](data_trisp/) and [background papers](research/)

## Historical project overview

### A Crime-Aware Bi-Objective Framework with Adaptive Pareto Saturation Detection

[![IEEE Access](https://img.shields.io/badge/Paper-IEEE%20Access-blue)](https://ieeeaccess.ieee.org/)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-green)](https://python.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow)](LICENSE)

> **CRISP v1.0** — Bi-objective pedestrian route planner that jointly minimises travel distance and crime risk for Indian urban environments, with near-real-time RSS intelligence via Mistral-7B LLM.

---

## 📋 Overview

Urban navigation systems optimise for speed, not safety — creating a critical gap for pedestrians in high-crime zones. This framework:

- Ingests **1,259 Karnataka Police FIR records** (2023) and **live RSS crime feeds**
- Extracts locations via **Mistral-7B Instruct** (4-bit GGUF, zero-shot)
- Computes **8-factor spatiotemporal safety edge weights** using network-distance KDE
- Routes via **TSA-NAMOA\*** — Temporal Safety-Adaptive Non-dominated Multi-Objective A\* with ALT landmarks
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

### 🤖 LLM Crime Intelligence Setup (Ollama)

1. **Install and Start Ollama**:
   * Download and install [Ollama](https://ollama.com).
   * Ensure Ollama is running (`ollama serve` or via the desktop app).

2. **Pull Your Preferred Model**:
   ```bash
   # Recommended default (4-bit quantized Mistral 7B)
   ollama pull mistral:7b-instruct-v0.3-q4_0

   # Or standard mistral
   ollama pull mistral

   # Lightweight alternative
   ollama pull llama3.2
   ```

3. **Configure the Model**:
   Set your model in `.env` (or via environment variables):
   ```env
   OLLAMA_URL=http://localhost:11434
   OLLAMA_MODEL=mistral:7b-instruct-v0.3-q4_0
   ```
   > **Note:** If Ollama is offline or the specified model is not found, the pipeline **automatically falls back** to the built-in Regex & Gazetteer rule extractor without failing.

---

## 🚀 Reproduction & Daily Pipeline

### 🔄 1. Daily Rebuild Pipeline (Run Nightly ~11:00 PM – 11:30 PM IST)

Run these 3 commands sequentially to ingest fresh crimes, apply temporal & spatial decay, and synchronize graphs:

```bash
# Step 1: Fetch and extract live RSS crime feeds via Ollama LLM
python scripts/fetch_live_crimes.py

# Step 2: Rebuild 8-Factor Graph with temporal decay exp(-λt) and road-network Gaussian spatial decay
python scripts/crime_graph_rebuild.py

# Step 3: Synchronize the 5-Factor Literature Baseline Graph
python scripts/build_5factor_graph.py
```

---

### ⏱️ 2. Real-Time Multi-TOD Evaluation (`evaluate_tsa_live.py`)

Run the live evaluation across the 3 Times of Day (TODs). The script queries live TomTom Traffic and OpenWeatherMap APIs, runs all 4 routing algorithms (B1 Dijkstra, B2 Standard NAMOA*, B3 5-Factor Baseline, and proposed CRISP TSA-NAMOA* v2.0), and saves query details to `data/tsa_live_results_{tod}_{dow}.json`:

```bash
# ☀️ Day Evaluation (Recommended window: 11:00 AM – 12:00 PM IST)
python scripts/evaluate_tsa_live.py --tod day

# 🌆 Twilight Evaluation (Recommended window: 5:30 PM – 6:30 PM IST)
python scripts/evaluate_tsa_live.py --tod twilight

# 🌙 Night Evaluation (Recommended window: 11:00 PM – 11:30 PM IST)
python scripts/evaluate_tsa_live.py --tod night
```

* **Auto-detection**: If you omit `--tod` and `--dow`, the script automatically detects the current TOD and day of week from your system clock:
  ```bash
  python scripts/evaluate_tsa_live.py
  ```
* **Dry-run**: Test the first 10 queries only:
  ```bash
  python scripts/evaluate_tsa_live.py --dry-run
  ```

---

### 📊 3. Statistical Analysis & Validation
```bash
# Offline benchmark evaluation on fixed OD pairs
python scripts/evaluate_tsa.py

# Statistical significance tests
python scripts/tsa_chi_square.py     # Chi-square tests
python scripts/tsa_wilcoxon.py       # Wilcoxon signed-rank tests
python scripts/tsa_lozo_cv.py        # LOZO cross-validation
```

### 📈 4. Generate Figures and Route Maps
```bash
python scripts/generate_tsa_figures.py
python scripts/generate_tsa_route_map.py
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
