"""
build_presentation_v3.py
Correctly populates the CDSAML PPT template.
- Layout already has section title graphics — do NOT write headings into placeholders
- Only fill content into placeholder idx=0
- Clear all hint/instruction shapes
"""
from pptx import Presentation
from pptx.util import Pt, Cm
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn
from pptx.oxml import parse_xml

SRC  = "research/presentation.pptx"
DEST = "research/CRISP_Presentation_v3.pptx"

RED    = RGBColor(0xFF, 0x00, 0x00)
BLUE   = RGBColor(0x00, 0x33, 0xCC)
BLACK  = RGBColor(0x00, 0x00, 0x00)
DKBLUE = RGBColor(0x00, 0x00, 0xFF)
GREY   = RGBColor(0x88, 0x88, 0x88)

prs = Presentation(SRC)

# ── clear ALL text from a shape ──────────────────────────────────────
def clear_shape(shape):
    tf = shape.text_frame
    txBody = tf._txBody
    for p in txBody.findall(qn('a:p')):
        txBody.remove(p)
    blank = parse_xml('<a:p xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"/>')
    txBody.append(blank)

# ── write lines into a shape (fully replacing existing text) ─────────
def fill_shape(shape, lines, size=Pt(20), bold=False, color=BLUE,
               align=PP_ALIGN.LEFT, space_before=Pt(6)):
    tf = shape.text_frame
    tf.word_wrap = True
    txBody = tf._txBody
    for p in txBody.findall(qn('a:p')):
        txBody.remove(p)
    for line in lines:
        new_p = parse_xml('<a:p xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"/>')
        txBody.append(new_p)
        para = tf.paragraphs[-1]
        para.alignment = align
        para.space_before = space_before
        run = para.add_run()
        run.text = line
        run.font.size  = size
        run.font.bold  = bold
        run.font.color.rgb = color

# ════════════════════════════════════════════════════════════════════
# SLIDE 1 — Cover
# ════════════════════════════════════════════════════════════════════
s = prs.slides[0]
for sh in s.shapes:
    if not sh.has_text_frame: continue
    t = sh.text_frame.text
    if 'CDSAML' in t:
        fill_shape(sh,
            ["CDSAML – CCBD Summer Internship 2026", "Review – I"],
            size=Pt(26), bold=True, color=RED, align=PP_ALIGN.CENTER)
    elif 'Project Title' in t or 'Students' in t:
        fill_shape(sh,
            [
                "Project Title  :  Nearly Real-Time Safe Routing for Indian Urban Streets",
                "                        A Crime-Aware Bi-Objective Framework with Adaptive Pareto Saturation Detection",
                "",
                "System         :  CRISP v1.0",
                "",
                "Students      :  [Author Name 1]     SRN: [SRN]",
                "                       [Author Name 2]     SRN: [SRN]",
            ],
            size=Pt(17), color=BLUE)

# ════════════════════════════════════════════════════════════════════
# SLIDE 2 — Outline
# ════════════════════════════════════════════════════════════════════
s = prs.slides[1]
for sh in s.shapes:
    if not sh.has_text_frame: continue
    t = sh.text_frame.text
    if 'Outline' in t:
        fill_shape(sh, ["Outline"], size=Pt(26), bold=True, color=RED, align=PP_ALIGN.CENTER)
    elif 'Title of the Project' in t:
        fill_shape(sh, ["CRISP v1.0  |  Safe Routing for Indian Streets"],
                   size=Pt(11), color=GREY)
    elif 'Team name' in t or 'Team Name' in t:
        fill_shape(sh, ["[Team Name]"], size=Pt(13), color=BLACK)
    elif 'Problem Statement' in t:
        fill_shape(sh,
            [
                "01    Problem Statement",
                "02    Scope & Feasibility",
                "03    Introduction to Project",
                "04    Applications & Use Cases",
                "05    Literature Survey",
                "06    Further Plan of Action",
                "07    Results & Key Contributions",
            ],
            size=Pt(22), color=DKBLUE, space_before=Pt(10))

# ════════════════════════════════════════════════════════════════════
# SLIDE 3 — Problem Statement
# Layout title graphic already says "Problem Statement"
# idx=0 placeholder = content area only
# ════════════════════════════════════════════════════════════════════
s = prs.slides[2]
for ph in s.placeholders:
    if ph.placeholder_format.idx == 0:
        fill_shape(ph,
            [
                # Short paragraph
                "Urban navigation systems like Google Maps and Apple Maps optimise exclusively for travel "
                "time, completely ignoring pedestrian safety. In Indian cities like Bengaluru, this creates "
                "a critical gap — 1,259 FIRs were recorded across a 65 km\u00b2 study area in 2023 alone, "
                "and evening peak-hour traffic systematically pushes walkers into high-crime zones.",
                "",
                # Crisp bullets
                "  Standard NAMOA* fails at peak hour  \u2192  routes become 4.87% MORE dangerous than Dijkstra",
                "  No existing system combines:  Crime KDE  +  Crowd density  +  LLM intelligence  +  Live traffic",
                "  Pareto front collapse — a previously unreported failure mode — identified for the first time",
                "",
                "  GOAL:  A routing system that is  SAFE  +  FAST  +  NEAR-REAL-TIME  for Indian streets",
            ],
            size=Pt(18), color=BLUE, space_before=Pt(8))

# ════════════════════════════════════════════════════════════════════
# SLIDE 4 — Scope & Feasibility
# ════════════════════════════════════════════════════════════════════
s = prs.slides[3]
for ph in s.placeholders:
    if ph.placeholder_format.idx == 0:
        fill_shape(ph,
            [
                "SCOPE",
                "  65 km\u00b2 Bengaluru road network   |   46,428 nodes   |   93,527 edges",
                "  4 Transport modes:   Walk   Bike   Car   Transit",
                "  3 Time-of-day periods:   Morning   |   Afternoon   |   Twilight (18–21h)",
                "  600 fully factorial evaluation queries  (4 modes \u00d7 3 TOD \u00d7 50 OD pairs)",
                "",
                "FEASIBILITY",
                "  All data FREE & public:  Karnataka Police FIRs  |  OSM  |  OpenCelliD  |  RSS feeds",
                "  ALT landmark precomputation keeps query latency under 15 s  (p99 = 14.93 s)",
                "  Mistral-7B runs LOCALLY — zero API cost",
                "",
                "CHALLENGES",
                "  FIR under-reporting   |   Sparse OSM data in peri-urban zones   |   Seasonal variance uncharacterised",
            ],
            size=Pt(18), color=BLUE, space_before=Pt(7))

# ════════════════════════════════════════════════════════════════════
# SLIDE 5 — Introduction / System Architecture
# ════════════════════════════════════════════════════════════════════
s = prs.slides[4]
for ph in s.placeholders:
    if ph.placeholder_format.idx == 0:
        fill_shape(ph,
            [
                "VIGILANT MINDS v1.0  —  4-TIER SYSTEM ARCHITECTURE",
                "",
                "TIER 1  |  Data Ingestion",
                "  1,259 Police FIRs  +  233 LLM-extracted RSS crime events  +  OpenCelliD dead-zones  +  TomTom live traffic",
                "",
                "TIER 2  |  Safety Edge Weight Engine  (8 factors)",
                "  Crime KDE  |  Crowd density (Bell-Curve V2.7)  |  Lighting  |  CCTV  |  Dead-zones  |  Speed  |  TOD  |  Mode",
                "",
                "TIER 3  |  TSA-NAMOA* Routing  — Core Algorithm",
                "  Computes Pareto saturation score \u03c3  \u2192  adapts dominance \u03b5  \u2192  injects safety fallback if \u03c3 > 0.85",
                "",
                "TIER 4  |  LLM Intelligence  (Mistral-7B local)",
                "  Extracts live crime events from news RSS feeds — updates risk map in near-real-time",
            ],
            size=Pt(18), color=BLUE, space_before=Pt(7))

# ════════════════════════════════════════════════════════════════════
# SLIDE 6 — Applications & Use Cases
# ════════════════════════════════════════════════════════════════════
s = prs.slides[5]
for ph in s.placeholders:
    if ph.placeholder_format.idx == 0:
        fill_shape(ph,
            [
                "  Women's Safety App         —  Real-time safe walking route for solo night walks",
                "  Delivery Agent Routing   —  Balance safety + speed for last-mile riders",
                "  Emergency Response      —  Reroute around live crime / accident hotspots instantly",
                "  School Route Planner      —  Safe morning/evening walking routes for children",
                "  Smart City Dashboard      —  Visualise crime density + pedestrian risk in real-time",
                "  Tourist Navigation            —  Help foreign visitors navigate Indian cities safely",
                "  Urban Policy Tool              —  Identify high-risk corridors for infrastructure investment",
                "",
                "  Primary target:  Pedestrians & two-wheeler riders in Indian Tier-1 & Tier-2 cities",
            ],
            size=Pt(20), color=BLUE, space_before=Pt(10))

# ════════════════════════════════════════════════════════════════════
# SLIDE 7 — Literature Survey
# TWO shapes exist — clear both, fill only the main one
# ════════════════════════════════════════════════════════════════════
s = prs.slides[6]
filled = False
for sh in s.shapes:
    if not sh.has_text_frame: continue
    if not filled:
        fill_shape(sh,
            [
                "Quercia et al. (2014)            —  Shortest path to happiness; safe/scenic routing  [ACM Hypertext]",
                "Lwin et al. (2016)                —  Spatial KDE crime modelling for urban safety  [ISPRS Geo-Info]",
                "Mandow & de la Cruz (2010)  —  Multi-objective A* with lexicographic preferences  [Artif. Intell.]",
                "Raith & Ehrgott (2009)          —  Biobjective shortest path comparison  [Comput. Oper. Res.]",
                "Goldberg & Harrelson (2005)  —  A* + ALT landmarks for fast shortest paths  [SODA]",
                "Agrawal et al. (2024)             —  SafeRoutes: Women's safety via clustering + GPS  [IEEE Access]",
                "Okabe et al. (2009)               —  Network KDE — superior to planar KDE for roads  [IJGIS]",
                "",
                "  OUR GAP:  No prior work detects Pareto front collapse OR uses adaptive \u03b5 under traffic saturation",
            ],
            size=Pt(17), color=BLUE, space_before=Pt(8))
        filled = True
    else:
        clear_shape(sh)  # clear the "You may include more slides" hint

# ════════════════════════════════════════════════════════════════════
# SLIDE 8 — Plan of Action
# TWO shapes — clear both, fill main one
# ════════════════════════════════════════════════════════════════════
s = prs.slides[7]
filled = False
for sh in s.shapes:
    if not sh.has_text_frame: continue
    if not filled:
        fill_shape(sh,
            [
                "Week 1–2      Data collection & preprocessing  (FIR, OSM, OpenCelliD, RSS feeds)",
                "Week 3–4      Safety edge weight engine  (8-factor model + KDE calibration)",
                "Week 5–6      ALT landmark precomputation + NAMOA* baseline implementation",
                "Week 7–8      TSA-NAMOA* algorithm  (\u03c3 score, adaptive \u03b5, fallback injection)",
                "Week 9–10    600-query evaluation + Wilcoxon signed-rank statistical analysis",
                "Week 11        LLM (Mistral-7B) RSS crime event extraction & integration",
                "Week 12        IEEE Access paper writing, figures & final submission",
            ],
            size=Pt(20), color=BLUE, space_before=Pt(12))
        filled = True
    else:
        clear_shape(sh)

# ════════════════════════════════════════════════════════════════════
# SLIDE 9 — Results & Contributions
# ════════════════════════════════════════════════════════════════════
s = prs.slides[8]
for ph in s.placeholders:
    if ph.placeholder_format.idx == 0:
        fill_shape(ph,
            [
                "KEY RESULTS  (600 queries  |  Bengaluru 65 km\u00b2)",
                "  TSA-NAMOA* overall safety gain  =  +2.55%   vs   +0.08% for NAMOA*  (p = 0.431, ns)",
                "  Twilight gain  =  +1.19%   vs   \u22124.87% for NAMOA*   \u2192   +5.64% NET SWING",
                "  Wilcoxon:  p < 0.001   |   Effect size r = 0.674  (LARGE)",
                "  LOZO cross-validation:  all 8 zone CIs strictly above zero  (geographically robust)",
                "  TSA p99 latency = 14.93 s   \u2714  under the 15 s interactive threshold",
                "",
                "FIRST-IN-LITERATURE",
                "  Pareto front collapse — identified and solved for urban routing",
                "  Cellular dead-zone avoidance in route planning (OpenCelliD)",
                "  Non-monotone crowd density model (Bell-Curve v1.0)",
                "  LLM RSS crime intelligence fusion for near-real-time risk updates",
                "",
                "Code & Data:  github.com/Luci-699/Safe---Routing",
            ],
            size=Pt(17), color=BLUE, space_before=Pt(7))

# ════════════════════════════════════════════════════════════════════
# SLIDE 10 — Thank You
# ════════════════════════════════════════════════════════════════════
s = prs.slides[9]
for sh in s.shapes:
    if not sh.has_text_frame: continue
    t = sh.text_frame.text
    if 'Thank' in t:
        fill_shape(sh, ["Thank You !"], size=Pt(42), bold=True, color=RED, align=PP_ALIGN.CENTER)
    elif 'Team' in t or 'team' in t:
        fill_shape(sh, ["CRISP Team  |  CDSAML – CCBD Internship 2026"],
                   size=Pt(17), color=BLACK, align=PP_ALIGN.CENTER)

prs.save(DEST)
print(f"Saved: {DEST}")
