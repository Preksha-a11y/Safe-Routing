"""
generate_trisp_flowchart.py — Generate Publication-Quality Figure 3: TRISP (8F) Flowchart
==========================================================================================
TRISP Journal v2.0 | Q2 Publication Level 5-Phase Algorithm Architecture Flowchart

Outputs: figures_trisp/fig03_trisp_flowchart.png (300 DPI)
"""

import os, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as patches
from matplotlib.patches import FancyBboxPatch

# Output directory
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(_ROOT, "figures_trisp")
os.makedirs(OUT_DIR, exist_ok=True)
OUT_FILE = os.path.join(OUT_DIR, "fig03_trisp_flowchart.png")

def create_flowchart():
    fig, ax = plt.subplots(figsize=(20, 11.5), dpi=300)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 100)
    ax.axis("off")

    fig.patch.set_facecolor("#FFFFFF")
    ax.set_facecolor("#FFFFFF")

    # Color Palette (Publication Q2 Standard)
    C_HEADER_BG = "#0F172A"   # Deep slate navy
    C_INPUT_BG  = "#F8FAFC"   # Light slate
    C_INPUT_BD  = "#64748B"   # Slate border
    
    PHASE_STYLES = [
        {"bg": "#F0FDF4", "bd": "#16A34A", "banner": "#15803D", "accent": "#DCFCE7", "name": "Phase 1: Twin-Probe Dijkstra"},
        {"bg": "#FAF5FF", "bd": "#9333EA", "banner": "#7E22CE", "accent": "#F3E8FF", "name": "Phase 2: Saturation Detection"},
        {"bg": "#FFFBEB", "bd": "#D97706", "banner": "#B45309", "accent": "#FEF3C7", "name": "Phase 3: Short-Circuit Decision"},
        {"bg": "#EFF6FF", "bd": "#2563EB", "banner": "#1D4ED8", "accent": "#DBEAFE", "name": "Phase 4: Adaptive NAMOA*"},
        {"bg": "#ECFDF5", "bd": "#059669", "banner": "#047857", "accent": "#D1FAE5", "name": "Phase 5: Knee Selection & Output"},
    ]

    # ── 1. Top Main Header Banner ──────────────────────────────────────────
    header_box = FancyBboxPatch((2, 92.0), 96, 6.8, boxstyle="round,pad=0.5,rounding_size=1.0",
                                facecolor=C_HEADER_BG, edgecolor="#334155", linewidth=1.5)
    ax.add_patch(header_box)
    
    ax.text(50, 96.0, "TRISP (8F): Twin-Probe Real-Time Infrastructure-Aware Safe Pathfinding",
            ha="center", va="center", color="#FFFFFF", fontsize=15.0, fontweight="bold", fontfamily="sans-serif")
    ax.text(50, 93.3, "Five-Phase Saturation-Aware Bi-Objective Optimization Architecture with Dynamic Short-Circuit Bypass",
            ha="center", va="center", color="#94A3B8", fontsize=10.2, fontfamily="sans-serif")

    # ── 2. Inputs Ribbon (Spanning top) ────────────────────────────────────
    in_box = FancyBboxPatch((2, 82.0), 96, 8.5, boxstyle="round,pad=0.4,rounding_size=0.8",
                            facecolor=C_INPUT_BG, edgecolor=C_INPUT_BD, linewidth=1.2)
    ax.add_patch(in_box)

    ax.text(3.5, 88.0, "SYSTEM INPUTS & DYNAMIC CONTEXT FEEDS:", 
            fontsize=9.2, fontweight="bold", color="#1E293B", va="center")
    
    # 4 Input Pill Badges
    p_w, p_h = 22.2, 5.2
    p_y = 82.8
    badges = [
        ("Query OD Pair", "Origin (s) & Destination (t)\nBBox-filtered subgraph G_sub", "#E2E8F0", "#334155"),
        ("User Context (TOD, Mode)", "TOD in {Day, Twilight, Night}\nMode in {Ped, 2W, Auto, Car}", "#E0F2FE", "#0369A1"),
        ("Live Dynamic Feeds", "TomTom Traffic Mult M_traffic\nOWM Rainfall r_weather", "#FEF3C7", "#92400E"),
        ("8-Factor Safety Graph", "Crime KDE, Light, OpenCelliD,\nPolice, Hospital, Crowd, Coupling", "#FCE7F3", "#9D174D")
    ]
    for idx, (title, sub, bg, txt) in enumerate(badges):
        bx = 3.5 + idx * 23.5
        badge_p = FancyBboxPatch((bx, p_y), p_w, p_h, boxstyle="round,pad=0.3,rounding_size=0.5",
                                 facecolor=bg, edgecolor="#94A3B8", linewidth=0.8)
        ax.add_patch(badge_p)
        ax.text(bx + p_w/2, p_y + 3.8, title, fontsize=8.2, fontweight="bold", color=txt, ha="center", va="center")
        ax.text(bx + p_w/2, p_y + 1.8, sub, fontsize=7.2, color="#1E293B", ha="center", va="center", linespacing=1.05)

    # ── 3. Five Phase Columns ──────────────────────────────────────────────
    col_w = 17.6
    col_gap = 2.0
    col_h = 58.0
    col_y = 21.5

    for i in range(5):
        cx = 2.0 + i * (col_w + col_gap)
        style = PHASE_STYLES[i]

        card = FancyBboxPatch((cx, col_y), col_w, col_h, boxstyle="round,pad=0.4,rounding_size=0.9",
                              facecolor=style["bg"], edgecolor=style["bd"], linewidth=1.5)
        ax.add_patch(card)

        banner = FancyBboxPatch((cx, col_y + col_h - 4.5), col_w, 4.5, boxstyle="round,pad=0.2,rounding_size=0.5",
                                facecolor=style["banner"], edgecolor=style["banner"])
        ax.add_patch(banner)
        ax.text(cx + col_w/2, col_y + col_h - 2.25, style["name"],
                color="#FFFFFF", fontsize=9.2, fontweight="bold", ha="center", va="center")

    # ── PHASE 1: Twin-Probe Dijkstra ───────────────────────────────────────
    c1_x = 2.0
    ax.text(c1_x + col_w/2, 72.8, "Parallel Bidirectional Dijkstra", fontsize=8.2, fontweight="bold", color="#15803D", ha="center")
    
    # Probe 1 Box (Time)
    p1_box = FancyBboxPatch((c1_x + 1.2, 59.0), col_w - 2.4, 12.0, boxstyle="round,pad=0.3,rounding_size=0.5",
                            facecolor="#FFFFFF", edgecolor="#16A34A", linewidth=1.0)
    ax.add_patch(p1_box)
    ax.text(c1_x + 2.0, 68.8, r"Probe 1: Time-Optimal ($P_{\mathrm{time}}$)", fontsize=7.8, fontweight="bold", color="#0F172A")
    ax.text(c1_x + 2.0, 66.2, r"$\min \sum C_{\mathrm{time}}(e)$", fontsize=8.2, color="#15803D")
    ax.text(c1_x + 2.0, 63.5, r"$\to (g_t^{\mathrm{time}},\, g_s^{\mathrm{time}})$", fontsize=7.8, color="#334155")
    ax.text(c1_x + 2.0, 60.8, "Latency: < 0.10 s (Fast)", fontsize=7.0, color="#64748B", style="italic")

    # Probe 2 Box (Safety)
    p2_box = FancyBboxPatch((c1_x + 1.2, 45.0), col_w - 2.4, 12.0, boxstyle="round,pad=0.3,rounding_size=0.5",
                            facecolor="#FFFFFF", edgecolor="#16A34A", linewidth=1.0)
    ax.add_patch(p2_box)
    ax.text(c1_x + 2.0, 54.8, r"Probe 2: Safety-Optimal ($P_{\mathrm{safe}}$)", fontsize=7.8, fontweight="bold", color="#0F172A")
    ax.text(c1_x + 2.0, 52.2, r"$\min \sum C_{\mathrm{safety}}(e, \mathrm{mode})$", fontsize=8.2, color="#15803D")
    ax.text(c1_x + 2.0, 49.5, r"$\to (g_t^{\mathrm{safe}},\, g_s^{\mathrm{safe}})$", fontsize=7.8, color="#334155")
    ax.text(c1_x + 2.0, 46.8, "Latency: ~ 0.30 s (Light)", fontsize=7.0, color="#64748B", style="italic")

    # Phase 1 Summary / Output
    out1_box = FancyBboxPatch((c1_x + 1.2, 23.5), col_w - 2.4, 19.5, boxstyle="round,pad=0.3,rounding_size=0.5",
                              facecolor="#DCFCE7", edgecolor="#16A34A", linewidth=0.8)
    ax.add_patch(out1_box)
    ax.text(c1_x + col_w/2, 40.5, "PROBE BOUNDS (2D):", fontsize=7.5, fontweight="bold", color="#166534", ha="center")
    ax.text(c1_x + 2.0, 37.0, r"$\bullet\ \mathrm{Time\ Range}: [g_t^{\mathrm{time}},\, g_t^{\mathrm{safe}}]$", fontsize=7.4, color="#0F172A")
    ax.text(c1_x + 2.0, 33.5, r"$\bullet\ \mathrm{Safe\ Range}: [g_s^{\mathrm{safe}},\, g_s^{\mathrm{time}}]$", fontsize=7.4, color="#0F172A")
    ax.text(c1_x + 2.0, 30.0, "Defines Ideal & Nadir points", fontsize=7.2, color="#1E293B")
    ax.text(c1_x + 2.0, 27.0, "Subsumption bound anchor", fontsize=7.2, color="#1E293B")
    ax.text(c1_x + 2.0, 24.5, "Zero I/O overhead (In-memory)", fontsize=6.8, color="#166534", style="italic")

    # ── PHASE 2: Saturation Detection ──────────────────────────────────────
    c2_x = c1_x + col_w + col_gap
    ax.text(c2_x + col_w/2, 72.8, "Objective Space Divergence", fontsize=8.2, fontweight="bold", color="#7E22CE", ha="center")

    # Spread Formula Box
    sp_box = FancyBboxPatch((c2_x + 1.2, 57.5), col_w - 2.4, 13.5, boxstyle="round,pad=0.3,rounding_size=0.5",
                            facecolor="#FFFFFF", edgecolor="#9333EA", linewidth=1.0)
    ax.add_patch(sp_box)
    ax.text(c2_x + 2.0, 68.8, "1. Euclidean Objective Spread:", fontsize=7.6, fontweight="bold", color="#0F172A")
    ax.text(c2_x + 2.0, 65.0, r"$\mathrm{spread} = \sqrt{\Delta g_t^2 + \Delta g_s^2}$", fontsize=8.2, color="#7E22CE")
    ax.text(c2_x + 2.0, 61.2, r"$\Delta g_t = g_t^{\mathrm{safe}} - g_t^{\mathrm{time}}$", fontsize=7.2, color="#475569")
    ax.text(c2_x + 2.0, 59.0, r"$\Delta g_s = g_s^{\mathrm{time}} - g_s^{\mathrm{safe}}$", fontsize=7.2, color="#475569")

    # EMA Normalization Box
    ema_box = FancyBboxPatch((c2_x + 1.2, 41.5), col_w - 2.4, 14.2, boxstyle="round,pad=0.3,rounding_size=0.5",
                             facecolor="#FFFFFF", edgecolor="#9333EA", linewidth=1.0)
    ax.add_patch(ema_box)
    ax.text(c2_x + 2.0, 53.2, "2. Self-Calibrating EMA Score:", fontsize=7.6, fontweight="bold", color="#0F172A")
    ax.text(c2_x + 2.0, 49.0, r"$\sigma = 1 - \frac{\mathrm{spread}}{\mathrm{EMA}_{\mathrm{spread}}(\mathrm{TOD})}$", fontsize=8.5, color="#7E22CE")
    ax.text(c2_x + 2.0, 45.2, r"$\sigma \in [0, 1]$ (Continuous Metric)", fontsize=7.2, fontweight="bold", color="#0F172A")
    ax.text(c2_x + 2.0, 42.8, "Self-tuning to graph topology", fontsize=6.8, color="#64748B", style="italic")

    # Gauge Meaning Box
    gauge_box = FancyBboxPatch((c2_x + 1.2, 23.5), col_w - 2.4, 16.2, boxstyle="round,pad=0.3,rounding_size=0.5",
                               facecolor="#F3E8FF", edgecolor="#9333EA", linewidth=0.8)
    ax.add_patch(gauge_box)
    ax.text(c2_x + col_w/2, 37.5, "SATURATION SPECTRUM:", fontsize=7.5, fontweight="bold", color="#6B21A8", ha="center")
    ax.text(c2_x + 2.0, 34.0, r"$\bullet\ \sigma \to 0$: Distinct trade-offs", fontsize=7.3, color="#0F172A")
    ax.text(c2_x + 2.0, 31.0, r"$\bullet\ \sigma \to 1$: Full Pareto collapse", fontsize=7.3, color="#991B1B", fontweight="bold")
    ax.text(c2_x + 2.0, 27.8, "Twilight Mean: sigma = 0.48", fontsize=7.2, color="#581C87")
    ax.text(c2_x + 2.0, 25.0, "Dynamic per-query adaptation", fontsize=6.8, color="#64748B", style="italic")

    # ── PHASE 3: Short-Circuit Decision ────────────────────────────────────
    c3_x = c2_x + col_w + col_gap
    ax.text(c3_x + col_w/2, 72.8, "Adaptive Context Threshold", fontsize=8.2, fontweight="bold", color="#B45309", ha="center")

    # Top Box: Threshold Formula
    thresh_box = FancyBboxPatch((c3_x + 1.2, 58.0), col_w - 2.4, 13.0, boxstyle="round,pad=0.3,rounding_size=0.5",
                                facecolor="#FFFFFF", edgecolor="#D97706", linewidth=1.0)
    ax.add_patch(thresh_box)
    ax.text(c3_x + 2.0, 69.0, r"1. Threshold $\tau_{\mathrm{thresh}}(\mathrm{TOD}, m)$:", fontsize=7.5, fontweight="bold", color="#0F172A")
    ax.text(c3_x + 2.0, 65.8, r"$\tau_{\mathrm{thresh}} = \tau_{\mathrm{base}}(\mathrm{TOD}) + \Delta\tau(m)$", fontsize=7.8, color="#B45309")
    ax.text(c3_x + 2.0, 63.0, r"$\tau_{\mathrm{base}}$: Twi: 0.80 | Day: 0.85 | Ngt: 0.95", fontsize=6.8, color="#475569")
    ax.text(c3_x + 2.0, 60.5, r"$\Delta\tau$: Ped: -0.03 | 2W: -0.01 | Car: +0.02", fontsize=6.8, color="#475569")
    ax.text(c3_x + 2.0, 58.5, "Twilight Pedestrians: tau = 0.77", fontsize=6.8, color="#B45309", style="italic")

    # Middle Box: Short-Circuit Rate Stat
    sc_stat_box = FancyBboxPatch((c3_x + 1.2, 45.5), col_w - 2.4, 10.8, boxstyle="round,pad=0.3,rounding_size=0.5",
                                 facecolor="#FEF3C7", edgecolor="#D97706", linewidth=0.8)
    ax.add_patch(sc_stat_box)
    ax.text(c3_x + col_w/2, 54.2, "2. SHORT-CIRCUIT BEHAVIOR:", fontsize=7.4, fontweight="bold", color="#92400E", ha="center")
    ax.text(c3_x + col_w/2, 51.5, "33.3% Overall | 37.9% Twilight", fontsize=7.2, color="#0F172A", ha="center")
    ax.text(c3_x + col_w/2, 49.0, "0.0% Collapse Across 4,200 Trials", fontsize=7.0, color="#15803D", fontweight="bold", ha="center")
    ax.text(c3_x + col_w/2, 46.8, "Skips Phase 4 Label Setting", fontsize=6.8, color="#B45309", ha="center", style="italic")

    # Bottom Area: Decision Diamond Block at bottom of Phase 3 card (Zero Box Obstruction!)
    diam_center_y = 31.5
    diam_h = 5.2
    diam_w = 6.8
    diam = patches.Polygon([
        [c3_x + col_w/2, diam_center_y + diam_h],
        [c3_x + col_w/2 + diam_w, diam_center_y],
        [c3_x + col_w/2, diam_center_y - diam_h],
        [c3_x + col_w/2 - diam_w, diam_center_y]
    ], closed=True, facecolor="#FEF3C7", edgecolor="#D97706", linewidth=1.6)
    ax.add_patch(diam)
    ax.text(c3_x + col_w/2, diam_center_y + 1.2, r"$\sigma \geq \tau_{\mathrm{thresh}}\ ?$", 
            fontsize=9.2, fontweight="bold", color="#92400E", ha="center", va="center")
    ax.text(c3_x + col_w/2, diam_center_y - 1.8, "(Saturated?)", fontsize=6.8, color="#B45309", ha="center", va="center")

    # Arrow from Middle Box down to Diamond
    ax.annotate("", xy=(c3_x + col_w/2, diam_center_y + diam_h), xytext=(c3_x + col_w/2, 45.5),
                arrowprops=dict(arrowstyle="-|>", mutation_scale=12, linewidth=1.6, color="#B45309"))

    # ── PHASE 4: Adaptive NAMOA* ───────────────────────────────────────────
    c4_x = c3_x + col_w + col_gap
    ax.text(c4_x + col_w/2, 72.8, "Bi-Objective Label Setting", fontsize=8.2, fontweight="bold", color="#1D4ED8", ha="center")

    # Adaptive Epsilon Formula Box
    eps_box = FancyBboxPatch((c4_x + 1.2, 57.5), col_w - 2.4, 13.5, boxstyle="round,pad=0.3,rounding_size=0.5",
                             facecolor="#FFFFFF", edgecolor="#2563EB", linewidth=1.0)
    ax.add_patch(eps_box)
    ax.text(c4_x + 2.0, 68.8, r"1. Adaptive Epsilon Tightening:", fontsize=7.6, fontweight="bold", color="#0F172A")
    ax.text(c4_x + 2.0, 65.2, r"$\varepsilon(\tau, \sigma) = \varepsilon_{\mathrm{base}}(\tau) \cdot \max(0.4,\, 1 - 0.6\sigma)$", fontsize=7.5, color="#1D4ED8")
    ax.text(c4_x + 2.0, 62.0, r"$\varepsilon_{\mathrm{base}}$: 0.005 (Day/Twi) | 0.003 (Night)", fontsize=6.8, color="#475569")
    ax.text(c4_x + 2.0, 59.2, "Dynamically shrinks tolerance under load", fontsize=6.8, color="#64748B", style="italic")

    # Heuristic & Pruning Box
    heu_box = FancyBboxPatch((c4_x + 1.2, 40.5), col_w - 2.4, 15.2, boxstyle="round,pad=0.3,rounding_size=0.5",
                             facecolor="#FFFFFF", edgecolor="#2563EB", linewidth=1.0)
    ax.add_patch(heu_box)
    ax.text(c4_x + 2.0, 53.5, "2. Admissible Heuristics & Pruning:", fontsize=7.5, fontweight="bold", color="#0F172A")
    ax.text(c4_x + 2.0, 50.0, r"$h_{\mathrm{time}}(v,t) = d_{\mathrm{Eucl}}(v,t) / v_{\max}$", fontsize=7.6, color="#1D4ED8")
    ax.text(c4_x + 2.0, 47.0, r"$h_{\mathrm{safety}}(v,t) = 0$ (Trivially Admissible)", fontsize=7.2, color="#475569")
    ax.text(c4_x + 2.0, 44.0, r"$(1+\varepsilon)\text{-Dominance in Label Set } \mathcal{L}(v)$", fontsize=7.2, color="#0F172A", fontweight="bold")
    ax.text(c4_x + 2.0, 41.8, "Cuts label expansions by ~40%", fontsize=6.8, color="#1D4ED8", style="italic")

    # Output Box
    pareto_box = FancyBboxPatch((c4_x + 1.2, 23.5), col_w - 2.4, 15.2, boxstyle="round,pad=0.3,rounding_size=0.5",
                                facecolor="#DBEAFE", edgecolor="#2563EB", linewidth=0.8)
    ax.add_patch(pareto_box)
    ax.text(c4_x + col_w/2, 36.5, "PARETO FRONTIER SET:", fontsize=7.5, fontweight="bold", color="#1E40AF", ha="center")
    ax.text(c4_x + 2.0, 33.0, r"$\mathcal{P} = \{P_1,\, P_2,\, \dots,\, P_k\}$", fontsize=8.2, color="#0F172A")
    ax.text(c4_x + 2.0, 30.0, "Non-dominated Pareto-optimal routes", fontsize=7.0, color="#1E293B")
    ax.text(c4_x + 2.0, 27.2, "Survives severe peak congestion", fontsize=7.0, color="#1E293B")
    ax.text(c4_x + 2.0, 24.8, "Guaranteed epsilon-optimal", fontsize=6.8, color="#1D4ED8", style="italic")

    # ── PHASE 5: Knee Selection & User Output ──────────────────────────────
    c5_x = c4_x + col_w + col_gap
    ax.text(c5_x + col_w/2, 72.8, "Decision & Output Generation", fontsize=8.2, fontweight="bold", color="#047857", ha="center")

    # Chebyshev Formula Box
    cheb_box = FancyBboxPatch((c5_x + 1.2, 57.0), col_w - 2.4, 14.0, boxstyle="round,pad=0.3,rounding_size=0.5",
                              facecolor="#FFFFFF", edgecolor="#059669", linewidth=1.0)
    ax.add_patch(cheb_box)
    ax.text(c5_x + 2.0, 68.8, r"Weighted Chebyshev Knee ($\alpha=0.40$):", fontsize=7.2, fontweight="bold", color="#0F172A")
    ax.text(c5_x + 2.0, 65.0, r"$r^* = \arg\min_{\ell \in \mathcal{P}}\ \max(0.40\bar{t},\, 0.60\bar{s})$", fontsize=7.8, color="#047857")
    ax.text(c5_x + 2.0, 61.5, r"$\bar{t} = \frac{t - t_{\min}}{t_{\mathrm{range}}},\ \bar{s} = \frac{s - s_{\min}}{s_{\mathrm{range}}}$", fontsize=7.4, color="#475569")
    ax.text(c5_x + 2.0, 58.5, "60% Safety-Biased Trade-off", fontsize=6.8, color="#047857", style="italic")

    # Output Card: 3 User Routes
    routes_box = FancyBboxPatch((c5_x + 1.2, 23.5), col_w - 2.4, 31.8, boxstyle="round,pad=0.3,rounding_size=0.5",
                                facecolor="#D1FAE5", edgecolor="#059669", linewidth=1.0)
    ax.add_patch(routes_box)
    ax.text(c5_x + col_w/2, 53.2, "TRIPLE-ROUTE USER DELIVERY:", fontsize=7.6, fontweight="bold", color="#065F46", ha="center")

    r_items = [
        ("1. Fastest Route", r"$P_{\mathrm{time}}$  (Min travel time)", "#2563EB"),
        ("2. Safest Route",  r"$P_{\mathrm{safe}}$  (Min safety cost)", "#16A34A"),
        ("3. Balanced Route", r"$r^*$  (Chebyshev Knee Point)", "#9333EA")
    ]
    for r_idx, (r_title, r_desc, r_col) in enumerate(r_items):
        ry = 45.2 - r_idx * 7.5
        rb = FancyBboxPatch((c5_x + 2.0, ry), col_w - 4.0, 6.2, boxstyle="round,pad=0.2,rounding_size=0.4",
                            facecolor="#FFFFFF", edgecolor=r_col, linewidth=1.0)
        ax.add_patch(rb)
        ax.text(c5_x + 3.0, ry + 4.2, r_title, fontsize=7.5, fontweight="bold", color=r_col)
        ax.text(c5_x + 3.0, ry + 1.8, r_desc, fontsize=7.0, color="#334155")

    ax.text(c5_x + col_w/2, 25.0, "+ Colour-Graded Pareto Spectrum", fontsize=6.8, color="#065F46", ha="center", style="italic")

    # ── 4. Main Sequence Arrows (Orthogonal / Clean) ───────────────────────
    # Input to Phase 1
    ax.annotate("", xy=(c1_x + col_w/2, col_y + col_h), xytext=(c1_x + col_w/2, 82.0),
                arrowprops=dict(arrowstyle="-|>", mutation_scale=14, linewidth=2.0, color="#15803D"))
    
    # Phase 1 to Phase 2
    ax.annotate("", xy=(c2_x, 52.0), xytext=(c1_x + col_w, 52.0),
                arrowprops=dict(arrowstyle="-|>", mutation_scale=14, linewidth=2.0, color="#7E22CE"))
    ax.text((c1_x + col_w + c2_x)/2, 53.8, r"$P_{\mathrm{time}}$" + "\n" + r"$P_{\mathrm{safe}}$", 
            fontsize=7.2, color="#475569", ha="center", va="bottom")

    # Phase 2 to Phase 3
    ax.annotate("", xy=(c3_x, 52.0), xytext=(c2_x + col_w, 52.0),
                arrowprops=dict(arrowstyle="-|>", mutation_scale=14, linewidth=2.0, color="#B45309"))
    ax.text((c2_x + col_w + c3_x)/2, 53.8, r"$\sigma$", fontsize=8.5, fontweight="bold", color="#7E22CE", ha="center", va="bottom")

    # Phase 3 [NO] to Phase 4 (Direct horizontal arrow from right vertex of diamond across gap to Phase 4)
    diamond_right_x = c3_x + col_w/2 + diam_w
    ax.annotate("", xy=(c4_x, diam_center_y), xytext=(diamond_right_x, diam_center_y),
                arrowprops=dict(arrowstyle="-|>", mutation_scale=14, linewidth=2.2, color="#2563EB"))
    ax.text((diamond_right_x + c4_x)/2, diam_center_y + 1.2, r"$\mathbf{NO}$", fontsize=8.0, fontweight="bold", color="#2563EB", ha="center")
    ax.text((diamond_right_x + c4_x)/2, diam_center_y - 2.8, r"$(\sigma < \tau)$", fontsize=6.8, color="#2563EB", ha="center")

    # Phase 4 to Phase 5
    ax.annotate("", xy=(c5_x, 52.0), xytext=(c4_x + col_w, 52.0),
                arrowprops=dict(arrowstyle="-|>", mutation_scale=14, linewidth=2.0, color="#059669"))
    ax.text((c4_x + col_w + c5_x)/2, 53.5, r"$\mathcal{P}$", fontsize=8.2, color="#1D4ED8", ha="center", va="bottom")

    # ── 5. SHORT-CIRCUIT BYPASS TRACK (Bottom Dedicated Highway) ───────────
    # Exits bottom vertex of Phase 3 Diamond at (c3_x + col_w/2, diam_center_y - diam_h) = (50, 26.3)
    # -> goes straight down into bypass ribbon at y = 13.0
    # -> turns right across to Phase 5 at x = c5_x + col_w/2 = 89.2
    # -> goes straight up into bottom of Phase 5 at y = 21.5
    bypass_y = 12.5
    sc_x_start = c3_x + col_w/2   # 50.0
    sc_x_end = c5_x + col_w/2     # 89.2

    # Dedicated Bypass Banner Box
    bypass_box = FancyBboxPatch((sc_x_start - 3.0, 7.5), (sc_x_end - sc_x_start) + 6.0, 9.8,
                                boxstyle="round,pad=0.3,rounding_size=0.8",
                                facecolor="#FEF2F2", edgecolor="#DC2626", linewidth=1.4, linestyle="--")
    ax.add_patch(bypass_box)

    # Down from Diamond directly out of Phase 3 bottom (No box crossings!)
    diamond_bottom_y = diam_center_y - diam_h
    ax.plot([sc_x_start, sc_x_start], [diamond_bottom_y, bypass_y], color="#DC2626", linewidth=2.2, linestyle="-")
    ax.text(sc_x_start + 0.8, (diamond_bottom_y + col_y)/2, r"$\mathbf{YES}\ (\sigma \geq \tau_{\mathrm{thresh}})$", 
            fontsize=7.6, fontweight="bold", color="#DC2626", va="center")
    
    # Horizontal segment across
    ax.plot([sc_x_start, sc_x_end], [bypass_y, bypass_y], color="#DC2626", linewidth=2.2, linestyle="-")
    
    # Up into Phase 5
    ax.annotate("", xy=(sc_x_end, col_y), xytext=(sc_x_end, bypass_y),
                arrowprops=dict(arrowstyle="-|>", mutation_scale=15, linewidth=2.2, color="#DC2626"))

    # Bypass Text
    ax.text((sc_x_start + sc_x_end)/2, bypass_y + 2.2, "RAPID SHORT-CIRCUIT BYPASS (33.3% OF LIVE QUERIES)",
            fontsize=8.5, fontweight="bold", color="#991B1B", ha="center")
    ax.text((sc_x_start + sc_x_end)/2, bypass_y - 2.0, "Objectives effectively aligned: Skips Phase 4 NAMOA* | Directly returns {P_time, P_safe} | Twilight Median: 0.556 s",
            fontsize=7.3, color="#7F1D1D", ha="center")

    # ── 6. Bottom Legend / Key Properties Footer ───────────────────────────
    foot_box = FancyBboxPatch((2, 1.2), 96, 4.5, boxstyle="round,pad=0.2,rounding_size=0.6",
                             facecolor="#F8FAFC", edgecolor="#CBD5E1", linewidth=1.0)
    ax.add_patch(foot_box)
    
    ax.text(3.5, 3.4, "FORMAL GUARANTEES:", fontsize=8.0, fontweight="bold", color="#0F172A", va="center")
    ax.text(20.0, 3.4, r"$\bullet\ \varepsilon\text{-Optimality: Guaranteed } \varepsilon(\tau,\sigma)\text{-dominant}$", fontsize=7.5, color="#334155", va="center")
    ax.text(48.0, 3.4, r"$\bullet\ \text{Subsumption: Recovers standard NAMOA* at } \sigma=0$", fontsize=7.5, color="#334155", va="center")
    ax.text(76.0, 3.4, r"$\bullet\ \text{Zero Loss Ceiling: 0.0\% degradation vs Dijkstra (4,200 trials)}$", fontsize=7.5, color="#15803D", fontweight="bold", va="center")

    plt.savefig(OUT_FILE, dpi=300, bbox_inches="tight", facecolor=fig.get_facecolor(), edgecolor="none")
    plt.close()
    print(f"[OK] High-resolution flowchart saved to -> {OUT_FILE}")

if __name__ == "__main__":
    create_flowchart()
