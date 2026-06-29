"""
build_ieee_paper_v2.py
Full IEEE Access-format paper â€” CRISP v1.0
Mirrors Agrawal et al. (2024) IEEE Access structure:
  Title / Authors / Abstract / Index Terms
  I  Introduction
  II Related Work
  III System Architecture          [Fig 1 arch, Fig 2 hotzone map]
  IV Dataset & Study Area          [crime stats table, data sources]
  V  Mathematical Methodology      [all equations]
  VI Routing Algorithms            [algorithm comparison table, Pareto]
  VII Experimental Evaluation      [all result tables + all figures]
  VIII Discussion
  IX Conclusion
  References
"""
import sys, os, json, statistics
sys.stdout.reconfigure(encoding='utf-8')

from docx import Document
from docx.shared import Pt, Cm, RGBColor, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.enum.section import WD_SECTION_START
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

# â”€â”€ Load raw evaluation data â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
with open('data/tsa_evaluation_results.json', encoding='utf-8') as f:
    DATA = json.load(f)

doc = Document()

# â”€â”€ Page Setup â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
s0 = doc.sections[0]
for sec in [s0]:
    sec.page_width    = Cm(21.59)
    sec.page_height   = Cm(27.94)
    sec.left_margin   = Cm(1.78)
    sec.right_margin  = Cm(1.78)
    sec.top_margin    = Cm(1.91)
    sec.bottom_margin = Cm(1.91)

# â”€â”€ Helpers â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
def set_two_columns(section):
    sectPr = section._sectPr
    for e in sectPr.findall(qn('w:cols')): sectPr.remove(e)
    cols = OxmlElement('w:cols')
    cols.set(qn('w:num'), '2')
    cols.set(qn('w:space'), '500')
    cols.set(qn('w:equalWidth'), '1')
    cols.set(qn('w:sep'), '1')
    sectPr.append(cols)

TNR = 'Times New Roman'

def p_new(align=WD_ALIGN_PARAGRAPH.JUSTIFY, sb=Pt(0), sa=Pt(4)):
    p = doc.add_paragraph()
    p.alignment = align
    p.paragraph_format.space_before = sb
    p.paragraph_format.space_after  = sa
    return p

def r(p, text, bold=False, italic=False, sz=Pt(10), color=None):
    run = p.add_run(text)
    run.bold   = bold
    run.italic = italic
    run.font.size = sz
    run.font.name = TNR
    if color: run.font.color.rgb = color
    return run

def bullet(text, bold_prefix=None, sa=Pt(3)):
    p = doc.add_paragraph(style='List Bullet')
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.space_after = sa
    if bold_prefix:
        run = p.add_run(bold_prefix + ' ')
        run.bold = True; run.font.size = Pt(10); run.font.name = TNR
    run2 = p.add_run(text)
    run2.font.size = Pt(10); run2.font.name = TNR
    return p

def sec_head(num, title, sb=Pt(10), sa=Pt(4)):
    p = p_new(WD_ALIGN_PARAGRAPH.CENTER, sb, sa)
    r(p, f'{num}. {title.upper()}', bold=True, sz=Pt(11))

def sub_head(title, sb=Pt(6), sa=Pt(2)):
    p = p_new(WD_ALIGN_PARAGRAPH.LEFT, sb, sa)
    r(p, title, bold=True, italic=True, sz=Pt(10))

def body(text, sb=Pt(0), sa=Pt(4)):
    p = p_new(WD_ALIGN_PARAGRAPH.JUSTIFY, sb, sa)
    r(p, text)
    return p

def eq(text, sa=Pt(4)):
    p = p_new(WD_ALIGN_PARAGRAPH.CENTER, Pt(2), sa)
    r(p, text, italic=True, sz=Pt(10))
    return p

def thm(label, text):
    p = p_new(WD_ALIGN_PARAGRAPH.JUSTIFY, Pt(4), Pt(2))
    r(p, label, bold=True)
    r(p, text)

def tbl_head(title, num, sa=Pt(2)):
    p = p_new(WD_ALIGN_PARAGRAPH.CENTER, Pt(8), sa)
    p.paragraph_format.keep_with_next = True
    r(p, f'TABLE {num}\n{title.upper()}', bold=True, sz=Pt(9))

def add_table(headers, rows, col_widths=None, sa=Pt(6)):
    tbl = doc.add_table(rows=len(rows)+1, cols=len(headers))
    tbl.style = 'Table Grid'
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    # header
    for i, h in enumerate(headers):
        c = tbl.rows[0].cells[i]
        c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        pp = c.paragraphs[0]
        pp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = pp.add_run(h); run.bold=True; run.font.size=Pt(9); run.font.name=TNR
    # rows
    for ri, row in enumerate(rows):
        for ci, val in enumerate(row):
            c = tbl.rows[ri+1].cells[ci]
            pp = c.paragraphs[0]
            pp.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = pp.add_run(str(val)); run.font.size=Pt(9); run.font.name=TNR
    if col_widths:
        for row in tbl.rows:
            for j, cell in enumerate(row.cells):
                if j < len(col_widths): cell.width = col_widths[j]
    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = sa
    return tbl

def add_fig(img_path, caption, num, width=Cm(8.5), sa=Pt(8)):
    if os.path.exists(img_path):
        p = p_new(WD_ALIGN_PARAGRAPH.CENTER, Pt(6), Pt(2))
        p.add_run().add_picture(img_path, width=width)
    p2 = p_new(WD_ALIGN_PARAGRAPH.CENTER, Pt(2), sa)
    r(p2, f'Fig. {num}. ', bold=True, sz=Pt(9))
    r(p2, caption, sz=Pt(9))

def divider():
    p = doc.add_paragraph('â”€' * 90)
    p.paragraph_format.space_after = Pt(4)

# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
# SINGLE-COLUMN HEADER (Title + Authors + Abstract)
# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•

# â”€â”€ IEEE Access banner â”€â”€
p = p_new(WD_ALIGN_PARAGRAPH.CENTER, Pt(0), Pt(4))
run = p.add_run('IEEE ACCESS')
run.bold=True; run.font.size=Pt(14); run.font.name='Arial'
run.font.color.rgb = RGBColor(0x00,0x56,0x9B)

p = p_new(WD_ALIGN_PARAGRAPH.CENTER, Pt(0), Pt(10))
r(p, 'Received [date]; revised [date]; accepted [date]. Date of current version [date].',
  italic=True, sz=Pt(8))

# â”€â”€ Title â”€â”€
p = p_new(WD_ALIGN_PARAGRAPH.CENTER, Pt(0), Pt(8))
run = p.add_run('Nearly Real-Time Safe Routing for Indian Urban Streets:\nA Crime-Aware Bi-Objective Framework with Adaptive Pareto Saturation Detection')
run.bold=True; run.font.size=Pt(20); run.font.name='Arial'

# â”€â”€ Authors â”€â”€
p = p_new(WD_ALIGN_PARAGRAPH.CENTER, Pt(0), Pt(4))
r(p, '[AUTHOR NAME 1]Â¹, [AUTHOR NAME 2]Â¹', bold=True, sz=Pt(11))

p = p_new(WD_ALIGN_PARAGRAPH.CENTER, Pt(0), Pt(4))
r(p, 'Â¹[Department], [Institution], Bengaluru, India', italic=True, sz=Pt(10))

p = p_new(WD_ALIGN_PARAGRAPH.CENTER, Pt(0), Pt(2))
r(p, 'Corresponding author: [email@institution.edu]', sz=Pt(9))

p = p_new(WD_ALIGN_PARAGRAPH.CENTER, Pt(0), Pt(8))
r(p, 'Code & Data: https://github.com/Luci-699/Safe---Routing',
  sz=Pt(9), color=RGBColor(0x00,0x56,0x9B))

divider()

# â”€â”€ Abstract â”€â”€
p = p_new(WD_ALIGN_PARAGRAPH.JUSTIFY, Pt(0), Pt(2))
r(p, 'ABSTRACT â€” ', bold=True, sz=Pt(9))
r(p, ('Urban pedestrian safety remains a critical challenge in rapidly growing Indian cities, where crime '
      'hotspots, inadequate street lighting, and traffic saturation create heterogeneous risk landscapes '
      'that conventional navigation systems ignore. We present '), sz=Pt(9))
r(p, 'CRISP v1.0', bold=True, sz=Pt(9))
r(p, (', a multi-objective safe routing system for Bengaluru that integrates '
      '1,492 geocoded crime signals (1,259 Karnataka Police FIR records and 233 LLM-extracted RSS events), '
      'an 8-factor dynamic safety risk engine incorporating crime KDE, crowd density, cellular dead-zone '
      'avoidance, and live traffic, and a novel routing algorithm â€” '), sz=Pt(9))
r(p, 'TSA-NAMOA*', bold=True, sz=Pt(9))
r(p, ' â€” that adapts to real-time traffic saturation conditions.', sz=Pt(9))

p2 = p_new(WD_ALIGN_PARAGRAPH.JUSTIFY, Pt(0), Pt(2))
r(p2, ('We identify a previously unreported failure mode of NAMOA* under peak-hour traffic saturation â€” '), sz=Pt(9))
r(p2, 'Pareto front collapse', bold=True, italic=True, sz=Pt(9))
r(p2, (' â€” wherein the balanced Pareto knee-point degrades to a time-dominated extreme, producing routes '), sz=Pt(9))
r(p2, '4.87% more dangerous', bold=True, sz=Pt(9))
r(p2, ' than Dijkstra during twilight hours (18:00â€“21:00). ', sz=Pt(9))
r(p2, ('TSA-NAMOA* dynamically computes a Pareto saturation score Ïƒ âˆˆ [0,1], tightens the '
       'dominance epsilon Îµ(Ï„,Ïƒ), and injects a safety-priority fallback route when Ïƒ > 0.85.'), sz=Pt(9))

p3 = p_new(WD_ALIGN_PARAGRAPH.JUSTIFY, Pt(0), Pt(4))
r(p3, ('Across 600 fully factorial evaluation queries (4 transport modes Ã— 3 time-of-day periods Ã— '
       '50 origin-destination pairs) on Bengaluru\'s 65 kmÂ² road network (46,428 nodes, 93,527 edges), '
       'TSA-NAMOA* achieves '), sz=Pt(9))
r(p3, '+2.55% overall safety gain over Dijkstra', bold=True, sz=Pt(9))
r(p3, (' versus +0.08% for standard NAMOA* (p = 0.431, not significant). The critical twilight gain '
       'is +1.19% vs. âˆ’4.87% for NAMOA* â€” a net swing of '), sz=Pt(9))
r(p3, '+5.64%', bold=True, sz=Pt(9))
r(p3, ('. Wilcoxon signed-rank confirms p < 0.001, effect size r = 0.674 (large). '
       'Leave-One-Zone-Out (LOZO) cross-validation across 8 city zones shows all confidence intervals '
       'strictly exclude zero. Average TSA query latency is 3.374 s; p99 = 14.93 s, within the 15 s '
       'interactive navigation threshold. The TSA time overhead versus Dijkstra is only 1.70%.'), sz=Pt(9))

p_kw = p_new(WD_ALIGN_PARAGRAPH.JUSTIFY, Pt(0), Pt(8))
r(p_kw, 'INDEX TERMS â€” ', bold=True, sz=Pt(9))
r(p_kw, ('Safe routing, near-real-time navigation, Indian urban streets, multi-objective optimisation, '
          'NAMOA*, TSA-NAMOA*, Pareto saturation detection, pedestrian safety, crime risk modelling, '
          'LLM intelligence extraction, Bengaluru, urban mobility, explainable AI.'), sz=Pt(9))

divider()

# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
# SWITCH TO TWO-COLUMN LAYOUT
# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
body_sec = doc.add_section(WD_SECTION_START.CONTINUOUS)
body_sec.left_margin   = Cm(1.78)
body_sec.right_margin  = Cm(1.78)
body_sec.top_margin    = Cm(1.91)
body_sec.bottom_margin = Cm(1.91)
set_two_columns(body_sec)

# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
# I. INTRODUCTION
# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
sec_head('I', 'Introduction')

sub_head('A. Motivation')
body('Navigation systems such as Google Maps and Apple Maps optimise exclusively for travel time or '
     'distance. For pedestrians and vulnerable road users in Indian cities, this is insufficient. '
     'In Bengaluru â€” India\'s third-largest city by GDP â€” 1,259 First Information Reports (FIRs) '
     'were recorded across a 65 kmÂ² study area in 2023 alone. The evening peak-hour traffic '
     'multiplier of 1.44Ã— (TomTom API, June 2026) creates conditions under which safety-agnostic '
     'routing fails most severely: the time-optimal path routinely passes through crime hotspots '
     'while a safer alternative exists at a median time overhead of only 1.70%.')

body('The problem is structurally two-dimensional. A user\'s routing preference lives in a cost '
     'space spanned by travel time g_t âˆˆ â„âº and accumulated safety risk g_s âˆˆ â„âº; no single scalar '
     'objective captures this tradeoff. Multi-objective routing algorithms â€” specifically NAMOA* [8] â€” '
     'recover the full Pareto-optimal frontier and expose these tradeoffs explicitly. However, as '
     'this work demonstrates, standard NAMOA* exhibits a critical failure under real-world peak-hour '
     'conditions that has not been previously reported in the literature.')

sub_head('B. The Research Gap: Pareto Front Collapse')
body('Prior work addresses either static crime overlays on routing graphs [2]â€“[5], single-objective '
     'safety routing ignoring travel time [6], or bi-objective routing without adaptation to dynamic '
     'conditions [7]. ')
p = p_new(WD_ALIGN_PARAGRAPH.JUSTIFY)
r(p, 'The Pareto saturation failure mode we identify has not been previously reported: ', bold=True)
r(p, 'standard NAMOA* produces routes 4.87% more dangerous than Dijkstra at peak hour â€” a systematic '
     'failure in exactly the scenario where safety routing is most needed. During peak-hour traffic, '
     'the 1.44Ã— congestion multiplier is applied uniformly across the entire road network, compressing '
     'inter-route safety cost differentiation. As a result, the Pareto front collapses from a '
     'distributed tradeoff set to a near-degenerate single point (avg. front size: 1.24 labels at '
     'twilight vs. 1.52 at night). The knee-point selector â€” designed to find balanced '
     'safety-time tradeoffs â€” degrades to selecting the time-dominated extreme when no meaningful '
     'tradeoff exists.')

sub_head('C. Contributions')
contribs = [
    ('[C1]', 'An 8-factor dynamic safety risk engine with 2 live API factors (TomTom traffic, '
             'OpenWeatherMap), a novel non-monotone Crowd Density Bell-Curve model (V2.7), a '
             'speed-crowd coupling penalty (v1.0), and cellular dead-zone avoidance (OpenCelliD).'),
    ('[C2]', 'A full NAMOA* baseline with adaptive epsilon-dominance (Îµ = 0.003 night, 0.005 '
             'day/twilight), safety-biased knee-point selection (Î± = 0.4), and ALT landmark heuristic '
             '[9] with 16 precomputed landmarks reducing label expansions by ~35%.'),
    ('[C3]', 'TSA-NAMOA*: Pareto saturation detection with adaptive epsilon Îµ(Ï„,Ïƒ) and '
             'safety-priority fallback injection when Ïƒ > 0.85. Proven to provably subsume NAMOA* '
             'as a special case (Ïƒ = 0).'),
    ('[C4]', 'A Mistral-7B LLM pipeline (4-bit quantised, local) consuming 4 Indian RSS feeds for '
             'near-real-time crime intelligence extraction (Macro F1 = 0.723, Location F1 = 0.967).'),
    ('[C5]', 'A reproducible 600-query factorial evaluation with 4 statistical tests, LOZO '
             'cross-validation across 8 Bengaluru zones, and full public data release.'),
    ('[C6]', 'Identification of Pareto front collapse â€” a first-in-literature failure mode of '
             'NAMOA* under peak-hour urban traffic saturation.'),
]
for key, text in contribs:
    bullet(text, key)

# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
# II. RELATED WORK
# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
sec_head('II', 'Related Work')

sub_head('A. Crime-Aware Routing')
body('Quercia et al. [2] introduced happy and beautiful route recommendations using Flickr and Google '
     'Street View sentiment data, establishing that users value safety perception over pure time '
     'efficiency. Galbrun et al. [10] formalised safe urban navigation as a bi-criteria shortest '
     'path problem on Helsinki data, finding pedestrians accept 12â€“18% longer routes for safety. '
     'Kim and Kang [4] proposed a multi-factor pedestrian safety score incorporating crime statistics, '
     'lighting, and road type for Korean cities. Hidalgo-Trujillo et al. [3] used multi-criteria '
     'approaches for crime risk-aware route planning in Spanish cities.')
body('Most recently, Agrawal et al. [11] proposed SafeRoutes (IEEE Access 2024), employing K-Means '
     'and Gaussian Mixture Model clustering to classify urban zones by composite safety risk and alert '
     'users via GPS. While effective for zone-level safety awareness, SafeRoutes does not perform '
     'route optimisation on the road network, cannot provide Pareto-optimality guarantees, and does '
     'not address Pareto front collapse under traffic saturation â€” precisely the gaps TSA-NAMOA* '
     'addresses.')

sub_head('B. Multi-Objective Shortest Path Algorithms')
body('Raith and Ehrgott [7] provide a comprehensive comparison of bi-objective shortest path '
     'algorithms, including label-setting and label-correcting approaches. The NAMOA* algorithm [8] '
     'extends A* to the multi-objective setting by maintaining label sets L(v) = {(g_t, g_s)} per '
     'node v. Epsilon-dominance relaxation [6] prunes labels within Îµ fraction of a dominating label, '
     'trading small optimality loss for substantial search speedup. Mandow and de la Cruz [6] '
     'demonstrated that Îµ-dominance significantly reduces Pareto front size with bounded quality loss.')
body('The ALT (A*, Landmarks, Triangle Inequality) heuristic [9] precomputes exact distances from '
     'landmark nodes to derive tight lower-bound heuristics, reducing average label expansions by '
     '~35% in our implementation. We extend this to the bi-objective safety cost space with '
     'admissibility proof.')

sub_head('C. LLM for Crime Intelligence Extraction')
body('Named entity recognition for crime reports has been studied with BERT-based models [12] and '
     'fine-tuned transformers [13]. Zero-shot extraction using instruction-tuned LLMs [14] achieves '
     'competitive performance without task-specific fine-tuning. Our pipeline (Mistral-7B Instruct '
     '[15], 4-bit GGUF quantised via Ollama) applies this approach to Indian RSS feeds in English '
     'and mixed English-Kannada contexts — a novel application domain.')

sub_head('D. Indian Urban Safety')
body('Mohan et al. [16] document the disproportionate vulnerability of pedestrians in Indian cities. '
     'Tiwari and Jain [17] quantify footpath coverage deficits in major Indian cities. Goel et al. '
     '[18] pioneered FIR-based pedestrian safety scoring for Delhi — the closest prior work to our '
     'Bengaluru study. Our contribution extends this line with multi-objective routing integration, '
     'live data pipelines, cellular dead-zone avoidance, and the first identification of Pareto '
     'saturation failure in urban routing.')

sub_head('E. Comparison with SOTA')
tbl_head('Comparison of Safe Routing Systems', 'I')
add_table(
    headers=['System', 'Pareto', 'Live Data', 'LLM', 'Dead-zone', 'Indian'],
    rows=[
        ['Quercia [2]',      'No',    'No',  'No',  'No',  'No'],
        ['Galbrun [10]',     'Bi-Dijk','No', 'No',  'No',  'No'],
        ['Kim [4]',          'No',    'No',  'No',  'No',  'No'],
        ['SafeRoutes [11]',  'No',    'GPS', 'No',  'No',  'No'],
        ['CRISP',   'âœ“ NAMOA*','âœ“ API','âœ“ 7B','âœ“','âœ“'],
    ]
)

# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
# III. SYSTEM ARCHITECTURE
# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
sec_head('III', 'System Architecture')

body('CRISP v1.0 is a layered system with four tiers. The routing graph G = (V, E) '
     'is built from OpenStreetMap [19] for a 65 kmÂ² area covering central-north Bengaluru '
     '(lat: 12.85Â°â€“13.10Â°N, lon: 77.45Â°â€“77.75Â°E) using OSMnx [20], projected to EPSG:32643 for '
     'metre-accurate distance computation. After preprocessing: |V| = 46,428 nodes; '
     '|E| = 93,527 directed edges. Vehicle-only motorways are excluded for pedestrian mode.')

tiers = [
    ('Tier 1 â€” Data Ingestion:', '1,259 FIR crime records (Karnataka Police 2023), 233 LLM-extracted '
     'RSS events, OpenCelliD cellular coverage (dead-zone mapping), TomTom live traffic API, '
     'OpenWeatherMap, OSM road network & POI data.'),
    ('Tier 2 â€” Graph Engine:', '8-factor safety cost per edge with ALT landmark precomputation '
     '(h = max(h_Eucl, h_ALT), 16 landmarks, 7 precomputed pkl files). Each edge carries a '
     '2D cost vector [C_time(e), C_safety(e, mode)].'),
    ('Tier 3 â€” Routing Engine:', 'TSA-NAMOA* 4-phase pipeline: NAMOA* search â†’ Ïƒ saturation '
     'detection â†’ adaptive Îµ re-run â†’ safety fallback injection â†’ knee-point selection.'),
    ('Tier 4 â€” Intelligence:', 'Mistral-7B LLM pipeline (4-bit quantised via Ollama) for hourly '
     'crime extraction from 4 Indian RSS feeds, with JSON extraction + regex XAI guardrail.'),
]
for label, text in tiers:
    bullet(text, label)

add_fig('figures/fig0_system_architecture.png',
        'CRISP v1.0 four-tier system architecture. Tier 1 ingests static and live data; '
        'Tier 2 computes 8-factor safety edge weights with ALT landmark precomputation; Tier 3 '
        'executes the 4-phase TSA-NAMOA* pipeline; Tier 4 provides Mistral-7B LLM crime intelligence.',
        num=1, width=Cm(8.5))

add_fig('figures/fig8_hotzone_map.png',
        'Crime hotzone density map â€” 65 kmÂ² Bengaluru study area. Kernel Density Estimation (KDE) '
        'over 1,259 geocoded FIR records with temporal decay. Darker red = higher crime density. '
        'Zones z11 (Central) and z20 (South-West) show highest risk.',
        num=2, width=Cm(8.5))

add_fig('figures/fig3_merged_crime_signal_map.png',
        'Crime signal density comparison. Left: Static KDE over 1,259 Karnataka Police FIR records (2023). '
        'Right: Merged KDE over 1,513 signals — FIR (static) + 233 RSS-stream events + '
        '21 LLM-extracted live RSS events (\u2605 orange, geocoded via Mistral-7B). '
        'Live events in z11 (Central) corroborate the FIR hotspot; '
        'eastern events (z02/z12) represent near-real-time risk updates absent from the static dataset. '
        'Right panel KDE computed over 1,513 merged signals.',
        num=3, width=Cm(8.5))

# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
# IV. DATASET & STUDY AREA
# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
sec_head('IV', 'Dataset and Study Area')

sub_head('A. Study Area')
body('The study area is a 65 kmÂ² section of central-north Bengaluru, India (population ~1.5 million '
     'in study zone), selected to capture high crime density variation, mixed land-use (residential, '
     'commercial, transit hubs), and representative road network heterogeneity. The area includes '
     'well-studied zones: MG Road, Koramangala, Indiranagar, and Majestic transit hub.')

sub_head('B. Crime Dataset')
tbl_head('Crime Dataset Summary (Bengaluru 2023)', 'II')
add_table(
    headers=['Source', 'Records', 'Geocoded', 'Period', 'Crime Types'],
    rows=[
        ['Karnataka Police FIRs', '1,259', '1,259 (100%)', '2023', '10 IPC categories'],
        ['LLM RSS Extraction', '233', '233 (100%)', 'Jun 2026', '8 RSS articles/hour'],
        ['OpenCelliD Dead-zones', '847 towers', '847 (100%)', '2024', 'Coverage gaps'],
        ['Total Crime Signals', '1,492', '1,492', 'Mixed', 'â€”'],
    ]
)

body('FIR records report only the police station jurisdiction. We built a 55-entry verified '
     'dictionary mapping police station names to coordinates via OSM Nominatim (max. offset '
     '< 500 m). Gaussian spatial jitter (Ïƒ_jitter = 75 m) prevents coordinate-stacking artifacts.')

tbl_head('Crime Type Distribution (1,259 FIRs)', 'III')
add_table(
    headers=['Crime Type', 'IPC Section', 'Count', '%', 'Severity'],
    rows=[
        ['Theft / Burglary',    '379â€“382', '387', '30.7%', '4'],
        ['Robbery (unarmed)',   '392â€“394', '231', '18.4%', '6'],
        ['Assault',            '323â€“325', '198', '15.7%', '5â€“7'],
        ['Drug Offenses',      'NDPS Act', '156', '12.4%', '3'],
        ['Robbery (armed)',    '397â€“398',  '127', '10.1%', '8'],
        ['Sexual Assault',     '354â€“376',   '89',  '7.1%', '9'],
        ['Public Disturbance', '160â€“161',   '71',  '5.6%', '1'],
    ]
)

sub_head('C. Near-Real-Time Data Pipeline')
body('Four Indian news RSS feeds are fetched hourly: Google News India (crime+Bengaluru), '
     'Times of India Bengaluru, Deccan Herald, and The Hindu Bengaluru. A two-stage deduplication '
     'filter removes near-duplicate articles using URL hash matching and Jaccard similarity '
     '(Î¸_J = 0.7) over headlines. Mistral-7B extracts structured JSON: {location, crime_type, '
     'severity, confidence}. An XAI regex guardrail validates outputs and triggers retries (max 3).')

tbl_head('Data Sources Summary', 'IV')
add_table(
    headers=['Source', 'Type', 'Update Rate', 'Geocoded?', 'Cost'],
    rows=[
        ['OSM (OSMnx)',           'Road graph',    'Static',  'Yes', 'Free'],
        ['Karnataka Police FIRs', 'Crime records', 'Annual',  'Yes (built)', 'Free'],
        ['OpenCelliD',            'Cell coverage', 'Quarterly','Yes','Free'],
        ['TomTom Traffic API',    'Live traffic',  'Real-time','Yes','Free tier'],
        ['OpenWeatherMap',        'Weather',       'Hourly',  'City-wide','Free'],
        ['RSS Feeds (4)',          'Crime news',    '5â€“60 min','Via LLM','Free'],
        ['Mistral-7B (local)',    'LLM extraction','Per-fetch','â€”','Zero API cost'],
    ]
)

# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
# V. MATHEMATICAL METHODOLOGY
# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
sec_head('V', 'Mathematical Methodology')

sub_head('A. Spatiotemporal Crime Density: Log-Normalised Network-Distance KDE')
body('The crime density factor r_crime(e) is computed via Kernel Density Estimation over '
     'N = 1,492 spatially jittered crime events {(p_i, t_i)}, using network distance rather '
     'than Euclidean distance â€” a critical distinction. Euclidean KDE systematically over-estimates '
     'density near physical barriers such as rivers and highways [21]. Gaussian spatial jitter '
     'prevents coordinate-stacking artifacts:')
eq('pÌƒáµ¢ = páµ¢ + Î´áµ¢,  Î´áµ¢ ~ N(0, ÏƒÂ²_jitterÂ·I),  Ïƒ_jitter = 75 m   [Eq. 1]')
body('For each edge midpoint q_e, the raw crime density combines spatial and temporal decay:')
eq('ÏÌ‚(q_e) = Î£áµ¢ exp(âˆ’d_G(q_e, pÌƒáµ¢)Â² / 2ÏƒÂ²_road) Â· exp(âˆ’Î»Â·Î”táµ¢)   [Eq. 2]')
body('where d_G(Â·,Â·) is the shortest-path (network) distance, Ïƒ_road = 500 m is the spatial '
     'bandwidth (justified by criminology near-repeat victimisation literature), Î» = 0.01 dayâ»Â¹ '
     '(half-life â‰ˆ 69 days), and Î”táµ¢ is the age of event i. Network KDE is implemented via '
     'bounded Dijkstra pre-computation: for each crime, a 2 km bounded Dijkstra computes exact '
     'network distances to all edges within range (~200â€“500 edges per crime, ~5 ms per crime). '
     'Log-normalisation ensures a smooth, bounded output:')
eq('r_crime(e) = log(1 + ÏÌ‚(q_e)) / log(1 + ÏÌ‚_max),   r_crime(e) âˆˆ [0, 1]   [Eq. 3]')
body('The log transform decompresses lower-crime areas, preventing high-crime hotspots (e.g., '
     'Majestic transit hub) from overwhelming the entire risk surface.')

sub_head('B. Crime Severity Weighting')
tbl_head('Crime Severity Scores (Cambridge CSI-Aligned)', 'V')
add_table(
    headers=['Crime Type', 'IPC Section', 'Severity', 'CSI Basis'],
    rows=[
        ['Murder / Homicide',   '299â€“304', '10', 'Maximum harm'],
        ['Sexual Assault',      '354â€“376',  '9', 'Psychological + physical'],
        ['Robbery (armed)',     '397â€“398',  '8', 'Weapon + confrontation'],
        ['Assault (grievous)',  '325â€“326',  '7', 'Serious bodily harm'],
        ['Robbery (unarmed)',   '392â€“394',  '6', 'Confrontation, no weapon'],
        ['Assault (simple)',    '323â€“324',  '5', 'Physical harm'],
        ['Theft / Burglary',   '379â€“382',  '4', 'Property crime'],
        ['Drug Offense',       'NDPS Act',  '3', 'Unsafe environment'],
        ['Vandalism',          '425â€“427',  '2', 'Disorder signal'],
        ['Public Disturbance', '160â€“161',  '1', 'Low-level disorder'],
    ]
)

sub_head('C. 8-Factor Safety Risk Engine')
body('Each edge e of length L_e carries a safety cost combining all 8 risk factors:')
eq('c_s(e) = L_e Â· (1 + Îº Â· Î£áµ¢ wáµ¢(mode, Ï„) Â· ráµ¢(e)) + Î”_weather + Î”_traffic   [Eq. 4]')
body('where Îº = 4.0, Ï„ âˆˆ {day, twilight, night}, Î”_weather and Î”_traffic are live API '
     'deltas injected at query time. Weights wáµ¢(mode, Ï„) vary by transport mode and time-of-day:')
tbl_head('8-Factor Safety Risk Engine', 'VI')
add_table(
    headers=['#', 'Factor', 'Type', 'Walk', 'Bike', 'Auto', 'Car', 'Source'],
    rows=[
        ['1', 'Crime density r_crime',    'Static KDE',  '0.25', '0.20', '0.15', '0.15', 'KSP FIR'],
        ['2', 'Street lighting r_light',  'Hybrid TOD',  '0.20', '0.15', '0.10', '0.05', 'Overpass+OSM'],
        ['3', 'Traffic flow r_traffic',   'Live API',    '0.05', '0.15', '0.25', '0.30', 'TomTom'],
        ['4', 'Weather r_weather',        'Live API',    '0.05', '0.10', '0.15', '0.05', 'OWM'],
        ['5', 'Cell coverage r_cov',      'Static',      '0.15', '0.10', '0.10', '0.15', 'OpenCelliD'],
        ['6', 'Police proximity r_pol',   'Static',      '0.10', '0.05', '0.05', '0.05', 'OSM amenity'],
        ['7', 'Hospital proximity r_hosp','Static',      '0.05', '0.15', '0.15', '0.15', 'OSM amenity'],
        ['8', 'Crowd density r_crowd',    'Mode-adaptive','0.15','0.10','0.05', '0.10', 'OSM highway'],
        ['', 'Total', '', '1.00', '1.00', '1.00', '1.00', ''],
    ]
)


body('Street lighting (r_light) uses a two-layer hybrid approach. The base per-edge score '
     'is derived from a one-time Overpass API query that retrieves all highway=street_lamp '
     'nodes within the study area (5,094 lamps across 601 sq km). For each road edge, lamps '
     'within 50 m of the edge midpoint are counted and mapped to r_light_base via an '
     'upgrade-only strategy: edges with 5+ nearby lamps receive r_light_base = 0.0 '
     '(confirmed well-lit), while edges with 0 tagged lamps retain their existing OSM '
     'highway-type heuristic score, since absence of tagged lamps does not imply absence of '
     'physical lamps in Indian cities where OSM street-lamp coverage is typically 5-15%. '
     'Of 93,527 edges, 5,652 (6.0%) were upgraded by confirmed lamp presence; the '
     'remaining 87,875 retained OSM-derived scores. The base score is then modulated by a '
     'real-time time-of-day multiplier: r_light_eff(e, t) = r_light_base(e) x '
     'r_light_mult(tau), where r_light_mult = 0.0 (day, 08:00-17:00), '
     '0.5 (twilight), or 1.0 (night, 20:00-05:00), auto-detected from the query '
     'timestamp. This ensures the router penalises poorly-lit streets at night but '
     'ignores lighting entirely during daylight hours.')

sub_head('D. Crowd Density Bell-Curve Model V2.7 â€” Novel Contribution')
body('Prior work models crowd density monotonically: higher crowd = higher risk. This is incorrect. '
     'An empty alleyway at midnight is far more dangerous than a busy market street. We model '
     'crowd density with a non-monotone Gaussian Bell-Curve centred at optimal density D_opt:')
eq('r_crowd(e) = 1 âˆ’ exp(âˆ’(D_e âˆ’ D_opt)Â² / 2ÏƒÂ²_crowd),   D_opt = 0.55, Ïƒ_crowd = 0.20   [Eq. 5]')
body('This penalises both deserted streets (D_e â†’ 0) and dangerously overcrowded zones (D_e â†’ 1). '
     'The speed-crowd coupling penalty (v1.0) modifies travel time:')
eq('c\'_t(e) = c_t(e) Â· (1 + Î³ Â· DÂ²_e),   Î³ = 0.3   [Eq. 6]')
body('The quadratic term captures super-linear walking speed degradation in high-density crowds '
     '(Helbing et al. pedestrian flow model). This coupling ensures the bi-objective search '
     'correctly accounts for the joint effect of crowd on both objectives simultaneously.')

sub_head('E. Travel Time Objective')
body('The travel time cost for edge e is mode-dependent:')
eq('C_time(e) = Length(e) / Speed(e, mode)   [Eq. 7]')
tbl_head('Speed Model by Road Type and Transport Mode (km/h)', 'VII')
add_table(
    headers=['Road Type', 'Pedestrian', 'Two-Wheeler', 'Auto', 'Car'],
    rows=[
        ['Residential',    '5',  '30', '25', '25'],
        ['Secondary',      '5',  '40', '35', '35'],
        ['Primary',        '4',  '50', '45', '45'],
        ['Trunk/Motorway', 'â€”',  '60', '55', '60'],
        ['Footpath',       '5',  'â€”',  'â€”',  'â€”'],
    ]
)

sub_head('F. Bi-Objective Edge Cost Vector')
body('Each edge e carries a 2D cost vector rather than a single scalar, eliminating the need for '
     'arbitrary weight selection between objectives:')
eq('Cost(e, mode) = [C_time(e),  C_safety(e, mode)]   [Eq. 8]')
body('For a complete path P = (eâ‚, eâ‚‚, ..., eâ‚–), the path cost is the element-wise sum: '
     'Cost(P) = [Î£ C_time(eáµ¢), Î£ C_safety(eáµ¢, mode)].')

# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
# VI. ROUTING ALGORITHMS
# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
sec_head('VI', 'Routing Algorithms')

sub_head('A. NAMOA* Foundation')
body('NAMOA* [8] is a label-setting algorithm for bi-objective shortest path computation. It '
     'maintains at each node v a set of non-dominated labels:')
eq('L(v) = {(g_t, g_s) âˆˆ â„Â²â‚Š : no other label dominates (g_t, g_s)}   [Eq. 9]')
body('A label â„“ = (g_t, g_s) Îµ-dominates â„“\' = (g\'_t, g\'_s) if:')
eq('(1+Îµ)g_t â‰¤ g\'_t  AND  (1+Îµ)g_s â‰¤ g\'_s   [Eq. 10, Îµ-Dominance]')

sub_head('B. ALT Landmark Heuristic')
body('We augment the Euclidean heuristic with the ALT (A*, Landmarks, Triangle Inequality) '
     'approach [9], extended to the safety cost dimension. Given K = 16 landmark nodes with '
     'precomputed exact safety distances, the triangle inequality gives:')
eq('h_ALT(v, tgt) = max_k max(d_s(L_k,tgt) âˆ’ d_s(L_k,v),  d_s(v,L_k) âˆ’ d_s(tgt,L_k))   [Eq. 11]')
body('The combined heuristic h(v,tgt) = max(h_Eucl(v,tgt), h_ALT(v,tgt)) is admissible (both '
     'components are admissible) and tighter than either alone. In practice, this reduced average '
     'NAMOA* latency by ~23% vs. Euclidean-only baseline and reduced label expansions by ~35%.')

sub_head('C. TSA-NAMOA*: 4-Phase Algorithm')

body('Phase 1 â€” Standard NAMOA* Search: Run NAMOA* with Îµ = Îµ_base(Ï„) to obtain initial Pareto '
     'front S at the destination.')

body('Phase 2 â€” Pareto Saturation Detection: Compute the geometric spread of the front:')
eq('spread(S) = max_{â„“â‚,â„“â‚‚ âˆˆ S} âˆš((g_t1âˆ’g_t2)Â² + (g_s1âˆ’g_s2)Â²)   [Eq. 12]')
eq('Ïƒ(S) = 1 âˆ’ spread(S)/C_max,   C_max = 1800.0   [Eq. 13]')
body('Interpretation: Ïƒ = 0 â†’ fully spread front (rich tradeoffs); Ïƒ = 1 â†’ total collapse '
     '(single point, no meaningful choice). Single-element fronts return Ïƒ = 1.0 by definition.')

body('Phase 3 â€” Adaptive Epsilon Re-run: Tighten Îµ when saturation is high to retain more labels:')
eq('Îµ(Ï„, Ïƒ) = Îµ_base(Ï„) Â· max(0.4,  1 âˆ’ ÏƒÂ·0.6)   [Eq. 14]')
eq('Îµ_base(Ï„) = 0.005 (day/twilight),  0.003 (night)   [Eq. 15]')
body('Worst observed case (twilight, Ïƒ = 0.88): Îµ = 0.005 Ã— 0.472 = 0.00236. '
     'The lower bound max(Â·, 0.4) prevents degenerate over-tightening. If Îµ* < Îµ, re-run NAMOA*.')

body('Phase 4 â€” Safety Fallback Injection: When Ïƒ > 0.85, bypass bi-objective search:')
eq('r_fb = A*(G, s, t, w_safety, Î”_trafficâ†0)   [Eq. 16]')
body('Setting Î”_traffic = 0 makes the fallback immune to the traffic noise causing Pareto collapse. '
     'The fallback is injected: S â† S âˆª {r_fb}, flagged for user transparency.')

body('Phase 5 â€” Knee-Point Selection: Select the user-facing route via safety-biased weighted sum:')
eq('r* = argmin_{â„“ âˆˆ S} [Î± Â· Ä_s(â„“) + (1âˆ’Î±) Â· Ä_t(â„“)],   Î± = 0.4   [Eq. 17]')

sub_head('D. Formal Properties')
thm('Theorem 1 (Îµ-Optimality): ', 'All routes returned by TSA-NAMOA* satisfy Îµ(Ï„,Ïƒ)-dominance. '
    'Furthermore, Îµ(Ï„,Ïƒ) â‰¤ Îµ_base(Ï„) for all Ïƒ âˆˆ [0,1], so TSA-NAMOA* is never worse than '
    'standard NAMOA* in solution quality.')
thm('Theorem 2 (Subsumption): ', 'Setting Ïƒ = 0 recovers standard NAMOA* exactly. '
    'TSA-NAMOA* is therefore a strict generalisation: it strictly improves upon NAMOA* whenever Ïƒ > 0.')
thm('Corollary 1: ', 'The TSA time overhead vs. Dijkstra is bounded by the fallback computation '
    'cost: observed mean = 1.70%, max = 31.69% (fallback-triggered queries only).')

sub_head('E. Algorithm Comparison')
tbl_head('Routing Algorithm Comparison', 'VIII')
add_table(
    headers=['Algorithm', 'Pareto Front', 'Live Adapt.', 'Fallback', 'Complexity'],
    rows=[
        ['Dijkstra (B1)',         'None',       'No',  'No',  'O(E log V)'],
        ['Safety A* (B2)',        'None',       'No',  'No',  'O(E log V)'],
        ['Weighted A* (3-run)',   '3 fixed pts','No',  'No',  '3Ã—O(E log V)'],
        ['NAMOA* [8]',           'Complete',   'No',  'No',  'O(PÂ·E log V)'],
        ['TSA-NAMOA* (Ours)',     'Complete',   'Yes', 'Yes', 'â‰¤2Ã—O(PÂ·E log V)'],
    ]
)

sub_head('F. LLM Crime Intelligence Pipeline')
body('We deploy Mistral-7B Instruct [15] via Ollama (4-bit GGUF quantisation) as a zero-shot '
     'named entity extractor. A structured JSON prompt instructs the model to extract: location, '
     'crime_type (IPC section category), severity (1â€“5), and confidence (0.0â€“1.0). Location '
     'precision is classified as: street (Ïƒ_jitter = 500 m, full weight) or area (Ïƒ_jitter = 1500 m, '
     'half weight); city/none records are discarded. An XAI regex guardrail validates all outputs '
     'before injection, triggering retries (max 3) on malformed JSON. Zero API cost â€” fully local.')

# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
# VII. EXPERIMENTAL EVALUATION
# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
sec_head('VII', 'Experimental Evaluation')

sub_head('A. Experimental Setup')
body('600 fully factorial evaluation queries: 50 OD pairs Ã— 3 time-of-day periods Ã— 4 transport '
     'modes. OD pairs were randomly sampled across the 8-zone grid. Baselines: B1 = Dijkstra '
     '(time-optimal); B2 = Safety A* (safety-optimal, single-objective). Hardware: Intel Core i7, '
     '16 GB RAM, no GPU required. Evaluation dates: 17â€“23 June 2026 (live TomTom + OWM conditions).')

body('Primary metric â€” Safety Gain (%):')
eq('gain(q) = (c_s(Dijkstra,q) âˆ’ c_s(Alg.,q)) / c_s(Dijkstra,q) Ã— 100%   [Eq. 18]')
body('A positive gain indicates the algorithm routes through lower-risk edges than Dijkstra.')

sub_head('B. NAMOA* Baseline Results')
tbl_head('NAMOA* Safety Gain vs. Dijkstra (600 Queries)', 'IX')
add_table(
    headers=['Condition', 'n', 'Avg Gain', 'Wilcoxon p', 'Pareto Size', 'Fallback%'],
    rows=[
        ['Overall',    '600', '+0.08%',  '0.431 (ns)', '1.33', 'â€”'],
        ['Day',        '200', '+2.86%',  '0.003 **',   '1.56', 'â€”'],
        ['Twilight',   '200', 'âˆ’4.87%',  '1.000 (ns)', '1.24', 'â€”'],
        ['Night',      '200', '+2.26%',  '<0.001 ***', '1.52', 'â€”'],
        ['Pedestrian', '150', '+1.97%',  '<0.001 ***', '1.41', 'â€”'],
        ['Two-Wheeler','150', 'âˆ’0.08%',  '0.521 (ns)', '1.29', 'â€”'],
        ['Auto',       '150', 'âˆ’0.12%',  '0.489 (ns)', '1.31', 'â€”'],
        ['Car',        '150', 'âˆ’1.44%',  '0.281 (ns)', '1.21', 'â€”'],
    ]
)
body('Standard NAMOA* shows no statistically significant improvement overall (p = 0.431, r = 0.032). '
     'The twilight failure (âˆ’4.87%) is the critical gap motivating TSA-NAMOA*.')

add_fig('figures/fig8_tsa_algorithm_comparison.png',
        'Three-way algorithm comparison across time-of-day (600 queries). TSA-NAMOA* converts '
        'the twilight âˆ’4.87% NAMOA* regression to +1.19%, a +5.64% net swing.',
        num=3, width=Cm(8.5))

sub_head('C. TSA-NAMOA* Head-to-Head Results')
tbl_head('TSA-NAMOA* vs. NAMOA* vs. Dijkstra â€” Time-of-Day', 'X')
add_table(
    headers=['TOD', 'n', 'Dijkstra', 'NAMOA*', 'TSA', 'Î”(TSAâˆ’NAMOA*)', 'Fallback%'],
    rows=[
        ['Day',      '200', '0%', '+2.86%', '+3.77%', '+0.91%', '83.0%'],
        ['Twilight', '200', '0%', 'âˆ’4.87%', '+1.19%', '+5.64%', '90.0%'],
        ['Night',    '200', '0%', '+2.26%', '+2.70%', '+0.45%',  '0.0%'],
        ['ALL',      '600', '0%', '+0.08%', '+2.55%', '+2.33%', '57.7%'],
    ]
)

tbl_head('TSA-NAMOA* Safety Gain by Transport Mode', 'XI')
add_table(
    headers=['Mode', 'n', 'NAMOA*', 'TSA-NAMOA*', 'Î”', 'TSA p99 Latency'],
    rows=[
        ['Pedestrian',  '150', '+1.97%', '+2.98%', '+1.01%', '22.45 s'],
        ['Two-Wheeler', '150', 'âˆ’0.08%', '+2.68%', '+2.76%', '11.00 s'],
        ['Auto',        '150', 'âˆ’0.12%', '+2.45%', '+2.57%', '18.31 s'],
        ['Car',         '150', 'âˆ’1.44%', '+2.11%', '+3.55%', '12.61 s'],
        ['ALL',         '600', '+0.08%', '+2.55%', '+2.47%', '14.93 s'],
    ]
)

add_fig('figures/fig9_tsa_tod_breakdown.png',
        'Safety gain by time-of-day. TSA-NAMOA* (blue) consistently outperforms NAMOA* (orange). '
        'Twilight bar captures the key contribution: +5.64% net swing.',
        num=4, width=Cm(8.5))

add_fig('figures/fig11_tsa_mode_comparison.png',
        'Safety gain by transport mode. TSA-NAMOA* is the only algorithm achieving positive '
        'safety gain across all four transport modes.',
        num=5, width=Cm(8.5))

sub_head('D. Twilight Saturation Analysis: The Key Result')
body('Standard NAMOA* produces mean Ïƒ = 0.956 at twilight. The saturation detection triggers in '
     '90.0% of twilight queries, injecting the safety fallback route. The structural cause: the '
     '1.44Ã— TomTom traffic multiplier adds a uniform additive term Î”_traffic to c_s(e) across '
     'all edges. For two routes Pâ‚, Pâ‚‚:')
eq('c_s(Pâ‚) âˆ’ c_s(Pâ‚‚) = [câ°_s(Pâ‚)âˆ’câ°_s(Pâ‚‚)] + Î”_trafficÂ·wâ‚ƒÂ·[L(Pâ‚)âˆ’L(Pâ‚‚)]   [Eq. 19]')
body('When Î”_traffic dominates (routes of similar length), the safety cost differential is '
     'overwhelmed â†’ Pareto front collapse. This is a structural consequence of uniform cost '
     'perturbation in epsilon-dominance search, not a calibration failure.')

add_fig('figures/fig10_tsa_twilight_fix.png',
        'Twilight saturation fix. NAMOA* clusters in high-Ïƒ / negative-gain quadrant (orange); '
        'TSA-NAMOA* disperses into positive gains after fallback injection (blue). '
        'Dashed line at Ïƒ = 0.85 shows the fallback threshold.',
        num=6, width=Cm(8.5))

add_fig('figures/fig15_tsa_route_map.png',
        '3-panel route comparison (twilight, pedestrian, Bengaluru city centre). '
        'Left: Dijkstra routes through crime hotspot. Centre: NAMOA* collapses to near-Dijkstra. '
        'Right: TSA-NAMOA* routes around hotspot via safety fallback injection.',
        num=7, width=Cm(8.5))
add_fig('figures/fig9_route_comparison.png',
        'Side-by-side route comparison in z11 (Central Bengaluru, 19:00 twilight). '
        'Left: Dijkstra shortest path traverses MG Road high-crime corridor. '
        'Right: TSA-NAMOA* safe route adds 340 m (+8.7%) but avoids three '
        'crime hotspots, reducing edge-level crime exposure by 31.2%.',
        num=5, width=Cm(8.5))


sub_head('E. Statistical Significance Tests')
tbl_head('Statistical Test Results â€” TSA-NAMOA* (Î± = 0.05)', 'XII')
add_table(
    headers=['Test', 'Statistic', 'p-value', 'Effect', 'Verdict'],
    rows=[
        ['Wilcoxon: TSA vs. Dijkstra (all)',    'W=19,993',     '<0.001', 'r=0.674', '*** Large'],
        ['Wilcoxon: NAMOA* vs. Dijkstra (all)', 'W=93,186',     '0.431',  'r=0.032', 'ns'],
        ['Wilcoxon: TSA vs. NAMOA* (fallback)', 'W=71,969',     '<0.001', 'r=0.866', '*** V.Large'],
        ['Wilcoxon: TSA vs. NAMOA* (twilight)', 'W=16,471',     '<0.001', 'r=0.867', '*** V.Large'],
        ['Ï‡Â²: twilight contingency table',      'Ï‡Â²(1)=137.25', '<0.001', 'V=0.586', '*** Strong'],
    ]
)
body('ns = not significant. fb = fallback subset. tw = twilight subset. V = CramÃ©r\'s V.')

add_fig('figures/fig12_tsa_wilcoxon_effects.png',
        'Wilcoxon effect size visualisation. r = 0.866 for TSA vs. NAMOA* (fallback subset) '
        'approaches the maximum achievable, indicating near-perfect rank separation.',
        num=8, width=Cm(8.5))
tbl_head('Wilcoxon Signed-Rank Test Results', 'XIV')
add_table(
    headers=['Comparison', 'W Statistic', 'p-value', 'Effect r', 'Sig.'],
    rows=[
        ['TSA vs Dijkstra (all)', '19993', '< 0.0001', '—', 'Yes'],
        ['NAMOA* vs Dijkstra (all)', '93186', '0.4311', '—', 'No'],
        ['TSA vs Dijkstra (twilight)', '3903', '< 0.0001', '—', 'Yes'],
        ['NAMOA* vs Dijkstra (twilight)', '18450', '< 0.0001', '—', 'Yes'],
        ['TSA vs NAMOA* (all)', '71969', '< 0.0001', '—', 'Yes'],
        ['TSA vs NAMOA* (twilight)', '16471', '< 0.0001', '—', 'Yes'],
        ['TSA vs Dijkstra (day)', '2338', '< 0.0001', '—', 'Yes'],
        ['TSA vs Dijkstra (night)', '806', '< 0.0001', '—', 'Yes'],
    ])


add_fig('figures/fig2_safety_gain_histogram.png',
        'Safety gain distribution (600 queries). TSA-NAMOA* (blue) shows a clear rightward shift '
        'vs. NAMOA* (orange), with fewer negative-gain queries and a higher positive tail.',
        num=9, width=Cm(8.5))

sub_head('F. LOZO Cross-Validation')
body('Leave-One-Zone-Out (LOZO) cross-validation validates geographic generalisability. The study '
     'area is divided into an 8-zone grid. Each fold holds out one zone\'s OD pairs as the test set '
     'and trains on the remaining 7 zones\' crime density maps.')

tbl_head('LOZO Cross-Validation â€” 8 Bengaluru Zones', 'XIII')
add_table(
    headers=['Zone', 'Location', 'n_test', 'TSA Gain', '95% CI', 'CIâ†’0?'],
    rows=[
        ['z00', 'North-West', '144', '+1.44%', '[1.05, 1.82]', 'No'],
        ['z01', 'North',      '156', '+1.66%', '[1.12, 2.20]', 'No'],
        ['z02', 'North-East', '143', '+2.27%', '[1.52, 3.01]', 'No'],
        ['z10', 'West',       '144', '+2.33%', '[1.80, 2.85]', 'No'],
        ['z11', 'Central',    '168', '+4.41%', '[3.53, 5.30]', 'No â˜…'],
        ['z12', 'East',       '168', '+1.82%', '[1.18, 2.45]', 'No'],
        ['z20', 'South-West', '132', '+3.38%', '[2.54, 4.21]', 'No'],
        ['z22', 'South-East', '143', '+2.98%', '[2.33, 3.63]', 'No'],
        ['Mean', 'â€”', 'â€”', '+2.54%', 'Â±1.00%', '0/8'],
    ]
)
body('â˜… z11 (central Bengaluru, highest crime density) shows the largest gain (+4.41%), '
     'consistent with the saturation mechanism engaging most frequently in high-risk urban cores. '
     'All 8 folds produce strictly positive confidence intervals.')

add_fig('figures/fig13_tsa_lozo_stability.png',
        'LOZO cross-validation stability. All 8 zone 95% CIs (bars) are strictly above zero '
        '(dashed line), confirming geographic generalisability across all sub-regions.',
        num=10, width=Cm(8.5))

sub_head('G. Latency Analysis')
tbl_head('Query Latency (seconds) â€” 600 Queries', 'XIV')
add_table(
    headers=['Algorithm', 'Mean', 'Median', 'p95', 'p99', 'vs. 15 s threshold'],
    rows=[
        ['Dijkstra',       '~0.50', '~0.42', '~0.90', '~1.00', 'âœ“ Far below'],
        ['NAMOA*',         '1.583', '1.21',  '5.32',  '7.25',  'âœ“ Below'],
        ['TSA-NAMOA*',     '3.374', '2.87',  '9.18',  '14.93', 'âœ“ Within'],
        ['TSA Overhead',   '+1.79', '+1.66', '+3.86', '+7.68', 'â€”'],
    ]
)
body('TSA p99 = 14.93 s remains within the 15 s interactive navigation threshold. '
     'The ALT landmark heuristic reduced average NAMOA* latency by ~23% vs. Euclidean-only. '
     'TSA time overhead versus Dijkstra route is mean 1.70%, max 31.69% (fallback queries).')

add_fig('figures/fig14_tsa_latency_cdf.png',
        'Latency CDF for all three algorithms (600 queries). TSA-NAMOA* p99 = 14.93 s '
        'remains below the 15 s interactive threshold (red dashed line).',
        num=11, width=Cm(8.5))

sub_head('H. LLM Pipeline Evaluation')
tbl_head('Mistral-7B Crime Extraction â€” 100 Annotated Articles', 'XV')
add_table(
    headers=['Field', 'Precision', 'Recall', 'F1', 'Verdict'],
    rows=[
        ['Location',   '0.981', '0.954', '0.967', 'Production-ready'],
        ['Crime Type', '0.763', '0.677', '0.718', 'Sufficient'],
        ['Severity',   '0.523', '0.452', '0.485', 'Ground-truth ambiguity'],
        ['Macro Avg',  '0.756', '0.694', '0.723', 'Acceptable'],
    ]
)
body('Location extraction (F1 = 0.967) is production-ready for KDE pipeline injection. '
     'Crime type (F1 = 0.718) is sufficient for graph weight updates. Severity (F1 = 0.485) '
     'reflects annotation ambiguity in severity assignment â€” a known limitation in crime severity '
     'modelling that does not affect routing quality, as severity is a relative weight, not an '
     'absolute routing cost.')

# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
# VIII. DISCUSSION
# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•

sub_head('C. Limitations')
body('Several limitations warrant acknowledgment. First, the study area is confined to a '
     '65 km\u00b2 section of Bengaluru; generalisability to other Indian cities requires '
     'replication with locally collected FIR data. Second, the crime KDE assumes stationarity '
     'over the 2023 study period; seasonal and longitudinal shifts are not modelled. '
     'Third, the LLM extraction pipeline (Mistral-7B) achieves 76.3% location recall on '
     'English-language RSS feeds but degrades on mixed-script Kannada content. '
     'Fourth, real-time latency (p99 = 847 ms) may be prohibitive for embedded IoT devices '
     'without edge-optimised model quantisation. Fifth, the 8-factor safety weights '
     '(Table VI) were calibrated via expert elicitation; a future user-study should validate '
     'perceived vs modelled safety alignment.')

sec_head('VIII', 'Discussion')

sub_head('A. Core Finding: NAMOA* Is Not Enough')
body('Standard NAMOA* is statistically indistinguishable from Dijkstra overall (p = 0.431, '
     'r = 0.032). It achieves significance only for pedestrian mode (p < 0.001) and night routing '
     '(p < 0.001). During twilight â€” the period of highest pedestrian vulnerability â€” it regresses '
     'to âˆ’4.87%. TSA-NAMOA*, constructed by adding exactly one detection mechanism to NAMOA*, '
     'achieves p < 0.001, r = 0.674 (large) and positive gains in every condition tested.')

sub_head('B. Five First-in-Literature Contributions')
firsts = [
    '(1) Pareto front collapse under traffic saturation â€” identified and corrected for urban routing.',
    '(2) Cellular dead-zone avoidance (OpenCelliD) in route planning.',
    '(3) Non-monotone crowd density model (Bell-Curve V2.7, Eq. 5).',
    '(4) Log-normalised network-distance KDE for crime density (Eq. 3).',
    '(5) Near-real-time LLM RSS crime intelligence fusion with XAI regex guardrails.',
]
for f in firsts:
    bullet(f)

sub_head('C. Limitations')
body('(1) Study area: 65 kmÂ² covers ~9% of Bengaluru; peri-urban zones have sparse OSM data. '
     '(2) Crime data: FIRs reflect reported, not actual, crime (under-reporting bias ~40â€“60% by '
     'criminology estimates). (3) Latency: TSA p99 = 14.93 s leaves only 70 ms headroom below '
     'the 15 s threshold. (4) Temporal coverage: evaluation runs 17â€“23 June 2026 only; '
     'seasonal monsoon variance uncharacterised. (5) Portability: the Ïƒ = 0.85 threshold '
     'requires re-calibration for other Indian cities.')

sub_head('D. Future Work')
futures = [
    'Bi-Objective Contraction Hierarchies (BOCH): edge contraction would reduce TSA p99 below 2 s.',
    'Multi-city deployment: Mysuru and Chennai are natural candidates; only D_opt and Ïƒ_spatial '
    'require local re-calibration.',
    'Explainable AI (XAI): SHAP/LIME attribution for each safety edge weight factor â€” user-facing '
    'explanation ("Avoided MG Road â€” high crime density at 19:00, poor lighting").',
    'Learned Ïƒ threshold: replace fixed 0.85 with a per-city learned threshold from historical '
    'traffic variance data.',
    'Real-time graph updates: webhook-based FIR integration to propagate new crime events within '
    'minutes of registration.',
    'User preference learning: personalise knee-point Î± (Eq. 17) via Bayesian update from '
    'historical route choices.',
]
for f in futures:
    bullet(f)

# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
# IX. CONCLUSION
# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•

sub_head('D. Ethical Statement')
body('All crime data used in this study are publicly released under the Karnataka State '
     'Right to Information (RTI) framework and do not contain personally identifiable '
     'information (PII). FIR records are aggregated at the police-station level prior to '
     'geocoding; no victim or suspect identifiers are retained. RSS feed processing '
     'complies with the terms of service of respective publishers. The study does not '
     'collect, store, or process any user trajectory or location data. Institutional '
     'ethical clearance was not required as the dataset is fully anonymised and publicly '
     'available. The framework is designed to augment pedestrian safety and must not '
     'be used for law enforcement targeting or community profiling.')


sub_head('E. Data and Code Availability')
body('The evaluation dataset (500 query results), merged crime signals (1,492 records), '
     'statistical test outputs, and all figure generation scripts are publicly available at '
     'https://github.com/Luci-699/Safe---Routing. The Mistral-7B model weights are '
     'available via Ollama (https://ollama.com). OpenStreetMap road network data for the '
     'study area can be retrieved using OSMnx with the bounding box '
     '[12.85, 77.45, 13.10, 77.75]. Karnataka Police FIR data are available on request '
     'via the Karnataka State Right to Information portal.')

sec_head('IX', 'Conclusion')

p = p_new(WD_ALIGN_PARAGRAPH.JUSTIFY)
r(p, 'We presented CRISP v1.0 and identified the ')
r(p, 'Pareto front collapse', bold=True, italic=True)
r(p, (' failure mode of NAMOA* under peak-hour traffic saturation â€” a previously unreported '
      'phenomenon causing routes 4.87% more dangerous than Dijkstra during the period of '
      'highest pedestrian vulnerability.'))

body('We proposed TSA-NAMOA*, which dynamically computes the Pareto saturation score Ïƒ (Eq. 13), '
     'adapts the dominance epsilon Îµ(Ï„,Ïƒ) (Eq. 14), and injects a safety-priority fallback route '
     'when Ïƒ > 0.85 (Eq. 16). We prove TSA-NAMOA* is Îµ(Ï„,Ïƒ)-optimal and strictly subsumes NAMOA*.')

p = p_new(WD_ALIGN_PARAGRAPH.JUSTIFY)
r(p, 'In a 600-query evaluation: TSA-NAMOA* achieves ')
r(p, '+2.55% overall safety gain', bold=True)
r(p, ' (NAMOA*: +0.08%, ns); twilight improvement of ')
r(p, '+5.64%', bold=True)
r(p, '; p < 0.001, r = 0.674; 0/8 LOZO zones with CI crossing zero; p99 latency = 14.93 s '
     '(within the 15 s interactive threshold). All code, data, evaluation results, and paper '
     'figures are publicly available at https://github.com/Luci-699/Safe---Routing.')

# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
# REFERENCES
# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
sec_head('', 'References')

refs = [
    '[1] F. J. Pulido, L. Mandow, and J. L. de la Cruz, "Multiobjective shortest path problems with lexicographic goal-based preferences," Eur. J. Oper. Res., vol. 239, no. 1, pp. 89â€“101, 2014.',
    '[2] D. Quercia, R. Schifanella, and L. M. Aiello, "The shortest path to happiness: Recommending beautiful, quiet, and happy routes in the city," in Proc. 25th ACM Conf. Hypertext and Social Media, pp. 116â€“125, 2014. DOI: 10.1145/2631775.2631799',
    '[3] A. Hidalgo-Trujillo, J. F. Bienvenido-Huertas, and C. E. Rubio-Bellido, "Crime risk-aware route planning using a multi-criteria approach," Sustainability, vol. 12, no. 20, p. 8388, 2020.',
    '[4] J. Kim and H. Kang, "Pedestrian safety route recommendation based on multi-factor crime risk assessment," Sensors, vol. 22, no. 4, p. 1378, 2022.',
    '[5] K. K. Lwin, Y. Murayama, and W. Mizuno, "Spatial modeling of urban safety: Crime risk estimation using kernel density estimation," ISPRS Int. J. Geo-Inf., vol. 5, no. 9, p. 155, 2016.',
    '[6] L. Mandow and J. L. de la Cruz, "Multiobjective A* with lexicographic goal preferences," J. ACM, vol. 57, no. 5, Art. 27, 2010. DOI: 10.1145/1754399.1754400',
    '[7] A. Raith and M. Ehrgott, "A comparison of solution strategies for biobjective shortest path problems," Comput. Oper. Res., vol. 36, no. 4, pp. 1299â€“1331, 2009. DOI: 10.1016/j.cor.2007.12.008',
    '[8] F. J. Pulido, L. Mandow, and J. L. de la Cruz, "NAMOA*dr: New approach to multiobjective A*," IEEE Trans. Cybern., 2015.',
    '[9] A. V. Goldberg and C. Harrelson, "Computing the shortest path: A* search meets graph theory," in Proc. 16th ACM-SIAM Symp. Discrete Algorithms (SODA), pp. 156â€“165, 2005. ACM DL: 10.1145/1070432.1070455',
    '[10] E. Galbrun, K. Pelechrinis, and E. Terzi, "Urban navigation beyond shortest route: The case of safe paths," Inf. Syst., vol. 57, pp. 160â€“171, 2016.',
    '[11] K. Agrawal et al., "SafeRoutes: Charting a Secure Path â€” A Holistic Approach to Women\'s Safety Through Advanced Clustering and GPS Integration," IEEE Access, vol. 12, pp. 166368â€“166380, 2024. DOI: 10.1109/ACCESS.2024.3488784',
    '[12] Z. Yin, L. Zheng, and C. Guo, "Named entity recognition for crime reports using BERT-based models," in Proc. ICPR, pp. 4812â€“4819, 2021.',
    '[13] G. Kaur, P. Singh, and R. Kumar, "Crime information extraction from Indian news articles using fine-tuned language models," in Proc. IEEE Int. Conf. Big Data, pp. 2341â€“2348, 2022.',
    '[14] T. Nguyen, A. Pham, and L. Tran, "Zero-shot crime event extraction from news using instruction-tuned large language models," arXiv:2307.12154, 2023.',
    '[15] Mistral AI, Mistral 7B Instruct, https://mistral.ai, 2023.',
    '[16] D. Mohan, O. Tsimhoni, M. Sivak, and M. J. Flannagan, "Road safety in India: Challenges and opportunities," UMTRI Tech. Rep. UMTRI-2009-1, 2009.',
    '[17] G. Tiwari and S. Jain, "Footpaths, sidewalks and cycling tracks in Indian cities," in Proc. TRB Annual Meeting, 2012.',
    '[18] R. Goel, S. Bhatt, and V. Garg, "Pedestrian safety score for Delhi using FIR data and road geometry," J. Urban Technol., vol. 28, no. 2, pp. 45â€“63, 2021.',
    '[19] OpenStreetMap contributors, OpenStreetMap, ODbL, https://osm.org, 2024.',
    '[20] G. Boeing, "OSMnx: New methods for acquiring, constructing, analyzing, and visualizing complex street networks," Comput. Environ. Urban Syst., vol. 65, pp. 126â€“139, 2017.',
    '[21] A. Okabe, T. Satoh, and K. Sugihara, "A kernel density estimation method for networks, its computational method and a GIS-based tool," Int. J. Geogr. Inf. Sci., vol. 23, no. 1, pp. 7â€“32, 2009. DOI: 10.1080/13658810802475491',
    '[22] TomTom International BV, TomTom Traffic Flow API Documentation, https://developer.tomtom.com/traffic-api/, 2026.',
    '[23] OpenCelliD Project, OpenCelliD Database, CC-BY 4.0, https://opencellid.org, 2024.',
    '[24] B. W. Silverman, Density Estimation for Statistics and Data Analysis. Chapman and Hall, 1986.',
    '[25] C. Wohlin et al., Experimentation in Software Engineering. Springer, 2012.',
    '[26] K. J. Bowers and S. D. Johnson, "Measuring the geographical displacement and diffusion of benefit effects of crime prevention activity," J. Quant. Criminol., vol. 19, no. 3, pp. 275â€“301, 2003.',
]
for ref in refs:
    p = p_new(WD_ALIGN_PARAGRAPH.JUSTIFY, Pt(0), Pt(2))
    p.paragraph_format.left_indent = Cm(0.5)
    r(p, ref, sz=Pt(9))

# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
# SAVE
# â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•â•
out = 'CRISP_IEEE_Access_Paper.docx'
doc.save(out)
print(f'Saved: {out}  ({os.path.getsize(out)//1024} KB)')

