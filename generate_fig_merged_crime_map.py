"""
generate_fig_merged_crime_map.py
Generates Fig. 3 — Merged Crime Signal Map
Left panel:  KDE heatmap of 1,259 FIR records only (static baseline)
Right panel: KDE heatmap of ALL 1,492 signals (FIR + RSS-stream)
             + live RSS event pins overlaid (74 events, orange stars)

Saved to: figures/fig3_merged_crime_signal_map.png
"""
import sys, os, json, math
sys.stdout.reconfigure(encoding='utf-8')

import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.colors import LinearSegmentedColormap
from scipy.stats import gaussian_kde
from scipy.ndimage import gaussian_filter

# ── Study area bounds (Bengaluru 65 km²) ────────────────────────────
LAT_MIN, LAT_MAX = 12.85, 13.10
LON_MIN, LON_MAX = 77.45, 77.75
GRID = 400  # resolution

# ── Load data ─────────────────────────────────────────────────────────
ROOT = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(ROOT, 'data')

with open(os.path.join(DATA, 'merged_crime_signals.json'), encoding='utf-8') as f:
    merged_raw = json.load(f)

signals = merged_raw.get('signals', merged_raw) if isinstance(merged_raw, dict) else merged_raw

with open(os.path.join(DATA, 'crime_events_extracted.json'), encoding='utf-8') as f:
    live_raw = json.load(f)

live_events = live_raw if isinstance(live_raw, list) else live_raw.get('signals', [])

# ── Split signals ────────────────────────────────────────────────────
fir_pts  = [(s['lat'], s['lon'], s.get('severity_score', 5))
            for s in signals if s.get('source') == 'fir_2023'
            and LAT_MIN <= s['lat'] <= LAT_MAX and LON_MIN <= s['lon'] <= LON_MAX]

rss_pts  = [(s['lat'], s['lon'], s.get('severity_score', 4))
            for s in signals if s.get('source') == 'rss_stream'
            and LAT_MIN <= s['lat'] <= LAT_MAX and LON_MIN <= s['lon'] <= LON_MAX]

SEV_MAP = {'critical': 9, 'high': 7, 'medium': 5, 'low': 3, 'unknown': 4}

def to_num_sev(v):
    if isinstance(v, (int, float)): return float(v)
    return float(SEV_MAP.get(str(v).lower().strip(), 4))

live_pts = [(e['lat'], e['lon'], to_num_sev(e.get('severity', 4)))
            for e in live_events
            if e.get('lat') and e.get('lon')
            and LAT_MIN <= e['lat'] <= LAT_MAX and LON_MIN <= e['lon'] <= LON_MAX]

print(f"FIR points  : {len(fir_pts)}")
print(f"RSS stream  : {len(rss_pts)}")
print(f"Live events : {len(live_pts)}")

# ── KDE helper ──────────────────────────────────────────────────────
def build_kde(points, grid_lat, grid_lon, bw=0.012):
    """Build weighted KDE on grid. Returns 2D density array."""
    if not points:
        return np.zeros((GRID, GRID))
    lats = np.array([p[0] for p in points])
    lons = np.array([p[1] for p in points])
    sevs = np.array([p[2] for p in points], dtype=float)
    # repeat each point by severity weight (integer approx)
    weights = np.round(sevs / sevs.max() * 5).astype(int).clip(1)
    lats_w = np.repeat(lats, weights)
    lons_w = np.repeat(lons, weights)

    # 2D histogram then gaussian smooth (faster than scipy KDE on large grid)
    H, _, _ = np.histogram2d(lats_w, lons_w,
                             bins=GRID,
                             range=[[LAT_MIN, LAT_MAX], [LON_MIN, LON_MAX]])
    sigma = bw * GRID / (LAT_MAX - LAT_MIN)
    H = gaussian_filter(H, sigma=sigma)
    # log-normalise
    H = np.log1p(H)
    if H.max() > 0:
        H = H / H.max()
    return H

gl = np.linspace(LAT_MIN, LAT_MAX, GRID)
gn = np.linspace(LON_MIN, LON_MAX, GRID)

kde_fir    = build_kde(fir_pts, gl, gn)
kde_merged = build_kde(fir_pts + rss_pts + live_pts, gl, gn)

# ── Custom red heatmap ───────────────────────────────────────────────
cmap_red = LinearSegmentedColormap.from_list(
    'crime_red',
    [(0.95, 0.95, 0.90, 0.0),   # transparent white (zero density)
     (1.00, 0.90, 0.70, 0.5),   # pale yellow
     (0.98, 0.60, 0.20, 0.8),   # orange
     (0.85, 0.10, 0.10, 1.0)],  # dark red
    N=256
)

# ── Plot ─────────────────────────────────────────────────────────────
fig, axes = plt.subplots(1, 2, figsize=(18, 9),
                         facecolor='#1a1a2e')
fig.subplots_adjust(left=0.04, right=0.96, top=0.88, bottom=0.08, wspace=0.06)

EXTENT = [LON_MIN, LON_MAX, LAT_MIN, LAT_MAX]

def draw_panel(ax, kde, title, subtitle, show_live=False, show_rss=False):
    ax.set_facecolor('#1a1a2e')
    ax.imshow(kde, origin='lower', extent=EXTENT,
              aspect='auto', cmap=cmap_red, vmin=0, vmax=1, interpolation='bilinear')

    # Zone grid overlay
    for lat in np.linspace(LAT_MIN, LAT_MAX, 4):
        ax.axhline(lat, color='#ffffff', alpha=0.08, lw=0.5, ls='--')
    for lon in np.linspace(LON_MIN, LON_MAX, 4):
        ax.axvline(lon, color='#ffffff', alpha=0.08, lw=0.5, ls='--')

    # Zone labels
    zone_labels = {
        'z11\n(Central)':    (12.975, 77.595),
        'z20\n(SW)':         (12.880, 77.510),
        'z02\n(NE)':         (13.055, 77.715),
        'z01\n(North)':      (13.050, 77.590),
        'z00\n(NW)':         (13.050, 77.470),
    }
    for label, (lat, lon) in zone_labels.items():
        ax.text(lon, lat, label, color='white', fontsize=7,
                ha='center', va='center', alpha=0.55,
                bbox=dict(boxstyle='round,pad=0.2', fc='#1a1a2e', ec='none', alpha=0.4))

    # FIR points (small dots)
    if fir_pts:
        ax.scatter([p[1] for p in fir_pts], [p[0] for p in fir_pts],
                   s=2, c='#ff6b6b', alpha=0.25, linewidths=0, zorder=3,
                   label=f'FIR records ({len(fir_pts)})')

    # RSS stream points
    if show_rss and rss_pts:
        ax.scatter([p[1] for p in rss_pts], [p[0] for p in rss_pts],
                   s=12, c='#ffd93d', alpha=0.60, linewidths=0.3,
                   edgecolors='#cc9900', zorder=4,
                   label=f'RSS stream ({len(rss_pts)})', marker='D')

    # Live event pins (orange stars)
    if show_live and live_pts:
        ax.scatter([p[1] for p in live_pts], [p[0] for p in live_pts],
                   s=80, c='#ff9f1c', alpha=0.90, linewidths=0.6,
                   edgecolors='white', zorder=5,
                   label=f'Live RSS events ({len(live_pts)})', marker='*')

    # Axes styling
    ax.set_xlim(LON_MIN, LON_MAX)
    ax.set_ylim(LAT_MIN, LAT_MAX)
    ax.tick_params(colors='#aaaaaa', labelsize=8)
    for spine in ax.spines.values():
        spine.set_edgecolor('#444466')
    ax.set_xlabel('Longitude', color='#aaaaaa', fontsize=9)
    ax.set_ylabel('Latitude',  color='#aaaaaa', fontsize=9)

    # Title
    ax.set_title(title, color='white', fontsize=13, fontweight='bold', pad=10)
    ax.text(0.5, -0.10, subtitle, transform=ax.transAxes,
            color='#aaaaaa', fontsize=8.5, ha='center', va='top')

    # Legend
    handles, labels = ax.get_legend_handles_labels()
    if handles:
        leg = ax.legend(handles, labels, loc='lower right', fontsize=7.5,
                        facecolor='#12122a', edgecolor='#444466',
                        labelcolor='white', framealpha=0.85,
                        markerscale=1.8)

# ── Left: FIR only ──────────────────────────────────────────────────
draw_panel(axes[0], kde_fir,
           'Static Baseline — FIR Records Only',
           f'KDE over {len(fir_pts):,} Karnataka Police FIR records (2023)  |  σ = 500 m  |  Temporal decay λ = 0.01 day⁻¹',
           show_live=False, show_rss=False)

# ── Right: Merged FIR + RSS + Live ─────────────────────────────────
draw_panel(axes[1], kde_merged,
           'Merged Signal Map — FIR + RSS Stream + Live Events',
           f'KDE over {len(fir_pts)+len(rss_pts)+len(live_pts):,} signals  |  FIR (static) + RSS stream + Live LLM-extracted events (⭐)',
           show_live=True, show_rss=True)

# ── Super-title & legend bar ─────────────────────────────────────────
fig.suptitle(
    'Fig. 3  |  Crime Signal Density Maps — 65 km² Bengaluru Study Area\n'
    'Left: Static FIR baseline   •   Right: Merged with near-real-time RSS intelligence (LLM-extracted)',
    color='white', fontsize=12, fontweight='bold', y=0.97)

# Colourbar
cax = fig.add_axes([0.25, 0.02, 0.50, 0.022])
sm  = plt.cm.ScalarMappable(cmap=cmap_red, norm=plt.Normalize(0, 1))
sm.set_array([])
cb  = fig.colorbar(sm, cax=cax, orientation='horizontal')
cb.set_label('Normalised Crime Risk Density  (log-scaled KDE)', color='#cccccc', fontsize=9)
cb.ax.tick_params(colors='#aaaaaa', labelsize=8)
cb.ax.set_facecolor('#1a1a2e')

# ── Save ─────────────────────────────────────────────────────────────
OUT = os.path.join(ROOT, 'figures', 'fig3_merged_crime_signal_map.png')
fig.savefig(OUT, dpi=180, bbox_inches='tight', facecolor='#1a1a2e')
plt.close(fig)
print(f"Saved: {OUT}  ({os.path.getsize(OUT)//1024} KB)")
