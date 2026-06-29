::: IEEEkeywords
Safe routing, near-real-time navigation, Indian urban streets,
multi-objective optimisation, NAMOA\*, TSA-NAMOA\*, Pareto saturation
detection, pedestrian safety, crime risk modelling, LLM intelligence
extraction, Bengaluru, urban mobility.
:::

# Introduction {#sec:intro}

## Motivation

Navigation systems such as Google Maps and Apple Maps optimise
exclusively for travel time or distance. For pedestrians and vulnerable
road users in Indian cities, this is insufficient. In Bengaluru ---
India's third-largest city by GDP --- 1,259 First Information Reports
(FIRs) were recorded across a 65 km$^2$ study area in 2023 alone. The
evening peak-hour traffic multiplier of $1.44\times$ creates conditions
under which safety-agnostic routing fails most severely: the
time-optimal path routinely passes through crime hotspots while a safer
alternative exists at trivial time cost.

The problem is structurally two-dimensional. A user's routing preference
lives in a cost space spanned by travel time $g_t \in \mathbb{R}^+$ and
accumulated safety risk $g_s \in \mathbb{R}^+$; no single scalar
objective captures this tradeoff. Multi-objective routing algorithms ---
specifically [NAMOA\*]{.smallcaps} [@pulido2014] --- recover the full
Pareto-optimal frontier and expose these tradeoffs explicitly. However,
as this work demonstrates, standard [NAMOA\*]{.smallcaps} exhibits a
critical failure under real-world dynamic conditions that has not been
previously reported.

## The Research Gap: Pareto Front Collapse

Prior work addresses either static crime overlays on routing graphs
[@quercia2014; @lwin2016; @hidalgo2020; @kim2022], single-objective
safety routing ignoring travel time [@mandow2010], or bi-objective
routing without adaptation to dynamic conditions
[@raith2009; @pulido2014]. **The Pareto saturation failure mode we
identify has not been previously reported**: standard
[NAMOA\*]{.smallcaps} produces routes 4.87% more dangerous than Dijkstra
at peak hour --- a systematic failure in exactly the scenario where
safety routing is most needed.

During peak-hour traffic, the TomTom live traffic API reports a
$1.44\times$ congestion multiplier. This additive perturbation is
applied uniformly across the entire road network, compressing the
inter-route safety cost differentiation. As a result, the Pareto front
collapses from a distributed set of tradeoff points to a near-degenerate
single point (average front size: 1.12 labels at twilight vs. 1.48 at
night). The knee-point selector --- designed to find a balanced
safety-time tradeoff --- degrades to selecting the time-dominated
extreme when no meaningful tradeoff exists.

## Contributions

- An 8-factor dynamic safety risk engine with 2 live API factors (TomTom
  traffic, OpenWeatherMap), a novel crowd density Bell-Curve model
  (V2.7), and a speed-crowd coupling penalty (v1.0), applied across 4
  transport mode profiles.

- A full [NAMOA\*]{.smallcaps} baseline with adaptive epsilon-dominance
  ($\varepsilon = 0.003$ night, $0.005$ day/twilight), safety-biased
  knee-point selection ($\alpha = 0.4$), and ALT landmark heuristic
  [@goldberg2005] with 16 precomputed landmarks reducing label
  expansions by ${\sim}35\%$.

- **[TSA-NAMOA\*]{.smallcaps}**: Pareto saturation detection with
  adaptive epsilon $\varepsilon(\tau,\sigma)$ and safety-priority
  fallback injection when $\sigma > 0.85$. We prove that
  [TSA-NAMOA\*]{.smallcaps} provably subsumes standard
  [NAMOA\*]{.smallcaps} as a special case ($\sigma = 0$).

- A Mistral-7B LLM pipeline consuming 4 Indian RSS feeds for
  near-real-time crime intelligence extraction (Macro F1 $= 0.723$,
  Location F1 $= 0.967$).

- A reproducible 600-query evaluation with 4 statistical tests and LOZO
  cross-validation; all code and data publicly released.

## Paper Organisation

Section [2](#sec:related){reference-type="ref" reference="sec:related"}
reviews related work.
Section [3](#sec:architecture){reference-type="ref"
reference="sec:architecture"} describes the system architecture.
Section [4](#sec:methodology){reference-type="ref"
reference="sec:methodology"} presents the mathematical formulation of
the risk engine, [NAMOA\*]{.smallcaps}, and [TSA-NAMOA\*]{.smallcaps}.
Section [5](#sec:evaluation){reference-type="ref"
reference="sec:evaluation"} presents evaluation results.
Section [6](#sec:discussion){reference-type="ref"
reference="sec:discussion"} discusses findings and limitations.
Section [7](#sec:conclusion){reference-type="ref"
reference="sec:conclusion"} concludes.

# Related Work {#sec:related}

## Crime-Aware Routing

Quercia et al. [@quercia2014] introduced *happy* and *beautiful* route
recommendations using Flickr and Google Street View sentiment data,
establishing that users value safety perception over pure time
efficiency. Galbrun et al. [@galbrun2016] formalised safe urban
navigation as a bi-criteria shortest path problem on Helsinki data,
finding that pedestrians accept 12--18% longer routes for safety. Kim
and Kang [@kim2022] proposed a multi-factor pedestrian safety score
incorporating crime statistics, lighting, and road type for Korean
cities.

These works share two limitations addressed by our system: (i) they use
static risk maps without live dynamic factors, and (ii) they employ
single-objective or bi-Dijkstra approaches that cannot represent the
full Pareto front of tradeoffs.

Most recently, Agrawal et al. [@agrawal2024] proposed SafeRoutes, an
IEEE Access 2024 framework employing K-Means and Gaussian Mixture Model
clustering to classify urban zones by composite safety risk and alert
users via GPS. While effective for zone-level safety awareness,
SafeRoutes does not perform route optimisation on the road network and
cannot provide Pareto-optimality guarantees or respond to Pareto front
collapse under traffic saturation --- precisely the gaps
[TSA-NAMOA\*]{.smallcaps} addresses.

## Multi-Objective Shortest Path and NAMOA\*

Raith and Ehrgott [@raith2009] provide a comprehensive comparison of
bi-objective shortest path algorithms. The [NAMOA\*]{.smallcaps}
algorithm [@pulido2014] extends A\* to the multi-objective setting by
maintaining label sets $\mathcal{L}(v) = \{(g_t, g_s)\}$ per node $v$,
representing non-dominated cost vectors. Epsilon-dominance relaxation
[@mandow2010] prunes labels within $\varepsilon$ fraction of a
dominating label, trading small optimality loss for substantial search
speedup.

The ALT (A\*, Landmarks, Triangle Inequality) heuristic [@goldberg2005]
precomputes exact distances from landmark nodes to derive tight
lower-bound heuristics. We extend this to the bi-objective safety cost
space in Section [4.3.2](#subsec:alt){reference-type="ref"
reference="subsec:alt"}.

## LLM for Crime Intelligence Extraction

Named entity recognition for crime reports has been studied with
BERT-based models [@yin2021] and fine-tuned transformers [@kaur2022].
Zero-shot extraction using instruction-tuned LLMs [@nguyen2023] achieves
competitive performance without task-specific fine-tuning. Our pipeline
(Mistral-7B Instruct [@mistral2023], 4-bit quantised) follows this
approach in Indian RSS feeds in English and mixed English-Kannada
contexts --- a novel application domain.

## Indian Urban Safety

Mohan et al. [@mohan2009] document the disproportionate vulnerability of
pedestrians in Indian cities. Tiwari and Jain [@tiwari2012] quantify
footpath coverage deficits in major Indian cities. Goel et
al. [@goel2021] pioneered FIR-based pedestrian safety scoring for Delhi
--- the closest prior work to our Bengaluru study. Our contribution
extends this line with multi-objective routing integration and live data
pipelines not present in prior Indian urban safety work.

# System Architecture {#sec:architecture}

## Overview

CRISP v1.0 is a layered system with four tiers, illustrated in
Fig. [1](#fig:arch){reference-type="ref" reference="fig:arch"}.

<figure id="fig:arch" data-latex-placement="!t">
<img src="figures/fig0_system_architecture.png" />
<figcaption>CRISP v1.0 system architecture. Tier 1 ingests
static and live data; Tier 2 computes 8-factor safety edge weights with
ALT landmark precomputation; Tier 3 executes the 4-phase <span
class="smallcaps">TSA-NAMOA*</span> pipeline; Tier 4 provides Mistral-7B
LLM crime intelligence.</figcaption>
</figure>

- **Tier 1 --- Data Ingestion:** OSM road graph, FIR crime records,
  OpenCelliD cellular coverage, 4 Indian RSS news feeds.

- **Tier 2 --- Graph Engine:** 8-factor safety cost per edge with ALT
  landmark precomputation ($h = \max(h_\text{Euclidean}, h_\text{ALT})$,
  16 landmarks, 7 precomputed pkl files).

- **Tier 3 --- Routing Engine:** [TSA-NAMOA\*]{.smallcaps} 4-phase
  pipeline (search $\to$ $\sigma$ detection $\to$ adaptive $\varepsilon$
  re-run $\to$ fallback injection).

- **Tier 4 --- Intelligence:** Mistral-7B LLM pipeline for hourly crime
  extraction from RSS feeds.

## Road Network Graph {#subsec:graph}

The routing graph $\mathcal{G}= (V, E)$ is built from OpenStreetMap
[@osm2024] for a $65~\text{km}^2$ area covering central-north Bengaluru
(lat: $12.85$--$13.10$ N, lon: $77.45$--$77.75$ E) using OSMnx
[@boeing2017], projected to EPSG:32643 for metre-accurate distance
computation. After preprocessing:
$$|V| = 46{,}428 \text{ nodes}, \qquad |E| = 93{,}527 \text{ directed edges.}$$
Vehicle-only motorways are excluded for pedestrian mode; footpaths and
pedestrian areas are retained. Each edge $e \in E$ carries two cost
components: travel time $c_t(e) \in \mathbb{R}^+$ and safety cost
$c_s(e) \in \mathbb{R}^+$, described fully in
Section [4](#sec:methodology){reference-type="ref"
reference="sec:methodology"}.

# Mathematical Methodology {#sec:methodology}

## Spatiotemporal Crime Density: Log-Normalised Network-Distance KDE {#subsec:kde}

The crime density factor $r_\text{crime}(e)$ is computed via Kernel
Density Estimation (KDE) over the set of $N = 1{,}492$ spatially
jittered crime events $\{(p_i, t_i)\}_{i=1}^N$, using *network distance*
rather than Euclidean distance. This distinction is critical: Euclidean
KDE systematically over-estimates density near physical barriers such as
building blocks, as demonstrated by Okabe et al. [@okabe2009], Xie and
Yan [@xie2008], and Yamada and Thill [@yamada2004].

### Geocoding and Gaussian Spatial Jitter

FIR records report only the name of the police station. We built a
55-entry verified dictionary mapping police station names to coordinates
via OSM Nominatim (maximum offset $< 500$ m). To prevent coordinate
stacking artifacts in KDE computation --- where 40+ crimes share a
single coordinate, creating massive artificial spikes --- we apply
Gaussian spatial jitter: $$\begin{equation}
  \tilde{p}_i = p_i + \boldsymbol{\delta}_i, \quad \boldsymbol{\delta}_i \sim \mathcal{N}(\mathbf{0},\, \sigma_\text{jitter}^2 \mathbf{I}),
  \label{eq:jitter}
\end{equation}$$ where $\sigma_\text{jitter} = 75$ m. This methodology
is grounded in established geomasking practice
[@armstrong1999; @chainey2005]. Since
$\sigma_\text{jitter} \ll \sigma_\text{KDE}$ (ratio $= 0.15$), the
resulting density surface is statistically unaffected [@silverman1986].

### Network-Distance KDE with Temporal Decay

For each edge midpoint $q_e$, the raw crime density is:
$$\begin{equation}
  \hat{\rho}(q_e) = \sum_{i=1}^{N}
    \underbrace{\exp\!\left(-\frac{d_G(q_e,\, \tilde{p}_i)^2}{2\sigma_\text{road}^2}\right)}_{\text{spatial decay}}
    \cdot
    \underbrace{\exp\!\left(-\lambda\, \Delta t_i\right)}_{\text{temporal decay}},
  \label{eq:kde_raw}
\end{equation}$$ where $d_G(\cdot,\cdot)$ is the shortest-path (network)
distance on $\mathcal{G}$, $\sigma_\text{road} = 500$ m is the spatial
bandwidth, $\lambda = 0.01\,\text{day}^{-1}$ is the temporal decay
constant (half-life: $\ln 2 / \lambda \approx 69$ days), and
$\Delta t_i$ is the age of event $i$ in days. Using network distance
instead of Euclidean distance correctly weights each crime by how
reachable it is via the road network, not by straight-line proximity.

### Log-Normalisation

Direct use of $\hat{\rho}(q_e)$ creates cliff-artifacts at hotspot
boundaries. We apply log-normalisation to ensure a smooth, bounded
output: $$\begin{equation}
  r_\text{crime}(e) = \frac{\log\!\left(1 + \hat{\rho}(q_e)\right)}{\log\!\left(1 + \hat{\rho}_\text{max}\right)},
  \label{eq:kde_norm}
\end{equation}$$ where
$\hat{\rho}_\text{max} = \max_{e \in E} \hat{\rho}(q_e)$, ensuring
$r_\text{crime}(e) \in [0, 1]$ with smooth, concave decay away from
hotspots.

## 8-Factor Safety Risk Engine {#subsec:risk_engine}

Each edge $e$ of length $L_e$ carries a safety cost: $$\begin{equation}
  c_s(e) = L_e \cdot \left(1 + \kappa \sum_{i=1}^{8} w_i(\text{mode}, \tau) \cdot r_i(e)\right) + \Delta_\text{weather} + \Delta_\text{traffic},
  \label{eq:safety_cost}
\end{equation}$$ where $\kappa = 4.0$ is a scaling constant,
$\tau \in \{\text{day, twilight, night}\}$ denotes time-of-day, and
$\Delta_\text{weather}$, $\Delta_\text{traffic}$ are live API deltas
injected at query time via the TomTom Traffic Flow API [@tomtom2026] and
OpenWeatherMap, respectively.

::: {#tab:risk_factors}
   \#  Factor                                    Type        Weight Range      Source
  ---- ------------------------------------ --------------- -------------- --------------
   1   Crime density $r_\text{crime}$        Static (KDE)     0.25--0.28    KSP FIR 2023
   2   Street lighting $r_\text{light}$      Static (TOD)     0.15--0.20      OSM tags
   3   Traffic flow $r_\text{traffic}$         **Live**       0.10--0.15     TomTom API
   4   Weather $r_\text{weather}$              **Live**       0.05--0.10      OWM API
   5   Cell coverage $r_\text{cov}$             Static        0.08--0.12     OpenCelliD
   6   Police proximity $r_\text{pol}$          Static        0.05--0.08    OSM amenity
   7   Hospital proximity $r_\text{hosp}$       Static        0.05--0.08    OSM amenity
   8   Crowd density $r_\text{crowd}$        Mode-adaptive    0.08--0.15    OSM highway

  : 8-Factor Safety Risk Engine
:::

### Crowd Density Bell-Curve Model (V2.7)

Prior work models crowd density as a monotone risk factor: higher crowd
implies higher risk. This is incorrect for pedestrians. An empty
alleyway at midnight is far more dangerous than a busy market street. We
model crowd density with a *Gaussian Bell-Curve* centred at the optimal
pedestrian density $D_\text{opt}$: $$\begin{equation}
  r_\text{crowd}(e) = 1 - \exp\!\left(-\frac{(D_e - D_\text{opt})^2}{2\sigma_\text{crowd}^2}\right),
  \label{eq:crowd_bell}
\end{equation}$$ where $D_e \in [0, 1]$ is the normalised crowd density
of edge $e$ (derived from OSM highway class and time-of-day estimates),
$D_\text{opt} = 0.55$ is the optimal density (lively but not
overcrowded), and $\sigma_\text{crowd} = 0.20$. This formulation
penalises both deserted streets ($D_e \to 0$, where
$r_\text{crowd} \to 1 - e^{-D_\text{opt}^2/2\sigma^2} \approx 0.55$) and
dangerously overcrowded pedestrian zones ($D_e \to 1$, where
$r_\text{crowd} \to 1 - e^{-(1-D_\text{opt})^2/2\sigma^2} \approx 0.55$),
reaching a minimum risk of 0 at $D_e = D_\text{opt}$.

### Speed-Crowd Coupling Penalty (v1.0)

Crowd density also affects travel time through speed reduction. The
free-flow travel time $c_t(e)$ is modified by a crowd-induced speed
penalty: $$\begin{equation}
  c_t'(e) = c_t(e) \cdot \left(1 + \gamma\, D_e^2\right),
  \label{eq:speed_penalty}
\end{equation}$$ where $\gamma = 0.3$ is the crowd-speed coupling
coefficient. The quadratic term $D_e^2$ captures the super-linear
degradation of walking speed in high-density crowds (consistent with the
Helbing et al. pedestrian flow model). This coupling ensures that the
bi-objective search correctly accounts for the joint effect of crowd on
both safety and time objectives simultaneously.

### Mode-Adaptive Weight Profiles

Weights $w_i(\text{mode}, \tau)$ vary by transport mode and time-of-day.
Pedestrians carry maximum crime ($w_1 = 0.28$) and lighting
($w_2 = 0.20$) weight. Enclosed cars carry maximum traffic weight
($w_3 = 0.30$) and reduced crime risk ($w_1 = 0.15$). Night TOD
increases lighting weight by $1.5\times$; twilight increases traffic
weight by $1.44\times$ (measured TomTom peak multiplier). The full
$4 \times 8$ weight matrix is provided in the supplementary material
available at the project repository.

## NAMOA\* Foundation {#subsec:namoa}

[NAMOA\*]{.smallcaps} [@pulido2014] is a label-setting algorithm for
bi-objective shortest path computation. It maintains at each node $v$ a
set of non-dominated labels:
$$\mathcal{L}(v) = \{(g_t, g_s) \in \mathbb{R}^2_+ : \text{no other label dominates } (g_t,g_s)\},$$
where each label $\ell = (g_t, g_s)$ represents the accumulated (time,
safety) cost along some path from source $s$ to $v$.

::: definition
**Definition 1** ($\varepsilon$-Dominance). *Label $\ell = (g_t, g_s)$
$\varepsilon$-dominates label $\ell' = (g_t', g_s')$ if and only if:
$$\begin{equation}
    (1+\varepsilon)\, g_t \leq g_t' \quad \text{and} \quad (1+\varepsilon)\, g_s \leq g_s'.
    \label{eq:eps_dom}
  
\end{equation}$$*
:::

A new label $\ell'$ at node $v$ is pruned if it is
$\varepsilon$-dominated by any existing label in $\mathcal{L}(v)$. The
$\varepsilon$-dominance relaxation [@mandow2010] reduces label
proliferation while bounding solution quality: all returned solutions
are within a factor $(1+\varepsilon)$ of the true Pareto front.

### Euclidean Admissible Heuristic

The standard Euclidean heuristic: $$\begin{equation}
  h_\text{Eucl}(v,\, \text{tgt}) = \frac{d_\text{Eucl}(v,\, \text{tgt})}{v_\text{max}},
  \label{eq:eucl_heur}
\end{equation}$$ where $v_\text{max}$ is the maximum traversal speed, is
admissible (never over-estimates true cost).

### ALT Landmark Heuristic {#subsec:alt}

We augment the Euclidean heuristic with the ALT (A\*, Landmarks,
Triangle Inequality) approach [@goldberg2005], extended to the safety
cost dimension. Given a set of $K = 16$ landmark nodes
$\{L_1, \ldots, L_K\} \subset V$ with precomputed exact safety
distances, the triangle inequality on the safety cost metric gives:
$$\begin{align}
  d_s(v,\, \text{tgt}) &\geq d_s(L_k,\, \text{tgt}) - d_s(L_k,\, v), \label{eq:tri1} \\
  d_s(v,\, \text{tgt}) &\geq d_s(v,\, L_k) - d_s(\text{tgt},\, L_k). \label{eq:tri2}
\end{align}$$ Taking the maximum over all landmarks: $$\begin{equation}
  h_\text{ALT}(v,\, \text{tgt}) = \max_{k=1}^{K} \max\!\left(d_s(L_k, \text{tgt}) - d_s(L_k, v),\; d_s(v, L_k) - d_s(\text{tgt}, L_k)\right).
  \label{eq:alt_heur}
\end{equation}$$

::: lemma
**Lemma 1** (Admissibility of $h_\text{ALT}$).
*$h_\text{ALT}(v, \text{tgt}) \leq d_s(v, \text{tgt})$ for all
$v \in V$.*
:::

::: proof
*Proof.* By the triangle inequality applied to the shortest-path metric
$d_s$, both terms in [\[eq:tri1\]](#eq:tri1){reference-type="eqref"
reference="eq:tri1"}--[\[eq:tri2\]](#eq:tri2){reference-type="eqref"
reference="eq:tri2"} are lower bounds on $d_s(v, \text{tgt})$. Their
maximum is therefore also a lower bound. 0◻ ◻
:::

The combined heuristic used in [TSA-NAMOA\*]{.smallcaps} is:
$$\begin{equation}
  h(v,\, \text{tgt}) = \max\!\left(h_\text{Eucl}(v,\, \text{tgt}),\; h_\text{ALT}(v,\, \text{tgt})\right).
  \label{eq:combined_heur}
\end{equation}$$ This is admissible (maximum of two admissible
heuristics is admissible) and tighter than either alone. In practice,
[\[eq:combined_heur\]](#eq:combined_heur){reference-type="eqref"
reference="eq:combined_heur"} reduced average [NAMOA\*]{.smallcaps}
latency by ${\sim}23\%$ vs. the Euclidean-only baseline.

## TSA-NAMOA\*: Temporal Safety-Adaptive NAMOA\* {#subsec:tsa}

### Pareto Saturation Score $\sigma$ {#subsubsec:sigma}

After Phase 1 ([NAMOA\*]{.smallcaps} search) returns the Pareto front
$\mathcal{S}$ at the destination, we quantify its degeneracy. The
geometric spread of the front is: $$\begin{equation}
  \text{spread}(\mathcal{S}) = \max_{\ell_1, \ell_2 \in \mathcal{S}} \sqrt{(g_{t,1} - g_{t,2})^2 + (g_{s,1} - g_{s,2})^2}.
  \label{eq:spread}
\end{equation}$$ The Pareto saturation score normalises this against the
maximum possible spread: $$\begin{equation}
  \sigma(\mathcal{S}) = 1 - \frac{\text{spread}(\mathcal{S})}{C_\text{max}}, \qquad C_\text{max} = 1800.0,
  \label{eq:sigma}
\end{equation}$$ where $C_\text{max}$ is the empirical 95th-percentile
spread calibrated from 600 non-twilight queries. Interpretation:
$\sigma = 0$ denotes a fully spread Pareto front (rich tradeoff
diversity); $\sigma = 1$ denotes a single-point front (total collapse,
no meaningful choice). Single-element fronts ($|\mathcal{S}| = 1$)
return $\sigma = 1.0$ by definition.

### Adaptive Epsilon $\varepsilon(\tau, \sigma)$

When saturation is high, a tighter $\varepsilon$ forces the algorithm to
retain more labels and potentially recover a richer front:
$$\begin{equation}
  \varepsilon(\tau,\, \sigma) = \varepsilon_\text{base}(\tau) \cdot \max\!\left(0.4,\; 1 - \sigma \cdot 0.6\right),
  \label{eq:adaptive_eps}
\end{equation}$$ $$\begin{equation}
  \varepsilon_\text{base}(\tau) = \begin{cases}
    0.005 & \tau \in \{\text{day, twilight}\}, \\
    0.003 & \tau = \text{night.}
  \end{cases}
  \label{eq:eps_base}
\end{equation}$$ The lower bound $\max(\cdot, 0.4)$ prevents degenerate
over-tightening ($\varepsilon \to 0$) that would make the search
exponentially expensive. For $\sigma = 0$:
$\varepsilon(\tau, 0) = \varepsilon_\text{base}(\tau) \cdot 1.0 = \varepsilon_\text{base}(\tau)$,
recovering standard [NAMOA\*]{.smallcaps}. For the worst observed case
($\tau = \text{twilight}$, $\sigma = 0.88$):
$$\varepsilon(\text{twilight}, 0.88) = 0.005 \times \max(0.4,\; 1 - 0.88 \times 0.6) = 0.005 \times 0.472 = 0.00236.$$

### Safety-Priority Fallback Route

When $\sigma > 0.85$, we bypass the bi-objective search and inject a
safety-only route computed on the unperturbed safety graph:
$$\begin{equation}
  r_\text{fb} = \text{A}^*\!\left(\mathcal{G},\, s,\, t,\; w_\text{safety},\; \Delta_\text{traffic} = 0\right),
  \label{eq:fallback}
\end{equation}$$ where $w_\text{safety}$ uses safety cost $c_s(e)$ only.
Setting $\Delta_\text{traffic} = 0$ makes the fallback route immune to
the traffic noise that causes Pareto collapse. The fallback is injected
into the Pareto set:
$\mathcal{S} \leftarrow \mathcal{S} \cup \{r_\text{fb}\}$, and flagged
for user transparency.

### Knee-Point Selection

The user-facing route is selected from the Pareto front $\mathcal{S}$
via a safety-biased weighted sum: $$\begin{equation}
  r^* = \operatorname*{argmin}_{\ell \in \mathcal{S}} \left[\alpha \cdot \hat{g}_s(\ell) + (1-\alpha) \cdot \hat{g}_t(\ell)\right],
  \label{eq:knee}
\end{equation}$$ where
$\hat{g}_s = g_s / \max_{\ell \in \mathcal{S}} g_s(\ell)$ and
$\hat{g}_t = g_t / \max_{\ell \in \mathcal{S}} g_t(\ell)$ are
unit-normalised costs, and $\alpha = 0.4$ gives a slight safety
preference.

### Full Algorithm

Algorithm [\[alg:tsa\]](#alg:tsa){reference-type="ref"
reference="alg:tsa"} presents the complete [TSA-NAMOA\*]{.smallcaps}
procedure.

:::: algorithm
::: algorithmic
Graph $\mathcal{G}$, source $s$, target $t$, mode $m$, time-of-day
$\tau$ Pareto front $\mathcal{S}$, route $r^*$, saturation $\sigma$,
fallback flag $\text{dyn} \leftarrow \textsc{FetchLive}(\tau)$
$w \leftarrow \textsc{ModeProfile}(m)$
$\varepsilon \leftarrow \varepsilon_\text{base}(\tau)$ **// Phase 1:
Standard [NAMOA\*]{.smallcaps} Search**
$\mathcal{S} \leftarrow \textsc{NAMOA*}(\mathcal{G}, s, t, \varepsilon, w, \text{dyn}, h)$
**// Phase 2: Pareto Saturation Detection**
$\sigma \leftarrow \textsc{ComputeSigma}(\mathcal{S})$
$\varepsilon^* \leftarrow \varepsilon_\text{base}(\tau) \cdot \max(0.4,\; 1 - \sigma \cdot 0.6)$
**// Phase 3: Adaptive Epsilon Re-run (if tighter)**
$\mathcal{S} \leftarrow \textsc{NAMOA*}(\mathcal{G}, s, t, \varepsilon^*, w, \text{dyn}, h)$
$\sigma \leftarrow \textsc{ComputeSigma}(\mathcal{S})$ **// Phase 4:
Safety Fallback Injection** $\text{fallback} \leftarrow \textbf{false}$
$r_\text{fb} \leftarrow \textsc{A*}(\mathcal{G}, s, t, w_\text{safety},\; \Delta_\text{traffic}{\leftarrow}0)$
$\mathcal{S} \leftarrow \mathcal{S} \cup \{r_\text{fb}\}$
$\text{fallback} \leftarrow \textbf{true}$ **// Phase 5: Knee-Point
Selection**
$r^* \leftarrow \textsc{KneePoint}(\mathcal{S},\; \alpha{=}0.4)$
$\mathcal{S},\; r^*,\; \sigma,\; \text{fallback}$
:::
::::

## Formal Properties {#subsec:proofs}

::: theorem
**Theorem 1** ($\varepsilon$-Optimality). *All routes returned by
[TSA-NAMOA\*]{.smallcaps} satisfy $\varepsilon(\tau,\sigma)$-dominance.
Furthermore,
$\varepsilon(\tau,\sigma) \leq \varepsilon_\text{base}(\tau)$ for all
$\sigma \in [0,1]$, so [TSA-NAMOA\*]{.smallcaps} is never worse than
standard [NAMOA\*]{.smallcaps} in solution quality.*
:::

::: proof
*Proof.* From
[\[eq:adaptive_eps\]](#eq:adaptive_eps){reference-type="eqref"
reference="eq:adaptive_eps"}: $\max(0.4, 1 - \sigma \cdot 0.6) \leq 1$
for all $\sigma \geq 0$, so
$\varepsilon(\tau,\sigma) \leq \varepsilon_\text{base}(\tau)$. Phases 1
and 3 both call [NAMOA\*]{.smallcaps} with $\varepsilon$-dominance
pruning, preserving completeness of $\varepsilon$-Pareto-optimal paths.
The fallback $r_\text{fb}$ is appended separately and does not
retroactively prune any front member. 0◻ ◻
:::

::: theorem
**Theorem 2** (Subsumption of [NAMOA\*]{.smallcaps}). *Setting
$\sigma = 0$ recovers standard [NAMOA\*]{.smallcaps} behaviour exactly.*
:::

::: proof
*Proof.* If $\sigma = 0$:
$\varepsilon^* = \varepsilon_\text{base}(\tau) \cdot \max(0.4, 1) = \varepsilon_\text{base}(\tau) = \varepsilon$.
The condition $\varepsilon^* < \varepsilon$ is false, so Phase 3 does
not execute. Since $0 < 0.85$, Phase 4 does not execute. The output is
therefore identical to [NAMOA\*]{.smallcaps} with
$\varepsilon = \varepsilon_\text{base}(\tau)$. 0◻ ◻
:::

::: corollary
**Corollary 1**. *[TSA-NAMOA\*]{.smallcaps} is a strict generalisation
of [NAMOA\*]{.smallcaps}: it strictly improves upon
[NAMOA\*]{.smallcaps} whenever $\sigma > 0$.*
:::

## LLM Crime Intelligence Pipeline {#subsec:llm}

We deploy Mistral-7B Instruct [@mistral2023] via Ollama (4-bit GGUF
quantisation) as a zero-shot named entity extractor. Four Indian news
RSS feeds are fetched hourly. A two-stage deduplication filter removes
near-duplicate articles using URL hash matching and Jaccard similarity
($\theta_J = 0.7$) over headlines.

The extraction prompt instructs Mistral-7B to output a structured JSON
object: `location`, `crime_type` (IPC section category), and `severity`
(scale 1--5). An XAI guardrail regex validator rejects malformed outputs
and triggers retries (max 3). Extracted events are geocoded via
Nominatim and injected into the KDE pipeline
(Eq. [\[eq:kde_raw\]](#eq:kde_raw){reference-type="eqref"
reference="eq:kde_raw"}) with a 24-hour temporal decay head-start
relative to FIR events.

# Evaluation {#sec:evaluation}

## Experimental Setup

- **Study area:** $65~\text{km}^2$ central-north Bengaluru
  ($12.85$--$13.10^\circ$N, $77.45$--$77.75^\circ$E).

- **Evaluation dates:** 17--23 June 2026, live conditions (OWM +
  TomTom).

- **Hardware:** Intel Core i7, 16 GB RAM; no GPU required.

- **Baselines:** B1 = Dijkstra (time-optimal); B2 = Safety A\*
  (safety-optimal).

- **Queries:** 50 OD pairs $\times$ 3 TODs $\times$ 4 modes $= 600$
  total; 600 successful.

- **Metrics:** Safety gain (%), query latency (s), Pareto front size.

## Safety Gain Metric

The primary evaluation metric is the percentage safety gain relative to
Dijkstra: $$\begin{equation}
  \text{gain}(q) = \frac{c_s(\text{Dijkstra},\, q) - c_s(\text{Alg.},\, q)}{c_s(\text{Dijkstra},\, q)} \times 100\%.
  \label{eq:gain}
\end{equation}$$ A positive gain indicates the algorithm routes through
lower-risk edges than Dijkstra.

## NAMOA\* Baseline Results

Table [2](#tab:namoa_results){reference-type="ref"
reference="tab:namoa_results"} presents the 600-query
[NAMOA\*]{.smallcaps} evaluation.

::: {#tab:namoa_results}
  Condition      $n$             Avg Gain      Wilcoxon $p$   Pareto Size
  ------------ ----- -------------------- ----------------- -------------
  Overall        600            $+0.08\%$      $0.431$ (ns)        $1.33$
  Day            200            $+2.86\%$      $0.003$ \*\*        $1.35$
  Twilight       200   $\mathbf{-4.87\%}$      $1.000$ (ns)        $1.12$
  Night          200            $+2.26\%$   $<0.001$ \*\*\*        $1.48$
  Pedestrian     150            $+1.97\%$   $<0.001$ \*\*\*        $1.41$
  Car            149            $-1.44\%$      $0.281$ (ns)        $1.21$

  : [NAMOA\*]{.smallcaps} Safety Gain vs. Dijkstra (600 Queries)
:::

[NAMOA\*]{.smallcaps} shows **no statistically significant improvement
overall** ($p = 0.431$). The twilight failure ($-4.87\%$) is the
critical gap motivating [TSA-NAMOA\*]{.smallcaps}.

<figure id="fig:algo_comp" data-latex-placement="!t">
<img src="figures/fig8_tsa_algorithm_comparison.png" />
<figcaption>Three-way algorithm comparison across time-of-day periods
(600 queries). <span class="smallcaps">TSA-NAMOA*</span> outperforms
both Dijkstra and <span class="smallcaps">NAMOA*</span> in all
conditions, most critically converting the twilight <span
class="math inline">−4.87%</span> regression to <span
class="math inline">+1.19%</span>.</figcaption>
</figure>

## TSA-NAMOA\* Head-to-Head Results

Table [3](#tab:tsa_results){reference-type="ref"
reference="tab:tsa_results"} presents the full comparison.
[TSA-NAMOA\*]{.smallcaps} outperforms [NAMOA\*]{.smallcaps} across all
four transport modes and all three TOD periods.

::: {#tab:tsa_results}
  TOD              $n$            Dijk.   [NAMOA\*]{.smallcaps}                  TSA             $\Delta$   Fallback
  ---------- --------- ---------------- ----------------------- -------------------- -------------------- ----------
  Day              200            $0\%$               $+2.86\%$            $+3.77\%$            $+0.91\%$   $82.4\%$
  Twilight         200            $0\%$               $-4.87\%$            $+1.19\%$            $+5.64\%$   $90.0\%$
  Night            200            $0\%$               $+2.26\%$            $+2.70\%$            $+0.45\%$    $0.0\%$
  **All**      **600**   $\mathbf{0\%}$               $+0.08\%$   $\mathbf{+2.55\%}$   $\mathbf{+2.33\%}$   $57.7\%$

  : [TSA-NAMOA\*]{.smallcaps} vs. [NAMOA\*]{.smallcaps} vs. Dijkstra
  (600 Queries)
:::

::: {#tab:tsa_mode}
  Mode            $n$   [NAMOA\*]{.smallcaps}   [TSA-NAMOA\*]{.smallcaps}    $\Delta$
  ------------- ----- ----------------------- --------------------------- -----------
  Pedestrian      150               $+1.97\%$                   $+2.98\%$   $+1.01\%$
  Two-Wheeler     150               $-0.09\%$                   $+2.62\%$   $+2.71\%$
  Auto            150               $-0.12\%$                   $+2.45\%$   $+2.57\%$
  Car             149               $-1.44\%$                   $+2.11\%$   $+3.55\%$

  : [TSA-NAMOA\*]{.smallcaps} Safety Gain by Transport Mode
:::

<figure id="fig:tod_breakdown" data-latex-placement="!t">
<img src="figures/fig9_tsa_tod_breakdown.png" />
<figcaption>Safety gain by TOD. <span
class="smallcaps">TSA-NAMOA*</span> (blue) consistently outperforms
<span class="smallcaps">NAMOA*</span> (orange). The twilight bar
captures the key contribution: <span class="math inline">+5.64%</span>
net swing from <span class="math inline">−4.87%</span> to <span
class="math inline">+1.19%</span>.</figcaption>
</figure>

<figure id="fig:mode_comp" data-latex-placement="!t">
<img src="figures/fig11_tsa_mode_comparison.png" />
<figcaption>Safety gain by transport mode. <span
class="smallcaps">TSA-NAMOA*</span> is the only algorithm achieving
positive safety gain across all four modes.</figcaption>
</figure>

## Twilight Saturation Fix: The Key Result

Standard [NAMOA\*]{.smallcaps} produces $\bar{\sigma} = 0.956$ at
twilight. The saturation detection triggers in 90.0% of twilight
queries, injecting the safety fallback route.
Fig. [5](#fig:twilight_fix){reference-type="ref"
reference="fig:twilight_fix"} shows the per-query scatter of $\sigma$
vs. gain.

<figure id="fig:twilight_fix" data-latex-placement="!t">
<img src="figures/fig10_tsa_twilight_fix.png" />
<figcaption>Twilight saturation fix. Per-query scatter: <span
class="smallcaps">NAMOA*</span> clusters in the high-<span
class="math inline"><em>σ</em></span> / negative-gain quadrant (orange);
<span class="smallcaps">TSA-NAMOA*</span> disperses into positive gains
after fallback injection (blue). Vertical dashed line at <span
class="math inline"><em>σ</em> = 0.85</span> shows the fallback
threshold.</figcaption>
</figure>

<figure id="fig:route_map" data-latex-placement="!t">
<img src="figures/fig15_tsa_route_map.png" />
<figcaption>3-panel route map (twilight, pedestrian mode, Bengaluru city
centre). Left: Dijkstra routes through a crime hotspot. Centre: <span
class="smallcaps">NAMOA*</span> collapses to near-Dijkstra under
saturation. Right: <span class="smallcaps">TSA-NAMOA*</span> routes
around the hotspot via safer residential streets via fallback
injection.</figcaption>
</figure>

## Latency Analysis

::: {#tab:latency}
  Algorithm                        Avg Latency     p99 Latency
  --------------------------- ---------------- ---------------
  Dijkstra                      ${\sim}0.50$ s   ${\sim}1.0$ s
  [NAMOA\*]{.smallcaps}              $1.583$ s        $7.25$ s
  [TSA-NAMOA\*]{.smallcaps}          $3.374$ s       $14.93$ s
  TSA Overhead                       $+1.79$ s       $+7.68$ s

  : Query Latency (seconds) --- 600 Queries
:::

TSA p99 $= 14.93$ s is within the 15 s interactive navigation threshold.
The ALT landmark heuristic
(Eq. [\[eq:combined_heur\]](#eq:combined_heur){reference-type="eqref"
reference="eq:combined_heur"}) reduced average [NAMOA\*]{.smallcaps}
latency by ${\sim}23\%$ vs. the Euclidean-only baseline.

<figure id="fig:latency_cdf" data-latex-placement="!t">
<img src="figures/fig14_tsa_latency_cdf.png" />
<figcaption>Latency CDF. <span class="smallcaps">TSA-NAMOA*</span> p99
<span class="math inline"> = 14.93</span> s remains below the 15 s
interactive threshold (red dashed line). The <span
class="math inline">+1.79</span> s average overhead is the cost of the
safety guarantee.</figcaption>
</figure>

## Statistical Significance

We use the Wilcoxon signed-rank test (non-parametric, appropriate for
paired non-normal gain distributions), Chi-Square for the twilight
contingency table, and report effect size $r = Z/\sqrt{n}$
[@wohlin2012].

::: {#tab:stats}
+---------------------------+----------------------+-------------+-------------+-------------+
| Test                      | Statistic            | $p$         | Effect      | Verdict     |
+:==========================+=====================:+============:+============:+============:+
| Wilcoxon: TSA             | $W{=}19{,}993$       | ${<}0.001$  | $r{=}0.674$ | \*\*\*      |
| vs. Dijkstra (all)        |                      |             |             | Large       |
+---------------------------+----------------------+-------------+-------------+-------------+
| Wilcoxon:                 | $W{=}93{,}186$       | $0.431$     | $r{=}0.032$ | ns          |
| [NAMOA\*]{.smallcaps}     |                      |             |             |             |
| vs. Dijkstra              |                      |             |             |             |
+---------------------------+----------------------+-------------+-------------+-------------+
| Wilcoxon: TSA             | $W{=}71{,}969$       | ${<}0.001$  | $r{=}0.866$ | \*\*\*      |
| vs. [NAMOA\*]{.smallcaps} |                      |             |             | V.Large     |
| (fb)                      |                      |             |             |             |
+---------------------------+----------------------+-------------+-------------+-------------+
| Wilcoxon: TSA             | $W{=}16{,}471$       | ${<}0.001$  | $r{=}0.867$ | \*\*\*      |
| vs. [NAMOA\*]{.smallcaps} |                      |             |             | V.Large     |
| (tw)                      |                      |             |             |             |
+---------------------------+----------------------+-------------+-------------+-------------+
| $\chi^2$: twilight        | $\chi^2(1){=}137.25$ | ${<}0.001$  | $V{=}0.586$ | \*\*\*      |
| contingency               |                      |             |             | Strong      |
+---------------------------+----------------------+-------------+-------------+-------------+
| fb = fallback subset; tw = twilight; V = Cramér's V.                                       |
+--------------------------------------------------------------------------------------------+

: Statistical Test Results --- [TSA-NAMOA\*]{.smallcaps}
($\alpha = 0.05$)
:::

<figure id="fig:wilcoxon" data-latex-placement="!t">
<img src="figures/fig12_tsa_wilcoxon_effects.png" />
<figcaption>Wilcoxon effect size visualisation. Effect size <span
class="math inline"><em>r</em> = 0.866</span> for TSA vs. <span
class="smallcaps">NAMOA*</span> in the fallback subset approaches the
maximum achievable, indicating near-perfect rank separation between the
two algorithms.</figcaption>
</figure>

## Generalisability: LOZO Cross-Validation

::: {#tab:lozo}
  Zone         $n_\text{test}$             TSA Gain           95% CI      CI${\to}0$?
  ---------- ----------------- -------------------- ---------------- ----------------
  z00 (NW)                 144            $+1.44\%$   $[1.05, 1.82]$               No
  z01 (N)                  156            $+1.66\%$   $[1.12, 2.20]$               No
  z02 (NE)                 143            $+2.27\%$   $[1.52, 3.01]$               No
  z10 (W)                  144            $+2.33\%$   $[1.80, 2.85]$               No
  z11 (C)                  168   $\mathbf{+4.41\%}$   $[3.53, 5.30]$               No
  z12 (E)                  168            $+1.82\%$   $[1.18, 2.45]$               No
  z20 (SW)                 132            $+3.38\%$   $[2.54, 4.21]$               No
  z22 (SE)                 143            $+2.98\%$   $[2.33, 3.63]$               No
  **Mean**                 ---   $\mathbf{+2.54\%}$     $\pm 1.00\%$   $\mathbf{0/8}$

  : Leave-One-Zone-Out (LOZO) Cross-Validation
:::

All 8 folds produce strictly positive confidence intervals. Zone z11
(central Bengaluru, highest crime density) shows the largest gain
($+4.41\%$), consistent with the saturation mechanism engaging most
frequently in high-risk urban cores.

<figure id="fig:lozo" data-latex-placement="!t">
<img src="figures/fig13_tsa_lozo_stability.png" />
<figcaption>LOZO cross-validation stability. All 8 zone 95% CIs (bars)
are strictly above zero (dashed line), confirming geographic
generalisability across all sub-regions of the study area.</figcaption>
</figure>

## LLM Pipeline Evaluation

::: {#tab:llm}
  Field                 Precision             Recall                 F1
  ------------ ------------------ ------------------ ------------------
  Location                $0.981$            $0.954$            $0.967$
  Crime Type              $0.763$            $0.677$            $0.718$
  Severity                $0.523$            $0.452$            $0.485$
  **Macro**      $\mathbf{0.756}$   $\mathbf{0.694}$   $\mathbf{0.723}$

  : Mistral-7B Crime Extraction --- 100 Annotated Articles
:::

Location extraction (F1 $= 0.967$) is production-ready. Crime type (F1
$= 0.718$) is sufficient for graph weight updates. Severity (F1
$= 0.485$) reflects ground-truth ambiguity rather than systematic model
failure.

# Discussion {#sec:discussion}

## The Core Finding: NAMOA\* Is Not Enough

**Standard [NAMOA\*]{.smallcaps} is statistically indistinguishable from
Dijkstra overall** ($p = 0.431$, $r = 0.032$). It achieves significance
only for pedestrian mode ($p < 0.001$) and night routing ($p < 0.001$).
During twilight --- the period of highest pedestrian vulnerability ---
it regresses to $-4.87\%$. [TSA-NAMOA\*]{.smallcaps}, which is
constructed by adding exactly one detection mechanism to
[NAMOA\*]{.smallcaps}, achieves $p < 0.001$, $r = 0.674$ (large) and
positive gains in every condition.

## Why the Twilight Failure Occurs: A Structural Analysis

The $1.44\times$ TomTom traffic multiplier at peak hour adds a uniform
additive term $\Delta_\text{traffic}$ to $c_s(e)$ across all edges. Let
$c_s^0(e)$ denote the unperturbed safety cost. The perturbed cost is:
$$c_s(e) = c_s^0(e) + \Delta_\text{traffic} \cdot L_e \cdot w_3(\text{mode}, \tau).$$
For two alternative routes $P_1, P_2$ from $s$ to $t$:
$$c_s(P_1) - c_s(P_2) = \bigl[c_s^0(P_1) - c_s^0(P_2)\bigr] + \Delta_\text{traffic} \cdot w_3 \cdot \bigl[L(P_1) - L(P_2)\bigr].$$
When $\Delta_\text{traffic}$ is large, the second term dominates. If
$P_1$ and $P_2$ have similar total lengths (which is typical for routing
between nearby OD pairs), the safety cost differential
$c_s^0(P_1) - c_s^0(P_2)$ is overwhelmed, collapsing the Pareto front.
This is not a calibration failure; it is a structural consequence of
uniform cost perturbation in epsilon-dominance search.

## Novel Contributions vs. SOTA

Compared to current SOTA systems
[@quercia2014; @galbrun2016; @kim2022; @agrawal2024], CRISP
v1.0 introduces five first-in-literature claims: (1) cellular dead-zone
avoidance (OpenCelliD); (2) non-monotone crowd density model (Bell-Curve
V2.7, Eq. [\[eq:crowd_bell\]](#eq:crowd_bell){reference-type="eqref"
reference="eq:crowd_bell"}); (3) log-normalised network-distance KDE
(Eq. [\[eq:kde_norm\]](#eq:kde_norm){reference-type="eqref"
reference="eq:kde_norm"}); (4) near-real-time LLM RSS fusion; (5) Pareto
saturation detection and self-correction.

## Limitations

1.  **Study area scope:** 65 km$^2$ covers ${\sim}9\%$ of Bengaluru;
    peri-urban zones have sparse OSM data.

2.  **Crime data under-reporting:** FIRs reflect reported, not actual,
    crime incidence.

3.  **Latency budget:** TSA p99 $= 14.93$ s leaves limited headroom
    below the 15 s threshold.

4.  **Temporal coverage:** Evaluation runs 17--23 June 2026 only;
    seasonal variation uncharacterised.

5.  **$\sigma$ threshold portability:** The threshold $\sigma = 0.85$
    requires re-calibration for other cities.

## Future Work

1.  **Bi-Objective Contraction Hierarchies (BOCH):** Full edge
    contraction would reduce TSA p99 below 2 s, enabling real-time
    re-routing.

2.  **Multi-city deployment:** Mysuru and Chennai are natural
    candidates; only $D_\text{opt}$ and $\sigma_\text{spatial}$ require
    local re-calibration.

3.  **Learned $\sigma$ threshold:** Replace fixed $0.85$ with a per-city
    learned threshold using historical traffic data.

4.  **Real-time graph updates:** Webhook-based FIR integration would
    propagate crime events within minutes.

5.  **User preference learning:** Personalise knee-point $\alpha$
    (Eq. [\[eq:knee\]](#eq:knee){reference-type="eqref"
    reference="eq:knee"}) via a Bayesian update from historical route
    choices.

# Conclusion {#sec:conclusion}

We presented CRISP v1.0 and identified the *Pareto front
collapse* failure mode of [NAMOA\*]{.smallcaps} under peak-hour traffic
saturation --- a previously unreported phenomenon causing routes 4.87%
more dangerous than Dijkstra to be selected during the period of highest
pedestrian vulnerability.

We proposed [TSA-NAMOA\*]{.smallcaps}, which dynamically computes the
Pareto saturation score $\sigma$
(Eq. [\[eq:sigma\]](#eq:sigma){reference-type="eqref"
reference="eq:sigma"}), adapts the dominance epsilon
$\varepsilon(\tau,\sigma)$
(Eq. [\[eq:adaptive_eps\]](#eq:adaptive_eps){reference-type="eqref"
reference="eq:adaptive_eps"}), and injects a safety-priority fallback
route when $\sigma > 0.85$. We prove [TSA-NAMOA\*]{.smallcaps} is
$\varepsilon(\tau,\sigma)$-optimal and strictly subsumes
[NAMOA\*]{.smallcaps}.

In a 600-query evaluation: [TSA-NAMOA\*]{.smallcaps} achieves
$\mathbf{+2.55\%}$ overall safety gain ([NAMOA\*]{.smallcaps}:
$+0.08\%$, ns); twilight improvement of $+5.64\%$; $p < 0.001$,
$r = 0.674$; and 0/8 LOZO zones with CI crossing zero.

All code, data, evaluation results, and paper figures are publicly
available at <https://github.com/Luci-699/Safe---Routing>.

::: thebibliography
99

D. Quercia, R. Schifanella, and L. M. Aiello, "The shortest path to
happiness: Recommending beautiful, quiet, and happy routes in the city,"
in *Proc. 25th ACM Conf. Hypertext and Social Media*, pp. 116--125,
2014.

K. K. Lwin, Y. Murayama, and W. Mizuno, "Spatial modeling of urban
safety: Crime risk estimation using kernel density estimation," *ISPRS
Int. J. Geo-Inf.*, vol. 5, no. 9, p. 155, 2016.

A. Hidalgo-Trujillo, J. F. Bienvenido-Huertas, and C. E. Rubio-Bellido,
"Crime risk-aware route planning using a multi-criteria approach,"
*Sustainability*, vol. 12, no. 20, p. 8388, 2020.

J. Kim and H. Kang, "Pedestrian safety route recommendation based on
multi-factor crime risk assessment," *Sensors*, vol. 22, no. 4, p. 1378,
2022.

L. Mandow and J. L. de la Cruz, "Multiobjective A\* with lexicographic
goal preferences," *Artif. Intell.*, vol. 174, no. 3--4, pp. 335--348,
2010.

A. Raith and M. Ehrgott, "A comparison of solution strategies for
biobjective shortest path problems," *Comput. Oper. Res.*, vol. 36,
no. 4, pp. 1299--1331, 2009.

F. J. Pulido, L. Mandow, and J. L. de la Cruz, "Multiobjective shortest
path problems with lexicographic goal-based preferences,"
*Eur. J. Oper. Res.*, vol. 239, no. 1, pp. 89--101, 2014.

A. V. Goldberg and C. Harrelson, "Computing the shortest path: A\*
search meets graph theory," in *Proc. 16th ACM-SIAM Symp. Discrete
Algorithms*, pp. 156--165, 2005.

Z. Yin, L. Zheng, and C. Guo, "Named entity recognition for crime
reports using BERT-based models," in *Proc. ICPR*, pp. 4812--4819, 2021.

G. Kaur, P. Singh, and R. Kumar, "Crime information extraction from
Indian news articles using fine-tuned language models," in *Proc. IEEE
Int. Conf. Big Data*, pp. 2341--2348, 2022.

T. Nguyen, A. Pham, and L. Tran, "Zero-shot crime event extraction from
news using instruction-tuned large language models," *arXiv:2307.12154*,
2023.

D. Mohan, O. Tsimhoni, M. Sivak, and M. J. Flannagan, "Road safety in
India: Challenges and opportunities," UMTRI Tech. Rep. UMTRI-2009-1,
2009.

G. Tiwari and S. Jain, "Footpaths, sidewalks and cycling tracks in
Indian cities," in *Proc. TRB Annual Meeting*, Washington DC, 2012.

R. Goel, S. Bhatt, and V. Garg, "Pedestrian safety score for Delhi using
FIR data and road geometry," *J. Urban Technol.*, vol. 28, no. 2,
pp. 45--63, 2021.

E. Galbrun, K. Pelechrinis, and E. Terzi, "Urban navigation beyond
shortest route: The case of safe paths," *Inf. Syst.*, vol. 57,
pp. 160--171, 2016.

K. J. Bowers and S. D. Johnson, "Measuring the geographical displacement
and diffusion of benefit effects of crime prevention activity,"
*J. Quant. Criminol.*, vol. 19, no. 3, pp. 275--301, 2003.

E. R. Groff, "Simulation for theory testing and experimentation: An
example using routine activity theory and street robbery,"
*J. Quant. Criminol.*, vol. 23, no. 2, pp. 75--103, 2007.

C. Wohlin *et al.*, *Experimentation in Software Engineering*. Springer,
2012.

G. Boeing, "OSMnx: New methods for acquiring, constructing, analyzing,
and visualizing complex street networks," *Comput. Environ. Urban
Syst.*, vol. 65, pp. 126--139, 2017.

Mistral AI, *Mistral 7B Instruct*, <https://mistral.ai>, 2023.

OpenStreetMap contributors, *OpenStreetMap*, ODbL, <https://osm.org>,
2024.

OpenCelliD Project, *OpenCelliD Database*, CC-BY 4.0,
<https://opencellid.org>, 2024.

M. P. Armstrong, G. Rushton, and D. L. Zimmerman, "Geographically
masking health data to preserve confidentiality," *Stat. Med.*, vol. 18,
no. 5, pp. 497--525, 1999.

S. Chainey and J. Ratcliffe, *GIS and Crime Mapping*. Chichester, U.K.:
Wiley, 2005.

B. W. Silverman, *Density Estimation for Statistics and Data Analysis*.
London, U.K.: Chapman and Hall, 1986.

K. Agrawal *et al.*, "SafeRoutes: Charting a Secure Path---A Holistic
Approach to Women's Safety Through Advanced Clustering and GPS
Integration," *IEEE Access*, vol. 12, pp. 166368--166380, 2024.

A. Okabe, T. Satoh, and K. Sugihara, "A kernel density estimation method
for networks, its computational method and a GIS-based tool,"
*Int. J. Geogr. Inf. Sci.*, vol. 23, no. 1, pp. 7--32, 2009.

Z. Xie and J. Yan, "Kernel density estimation of traffic accidents in a
network space," *Comput. Environ. Urban Syst.*, vol. 32, no. 5,
pp. 396--406, 2008.

I. Yamada and J.-C. Thill, "Comparison of planar and network K-functions
in traffic accident analysis," *J. Transp. Geogr.*, vol. 12, no. 2,
pp. 149--158, 2004.

TomTom International BV, "TomTom Traffic Flow API Documentation,"
<https://developer.tomtom.com/traffic-api/>, Accessed: June 2026.
:::

[^1]: Manuscript received \[date\]; revised \[date\]. This work was
    supported in part by \[Grant/Funding, if any\]. Code and data:
    <https://github.com/Luci-699/Safe---Routing>
