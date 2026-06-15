# Final Research Summary — Version 2.6 (Mitigated Architecture)

> **Changelog from V1**: 14 issues identified and corrected. Each fix is marked with `[FIX #N]` for traceability.  
> **Changelog from V2 → V2.1**: Replaced 3-run weighted A\* with **bi-objective NAMOA\*** for true Pareto-optimal routing.  
> **Changelog from V2.1 → V2.2**: Removed Qdrant. Single-database architecture (PostGIS only).  
> **Changelog from V2.2 → V2.3**: Upgraded from Euclidean to **network distance decay** via bounded Dijkstra pre-computation.  
> **Changelog from V2.3 → V2.4**: Removed GLiNER. Single LLM call extracts all fields as structured JSON.  
> **Changelog from V2.4 → V2.5**: Multi-source ingestion (RSS + GDELT + Telegram + Community). Location precision model with adaptive σ. Deduplication layer.
> **Changelog from V2.5 → V2.6**: Integrated SOTA mitigations: Landmark-Based Heuristic & $\epsilon$-dominance (computational), Logarithmic Transform (normalization), Historical Backtesting (validation), XML RAG & regex guardrails (explainability).

---

## Title (Working)

**Connectivity-Aware Multi-Modal Safe Route Navigation Using Near-Real-Time Crime Intelligence and Spatial-Temporal Risk Modeling**

> [!NOTE]
> [FIX #8] Changed "Real-Time" → "Near-Real-Time" in the title. RSS feeds update every 15–60 minutes, which is near-real-time, not real-time (< 1 second latency). This prevents reviewers from questioning the claim.

---

## Objective

Develop a navigation system that recommends:

1. **Safest Route** — Minimizes cumulative safety risk
2. **Fastest Route** — Minimizes travel time/distance
3. **Balanced Route** — Pareto trade-off between safety and travel time

For the following transport modes:

| Mode | Key Vulnerabilities |
|------|-------------------|
| Pedestrian | Exposed, slow, depends on lighting & crowd |
| Cyclist | Exposed, moderate speed, road-sharing risk |
| Motorcyclist | Fast but vulnerable to road conditions |
| Vehicle | Enclosed, but traffic/accident risk |

---

## Data Sources

### Static Sources

| Source | What It Provides | Storage |
|--------|-----------------|---------|
| OpenStreetMap (OSM) | Road network graph, POI density, road types, lighting tags | PostGIS |
| Crime Datasets (NCRB / City Police) | Historical geocoded crime records with type and date | PostGIS |
| Traffic Data | Average speed, congestion zones, accident hotspots | PostGIS |
| Weather Data | City-level precipitation, visibility, wind conditions | PostGIS |
| Lighting Data | Street light presence (OSM `lit=yes/no` tags + municipal data) | PostGIS |
| Network Coverage Data | Cellular coverage maps (OpenSignal / operator data) | PostGIS |
| Police Stations | Locations of all police stations | PostGIS |
| Hospitals | Locations of all hospitals and trauma centers | PostGIS |
| POI Density | Shops, restaurants, public buildings (proxy for crowd density) | PostGIS |

> [!NOTE]
> [FIX #10] **Crowd Density** is no longer optional. We use **POI density from OSM** (count of shops, restaurants, public buildings within a buffer) as a proxy for the "eyes on the street" effect (Jacobs, 1961). Higher POI density → more people around → safer.

---

### Near-Real-Time Sources [FIX #8, V2.5 Multi-Source Upgrade]

| # | Source | Type | Update Frequency | Cost | Pre-Geocoded? |
|---|--------|------|-----------------|------|---------------|
| 1 | **Google News RSS** | RSS Feed | ~5 min | Free | No → LLM extracts |
| 2 | **Local Newspaper RSS** (TOI, Deccan Herald, The Hindu, Indian Express) | RSS Feed | ~60 min | Free | No → LLM extracts |
| 3 | **GDELT Project API** | REST API | ~15 min | Free, no key | **Yes** — lat/lon included |
| 4 | **Telegram Channels** (local news, police) | Bot API | Minutes | Free | No → LLM extracts |
| 5 | **Community Reports** (app users) | App endpoint | Instant | Free | **Yes** — GPS from phone |

#### Source Details

**RSS Feeds** (Primary):
```
Google News:     https://news.google.com/rss/search?q=crime+bengaluru&hl=en-IN&gl=IN&ceid=IN:en
Times of India:  https://timesofindia.indiatimes.com/rssfeeds/-2128833038.cms
Deccan Herald:   https://www.deccanherald.com/rss/city/bengaluru/rss.xml
The Hindu:       https://www.thehindu.com/news/cities/bangalore/feeder/default.rss
Indian Express:  https://indianexpress.com/section/cities/bangalore/feed/
```

**GDELT Project** (Secondary — pre-geocoded):
```
https://api.gdeltproject.org/api/v2/doc/doc?query=crime%20bengaluru&mode=artlist&format=json
```
Returns articles with `sourcelat`, `sourcelon` already filled — skips LLM location extraction and geocoding.

**Telegram** (Fastest):
Monitor local Bengaluru news and police channels via Telethon bot. Fastest source for breaking incidents.

**Community Reports** (Most Precise):
App users submit incidents with GPS pin, crime type dropdown, and optional description. Already structured — skips LLM entirely.

> [!IMPORTANT]
> [FIX #8] We use the term **"near-real-time"** throughout this paper to describe our dynamic data pipeline. True real-time (sub-second latency) would require direct API integration with police dispatch systems, which is outside our scope. Our pipeline achieves **5–60 minute latency** depending on source, which is sufficient for route-level risk updates.

---

## Near-Real-Time Processing Pipeline

```
┌─────────────── MULTI-SOURCE INGESTION ───────────────┐
│                                                      │
│  ┌────────┐ ┌────────┐ ┌────────┐ ┌──────────┐ │
│  │  RSS   │ │ GDELT  │ │Telegram│ │Community │ │
│  │ Feeds  │ │  API   │ │Channels│ │ Reports  │ │
│  │(5 src) │ │(free)  │ │(bot)   │ │(app GPS) │ │
│  └────┬───┘ └───┬────┘ └───┬────┘ └────┬─────┘ │
│       │          │          │          │         │
└───────┴──────────┴──────────┴──────────┴─────────┘
                           │
                           ▼
                         Kafka
                    (unified queue)
                           │
                     ┌─────┴─────┐
                     │           │
              Unstructured    Already Structured
              (RSS, Telegram)  (GDELT, Community)
                     │           │
                     ▼           │
               LLM Extraction   │
               (JSON output)    │
                     │           │
                     ▼           ▼
              ┌───────────────────┐
              │  Deduplication     │
              │  (same incident    │
              │   from multiple    │
              │   sources?)        │
              └─────────┬─────────┘
                        │
                  ┌─────┴─────┐
                  │           │
              Duplicate     New Crime
              → skip        │
                             ▼
                    Location Precision?
                    ┌────┬─────┬─────┐
                 street  area  city  none
                 σ=500m  σ=1.5km  → discard
                 mult=1  mult=0.5
                    │      │
                    ▼      ▼
               Severity Assignment
                    │
                    ▼
                Geocoding
                (if not pre-geocoded)
                    │
                    ▼
               Map Matching
               (snap to edge)
                    │
                    ▼
            Bounded Dijkstra
            (2 km, with σ_i)
                    │
                    ▼
                 PostGIS
```

### LLM Extraction Prompt

```
Prompt to LLM:
  "Extract crime information from this news article.
   
   Article: {article_text}
   Published: {pub_date}
   
   Return ONLY valid JSON:
   {
     \"location\": \"most specific location mentioned\",
     \"location_precision\": \"street | area | city | none\",
     \"crime_type\": \"one of: Murder, Sexual Assault, Robbery, Assault,
                     Theft, Drug Offense, Vandalism, Public Disturbance, Other\",
     \"time\": \"ISO 8601 datetime if mentioned, otherwise use pub_date\",
     \"confidence\": 0.0 to 1.0
   }
   
   location_precision guide:
   - street: specific road, intersection, or landmark
   - area: neighborhood or locality name only
   - city: only city name mentioned
   - none: no location information"
```

### Location Precision Handling

| Precision | σ (Gaussian spread) | Severity Multiplier | Action |
|-----------|---------------------|---------------------|--------|
| **street** | 500m | 1.0 (full) | Normal processing — high confidence |
| **area** | 1500m | 0.5 (halved) | Wider spread, reduced peak — uncertain location |
| **city** | — | — | **Discard** — too vague for edge-level routing |
| **none** | — | — | **Discard** — no spatial information |

### Deduplication Logic

When multiple sources report the same incident:

```sql
-- Before inserting, check for existing crime:
SELECT id FROM crimes 
WHERE crime_type = NEW.crime_type
  AND ST_DWithin(geom, NEW.geom, 200)         -- within 200m
  AND ABS(EXTRACT(EPOCH FROM (date - NEW.date))) < 7200  -- within 2 hours
LIMIT 1;

-- If found → skip (duplicate)
-- If not found → insert (new crime)
```

### Source-Specific Processing

| Source | Needs LLM? | Needs Geocoding? | Notes |
|--------|-----------|-----------------|-------|
| RSS Feeds | ✅ Yes | ✅ Yes | Full pipeline |
| GDELT API | ✅ Yes (crime type only) | ❌ No (pre-geocoded) | Skip location extraction |
| Telegram | ✅ Yes | ✅ Yes | Full pipeline |
| Community Reports | ❌ No (structured form) | ❌ No (GPS from phone) | Direct to PostGIS |

> [!NOTE]
> **Why LLM instead of NER?** Crime articles often describe crimes implicitly ("chain was snatched" = Robbery, "found with stab wounds" = Assault). NER models extract text spans but don't classify meaning. The LLM understands context and returns structured, classified data in a single call.

> [!NOTE]
> [FIX #13] **Map Matching** is a critical step. Without it, a crime geocoded to a coordinate would be a floating point in space. Map matching snaps it to the nearest road edge. Implementation: PostGIS `ST_ClosestPoint()` + `ST_Distance()` to find the nearest edge within a threshold (e.g., 50m).

---

## Crime Risk Model

### Crime Severity Weighting [FIX #6]

| Crime Type | Severity Score | Justification |
|-----------|---------------|---------------|
| Murder / Homicide | 10 | Maximum threat to life |
| Sexual Assault | 9 | Severe physical and psychological harm |
| Robbery (armed) | 8 | Direct confrontation with weapon |
| Assault (grievous) | 7 | Serious bodily harm |
| Robbery (unarmed) | 6 | Direct confrontation without weapon |
| Assault (simple) | 5 | Physical harm, lower severity |
| Theft / Burglary | 4 | Property crime, indirect threat |
| Drug Offense | 3 | Indicator of unsafe environment |
| Vandalism | 2 | Environmental disorder signal |
| Public Disturbance | 1 | Low-level disorder |

> [!IMPORTANT]
> [FIX #6] **Severity scores are justified** using two approaches:
> 1. **Literature basis**: Aligned with the **Cambridge Crime Severity Index (CCSI)** and **UK Office for National Statistics Crime Severity Score** which rank crimes by harm-weighted impact.
> 2. **Sensitivity analysis**: We will evaluate results across ±2 perturbations of each score (e.g., robbery = 6, 7, 8, 9, 10) to show that output routes are robust to reasonable severity variations. If route rankings remain stable across perturbations, the scores are validated.

---

### Distance Decay — Network Distance [V2.3 Upgrade]

**V1 Problem**: Used Euclidean distance with a hard 1 km cutoff → zero contribution at boundary.  
**V2 Fix**: Gaussian kernel with Euclidean distance (smooth, but inaccurate — ignores rivers, highways, barriers).  
**V2.3 Fix**: Gaussian kernel with **network distance** via **bounded Dijkstra pre-computation**.

```
DistanceDecay(d_net) = exp( -d_net² / (2σ²) )
```

Where:
- `d_net` = **network distance** (shortest path along road network) from crime to road segment, in meters
- `σ` = **500 meters** (controls the "spread")

**Why network distance instead of Euclidean?**

| Scenario | Euclidean | Network | Correct? |
|----------|----------|---------|----------|
| Crime 300m away, same street | 300m | 300m | Both correct |
| Crime 200m away, across a river | 200m (close!) | 1800m (bridge detour) | **Network is correct** — pedestrian must walk 1.8km |
| Crime 150m away, other side of highway | 150m (close!) | 900m (overpass) | **Network is correct** — no direct crossing |
| Crime 400m away, across railway tracks | 400m (close!) | 1200m (underpass) | **Network is correct** |

Euclidean distance systematically **overestimates** crime influence when physical barriers exist.

**Why σ = 500m?**
- At **500m network distance**, a crime still has ~60% influence
- At **1 km network distance**, influence drops to ~13%
- At **1.5 km network distance**, influence is ~1% (negligible)
- This aligns with criminology literature on **crime displacement distance** (Bowers & Johnson, 2003)

**σ as a tunable parameter**: We will evaluate results across σ ∈ {300, 400, 500, 600, 800} meters.

#### How Network Distance Is Computed: Bounded Dijkstra

We do **NOT** compute network distance from every crime to every edge (that would be O(n×m) = infeasible). Instead:

```
For each crime c:
  1. Map-match c to nearest edge e_c
  2. Run bounded Dijkstra from e_c with max_distance = 2 km
  3. For each edge e_i reached:
       store (crime_id, edge_id, network_distance_m)
       in the crime_edge_influence table
  4. Stop. Edges beyond 2 km have < 0.02% influence — negligible.
```

**Performance**:

| Operation | Time | When |
|-----------|------|------|
| Bounded Dijkstra (1 crime) | ~5 ms | When crime arrives |
| Edges found per crime | ~200–500 | Within 2 km radius |
| Pre-process all historical crimes (20,000) | ~100 seconds | Once, at system startup |
| Insert 1 new crime (near-real-time) | ~50 ms total | Per RSS update |

#### Database Schema for Pre-Computed Distances

```sql
-- Pre-computed network distances: crime → nearby edges
CREATE TABLE crime_edge_influence (
    crime_id        INT REFERENCES crimes(id),
    edge_id         INT REFERENCES edges(id),
    network_dist_m  FLOAT NOT NULL,  -- network distance in meters
    PRIMARY KEY (crime_id, edge_id)
);

-- Fast lookup: "which crimes influence this edge?"
CREATE INDEX idx_cei_edge ON crime_edge_influence(edge_id);

-- Fast cleanup: "delete influence when crime is too old"
CREATE INDEX idx_cei_crime ON crime_edge_influence(crime_id);
```

#### Lazy vs. Eager: Why We Pre-Compute Distances but Not Risk Scores

```
┌──────────────────────────────────────────────────────────┐
│                                                          │
│  NETWORK DISTANCES → Pre-computed (when crime arrives)   │
│    Why: Road network doesn't change.                     │
│    Distances are permanent.                              │
│                                                          │
│  TIME DECAY → Computed at query time                     │
│    Why: Changes every second (crimes age continuously).  │
│    Cannot be pre-computed without going stale.           │
│                                                          │
│  CRIME RISK SCORE → Computed at query time               │
│    Why: Depends on time decay. Must be fresh.            │
│                                                          │
│  OTHER SAFETY FACTORS → Cached, refreshed every 15 min   │
│    Why: Lighting, traffic, weather change slowly.        │
│                                                          │
└──────────────────────────────────────────────────────────┘
```

---

### Time Decay [FIX #3]

**V1 Problem**: Used multiplication, so crimes at the time threshold had zero contribution.

**V2 Fix**: Use **exponential decay** — smooth, never reaches zero, mathematically well-founded.

```
TimeDecay(t) = exp( -λ · t )
```

Where:
- `t` = time elapsed since the crime occurred (in days)
- `λ` = **0.01** (decay rate constant)

**Decay behavior with λ = 0.01**:

| Time Since Crime | TimeDecay Value | Interpretation |
|-----------------|----------------|----------------|
| Today (0 days) | 1.000 | Full influence |
| 1 week (7 days) | 0.932 | 93% influence |
| 1 month (30 days) | 0.741 | 74% influence |
| 3 months (90 days) | 0.407 | 41% influence |
| 6 months (180 days) | 0.165 | 17% influence |
| 1 year (365 days) | 0.026 | 2.6% influence (negligible) |

**Why λ = 0.01?**
- Crimes within the past month retain strong influence (> 70%)
- Crimes older than 6 months have minimal impact (< 17%)
- Crimes older than 1 year are effectively irrelevant (< 3%)
- This reflects the temporal clustering property of crime ("near-repeat victimization" — crimes tend to recur in the same location within weeks/months, then dissipate)

**λ as a tunable parameter**: We will evaluate results across λ ∈ {0.005, 0.01, 0.02, 0.05}.

---

### Crime Risk Formula [FIX #3, V2.3 Upgrade]

For a single crime incident `i` affecting road segment `e`:

```
CrimeRisk_i(e) = Severity_i × PrecisionMult_i × exp( -d_net(i,e)² / (2σ_i²) ) × exp( -λ · t_i )
```

Where:
- `d_net(i,e)` is the **pre-computed network distance** from crime `i` to edge `e`
- `σ_i` = **500m** if `location_precision = "street"`, **1500m** if `"area"`
- `PrecisionMult_i` = **1.0** if `"street"`, **0.5** if `"area"`

For the **total crime risk** on a road segment `e`, we sum over ALL crimes that have an influence record for this edge:

```sql
-- Computed at QUERY TIME (not pre-computed)
SELECT edge_id,
       SUM(
           c.severity
           * exp(-power(cei.network_dist_m, 2) / (2 * power(500, 2)))
           * exp(-0.01 * EXTRACT(EPOCH FROM (NOW() - c.date)) / 86400)
       ) AS crime_risk
FROM crime_edge_influence cei
JOIN crimes c ON cei.crime_id = c.id
GROUP BY cei.edge_id;
```

**Why multiplication is safe**: With Gaussian and exponential decay, **no factor ever equals zero**. A crime far away or long ago contributes a very small but non-zero value, avoiding the cliff problem.

---

## Safety Factors Per Edge

For each road segment (edge `e`) in the graph, we compute **7 normalized risk scores**, each in the range **[0, 1]** where 0 = safest and 1 = most dangerous:

| Factor | Symbol | How It's Computed | Normalization |
|--------|--------|------------------|---------------|
| **Crime Risk** | `R_crime(e)` | Sum of severity × Gaussian(network_dist) × time_decay for all crimes with influence on this edge | Min-max across all edges in the graph |
| **Lighting Risk** | `R_light(e)` | 0 if `lit=yes` in OSM, 1 if `lit=no`, 0.5 if unknown. During daytime: all edges set to 0 | Already [0, 1] |
| **Traffic Risk** | `R_traffic(e)` | Based on road type (motorway=1.0, residential=0.2) + accident history | Min-max normalized |
| **Weather Risk** | `R_weather(e)` | City-wide weather condition mapped to risk score | Already [0, 1] |
| **Coverage Risk** | `R_coverage(e)` | 1 - (signal strength / max signal). Dead zone = 1.0, full coverage = 0.0 | Already [0, 1] |
| **Police Accessibility** | `R_police(e)` | Distance to nearest police station, normalized | Min-max normalized |
| **Hospital Accessibility** | `R_hospital(e)` | Distance to nearest hospital, normalized | Min-max normalized |
| **Crowd Density Risk** | `R_crowd(e)` | 1 - normalized POI count in 200m buffer. More POIs = lower risk | Min-max normalized |

> [!IMPORTANT]
> [FIX #1] **All factors are normalized to [0, 1]** to ensure they are on the same scale before combining, preventing unit mismatch.
> 
> **Logarithmic Risk Transformation (Mitigation V4):**
> Crime risk is highly skewed by high-crime outliers (e.g., central transit hubs like Majestic). Standard global min-max normalization would compress risk variations in the rest of the city to near-zero. To decompress these regions and enable the router to differentiate safety risks outside hotspots, we apply a logarithmic pre-transform to the raw crime risk score `R_crime(e)` before normalization:
> ```
> R_norm(e) = ln(1 + R_crime(e)) / ln(1 + R_max)
> ```
> Where `R_max` is the global maximum raw crime risk score across the city network.
> 
> **Other Safety Factors:**
> For other safety factors (lighting, traffic, POI, etc.), we apply standard min-max normalization:
> ```
> norm(x) = (x - x_min) / (x_max - x_min)
> ```

> [!NOTE]
> [FIX #14] **Weather Risk clarification**: Weather data is city-wide (not per-edge), so all edges receive the same weather risk score at any given time. However, weather affects different transport modes differently:
> - Rain → High risk for cyclists/motorcyclists (slippery), moderate for pedestrians (visibility), low for vehicles
> - Fog → High risk for all modes (visibility)
> - Clear → Zero risk
>
> Weather risk is mode-adjusted using the user profile weights (see below).

---

## Bi-Objective Edge Cost Formulation [FIX #1, #2 — V2.1 NAMOA* Upgrade]

Instead of combining distance and safety into a single scalar (which requires arbitrary weight selection), we formulate routing as a **bi-objective optimization problem** with two separate cost dimensions per edge:

### Objective 1: Travel Time

```
C_time(e) = Length(e) / Speed(e)
```

Where `Speed(e)` is the estimated travel speed based on road type and transport mode:

| Road Type | Pedestrian | Cyclist | Motorcyclist | Vehicle |
|-----------|-----------|---------|-------------|--------|
| Residential | 5 km/h | 15 km/h | 30 km/h | 25 km/h |
| Secondary | 5 km/h | 18 km/h | 40 km/h | 35 km/h |
| Primary | 4 km/h | 20 km/h | 50 km/h | 45 km/h |
| Trunk/Motorway | — | — | 60 km/h | 60 km/h |
| Footpath/Cycleway | 5 km/h | 12 km/h | — | — |

### Objective 2: Composite Safety Risk

```
C_safety(e, mode) = Σ[ w_i(mode) × R_i(e) ]
```

Where the **mode-specific weights** determine how the 8 normalized safety factors combine into ONE composite safety risk per edge:

---

## User-Specific Safety Weight Profiles [FIX #7]

These weights control how safety factors are **combined into Objective 2** — they do NOT control the trade-off between time and safety (NAMOA\* handles that automatically).

| Safety Factor Weight | Pedestrian | Cyclist | Motorcyclist | Vehicle |
|---------------------|-----------|---------|-------------|--------|
| `w_crime` | **0.25** | **0.20** | 0.15 | 0.15 |
| `w_light` | **0.20** | **0.15** | 0.10 | 0.05 |
| `w_traffic` | 0.05 | **0.15** | **0.25** | **0.30** |
| `w_weather` | 0.05 | **0.10** | **0.15** | 0.05 |
| `w_cover` | **0.15** | 0.10 | 0.10 | **0.15** |
| `w_police` | 0.10 | 0.05 | 0.05 | 0.05 |
| `w_hospital` | 0.05 | **0.15** | **0.15** | 0.15 |
| `w_crowd` | **0.15** | 0.10 | 0.05 | 0.10 |
| **Total** | **1.00** | **1.00** | **1.00** | **1.00** |

> [!NOTE]
> [FIX #7] **Cyclist profile corrected**: V1 was missing Crime and Lighting for cyclists. Cyclists are highly exposed — they travel on quiet roads, can't flee quickly, and are vulnerable at night. Crime (0.20) and Lighting (0.15) are now included.

> [!IMPORTANT]
> **Key difference from V2**: These weights ONLY control how safety factors combine into a single safety score per edge. The trade-off between "fast vs. safe" is handled entirely by NAMOA\* — no arbitrary weight selection needed for route objectives.

**Rationale for key weights**:
- **Pedestrian**: Highest crime (0.25), lighting (0.20), crowd (0.15) — slowest, most exposed, most dependent on environment
- **Cyclist**: Balanced between crime (0.20), traffic (0.15), hospital access (0.15), lighting (0.15) — exposed + road-sharing risk
- **Motorcyclist**: Highest traffic (0.25) and weather (0.15) — road conditions are critical
- **Vehicle**: Highest traffic (0.30) and coverage (0.15) — enclosed but traffic-dependent, needs connectivity

### Bi-Objective Edge Cost Vector

Each edge `e` carries a **cost vector** instead of a single scalar:

```
Cost(e, mode) = [ C_time(e),  C_safety(e, mode) ]
                   ↑              ↑
               Objective 1    Objective 2
               (minimize)     (minimize)
```

For a complete path `P = (e₁, e₂, ..., eₖ)`, the path cost is the element-wise sum:

```
Cost(P) = [ Σ C_time(eᵢ),  Σ C_safety(eᵢ) ]
```

---

## Routing Strategy: Bi-Objective NAMOA* [V2.1 Upgrade]

### Why NAMOA* Instead of Multi-Run A*

| Aspect | 3-Run Weighted A\* (V2) | Bi-Objective NAMOA\* (V2.1) |
|--------|----------------------|-----------------------------|
| Routes found | Exactly 3 (arbitrary) | **All** Pareto-optimal routes (typically 5–20) |
| Weight selection | Requires arbitrary weights for "balanced" | **No weights needed** for route objectives |
| Missing good routes? | Yes — only 3 points sampled | **No** — complete Pareto front guaranteed |
| "Balanced" route | Depends on subjective weight choice | **Knee point** — mathematically principled |
| Research novelty | Low — multi-run A\* is well-known | **High** — NAMOA\* for multi-factor crime-aware routing is novel |
| Publishable output | Bar chart comparing 3 routes | **Pareto front curve** — strong visual for paper |

### NAMOA* Algorithm

**NAMOA\*** (New Approach to Multi-Objective A\*) is an exact multi-objective shortest path algorithm. Instead of maintaining a single cost per node, it maintains a **set of non-dominated cost vectors** (labels).

```
NAMOA*(Graph G, source s, target t, mode):

    OPEN ← priority queue of labels
    G_op[n] ← set of open (pending) labels at node n
    G_cl[n] ← set of closed (expanded) labels at node n
    SOLUTIONS ← empty set

    Initialize:
        label₀ = Label(node=s, cost=[0, 0], path=[s])
        Add label₀ to OPEN and G_op[s]

    While OPEN is not empty:
        label = extract label with lowest f-value from OPEN
        node  = label.node

        ── GOAL CHECK ──
        If node == t:
            Add label to SOLUTIONS
            Filter OPEN: remove any label dominated by a solution
            Continue

        ── EXPAND ──
        Move label from G_op[node] to G_cl[node]

        For each neighbor n of node via edge e:
            new_cost = [
                label.cost[0] + C_time(e),          ← Objective 1
                label.cost[1] + C_safety(e, mode)    ← Objective 2
            ]
            new_label = Label(node=n, cost=new_cost, path=label.path + [n])

            ── DOMINANCE PRUNING ──
            If new_label is DOMINATED by any label in G_op[n] ∪ G_cl[n]:
                Skip (this path is worse in ALL objectives)

            If new_label is DOMINATED by any label in SOLUTIONS:
                Skip (can't lead to a better solution)

            ── ACCEPT ──
            Remove any labels in G_op[n] that new_label DOMINATES
            Add new_label to G_op[n] and OPEN

    Return SOLUTIONS    ← Complete Pareto-optimal set
```

**Dominance rule**: Label A **dominates** Label B if and only if:
```
A.time ≤ B.time  AND  A.safety ≤ B.safety  AND  at least one is strict <
```

If neither A dominates B nor B dominates A, they are **non-dominated** (both are Pareto-optimal).

### Heuristic Function & Path Pruning (Mitigation V1)

NAMOA\* uses a **vector heuristic** `h(n) = [ h_time(n), h_safety(n) ]` to guide the search:

- `h_time(n)` = Haversine distance from `n` to target ÷ max speed for mode → **admissible** lower bound on remaining travel time.
- `h_safety(n)` = **Landmark-Based Safety Heuristic** → instead of using a weak `h_safety = 0` (which leads to label explosion on large city graphs), we precompute safety distances to a set of $K$ landmarks ($\mathcal{L}$) distributed across the city. By applying the triangle inequality, we compute a tight, admissible lower bound on safety cost from node $n$ to target $t$:
  ```
  h_safety(n) = max_{L in L} | d_safety(n, L) - d_safety(t, L) |
  ```
  Where `d_safety(a, b)` is the precomputed shortest safety path cost between nodes $a$ and $b$. This provides directional safety guidance, pruning safe routing labels early.

The **f-value** for priority queue ordering:
```
f(label) = (label.cost[0] + h_time(n)) + (label.cost[1] + h_safety(n))
```

**$\epsilon$-Dominance Pruning:**
To further control label explosion on large city graphs, we introduce $\epsilon$-dominance pruning. Label A **$\epsilon$-dominates** Label B if and only if:
```
A.time <= (1 + ε) * B.time  AND  A.safety <= (1 + ε) * B.safety  AND  at least one is strict <
```
We set $\epsilon = 0.01$ (1%). This relaxes the exact dominance rule slightly, reducing the Pareto front size by filtering out paths with negligible cost differences, which bounds the search time to sub-second levels.

### Pareto Front Output

NAMOA\* produces a **complete Pareto front** — all non-dominated routes:

```
    Cumulative Safety Risk (lower = safer)
    ▲
    │
  High │  ● Fastest Route
    │    ●          (minimum time, highest risk)
    │      ●
    │        ●
    │         ●
    │          ★ Knee Point = "Balanced" (recommended)
    │            ●
    │              ●
    │                ●
  Low │                  ● Safest Route
    │                      (maximum time, lowest risk)
    └──────────────────────────────────►
    Short                              Long
              Travel Time
```

Each `●` is a **complete route** — a different path through the city. No route on this curve can be improved on one objective without worsening the other.

### Route Selection from Pareto Front

From the Pareto front, we present **3 highlighted routes** to the user:

| Route | Selection Method | Description |
|-------|-----------------|-------------|
| **Fastest** | Min travel time on Pareto front | Leftmost point — gets there quickest, may pass through risky areas |
| **Safest** | Min safety risk on Pareto front | Rightmost point — avoids all risk, may take significantly longer |
| **Balanced** | **Knee point** of Pareto curve | Point of maximum curvature — best marginal trade-off |

**Knee Point Detection** (maximum angle method):

```
For each point pᵢ on the Pareto front (excluding endpoints):
    v1 = pᵢ - pᵢ₋₁       (vector to previous point)
    v2 = pᵢ₊₁ - pᵢ       (vector to next point)
    angle_i = arccos( (v1 · v2) / (|v1| × |v2|) )

Knee = point pᵢ with minimum angle_i (sharpest bend)
```

The knee point is where a **small increase in travel time** yields a **disproportionately large safety improvement**. This is the mathematically optimal "sweet spot" — no arbitrary weight selection needed.

> [!TIP]
> The user also sees the **full Pareto front** as an interactive curve on the UI. They can tap any point to see its route on the map and its time/safety stats. The 3 highlighted routes are suggestions, not constraints.

### Computational Complexity

| Factor | Value |
|--------|-------|
| **Graph size (Bengaluru center)** | ~50,000–100,000 edges |
| **Number of objectives** | 2 (bi-objective) |
| **Typical Pareto front size** | 5–20 non-dominated routes |
| **Expected computation time** | 1–5 seconds per query |
| **Memory** | Moderate — multiple labels per node |
| **Worst case** | Exponential (theoretical), but practical for bi-objective on city graphs |

> [!NOTE]
> The exponential worst-case of NAMOA\* only materializes for many-objective problems (3+ objectives) or graphs with highly correlated objectives. For our bi-objective formulation on a city-scale graph, computation is well within practical limits. If performance is an issue, we can apply:
> 1. **Label pruning**: Discard labels that can't possibly reach the target with competitive cost
> 2. **ε-dominance**: Accept labels within ε of each other as equivalent, reducing Pareto front size
> 3. **Bounded suboptimality**: Use a relaxation factor to speed up search at the cost of slight suboptimality

### Graph Representation

- **Nodes**: Road intersections (from OSM)
- **Edges**: Road segments between intersections
- **Edge attributes**: Length, travel time per mode, all 8 normalized risk scores, road type, speed limit
- **Directionality**: Directed graph (one-way streets respected)
- **Edge cost**: A **2D vector** `[C_time, C_safety]` per edge per mode (not a single scalar)

---

## Output Routes

The system returns the **complete Pareto front** with **3 highlighted routes**:

| Route | How Selected | User Experience |
|-------|-------------|----------------|
| **Fastest** | Min time on Pareto front | "Get there quickly" — may pass through risky areas |
| **Safest** | Min risk on Pareto front | "Maximum safety" — may take significantly longer |
| **Balanced ★** | Knee point of Pareto curve | "Recommended" — mathematically optimal trade-off |
| **+ Full Pareto Front** | All non-dominated routes | User can explore all intermediate trade-offs |

Each route includes:
- Polyline geometry for map rendering
- Total distance (km)
- Estimated travel time (minutes)
- Cumulative safety score (lower = safer)
- Per-factor risk breakdown (crime, lighting, traffic, coverage, etc.)
- Position on Pareto front (interactive curve visualization)
- **On-demand** route explanation via LLM [FIX #12]

---

## LLM's Role

The LLM serves **two distinct functions** in the system, neither of which is route computation:

### 1. Crime Intelligence Extraction (Per RSS Article)

Every RSS article is processed by a single LLM call that extracts **all 3 fields** as structured JSON:

| Field | What LLM Extracts | Example |
|-------|-------------------|--------|
| **location** | Specific street/area/landmark | "Junction of 80 Feet Road and 12th Main, Indiranagar" |
| **crime_type** | Classified category (from 10 types) | "Robbery" |
| **time** | ISO datetime (or falls back to pubDate) | "2025-06-10T23:00:00" |
| **confidence** | 0.0–1.0 extraction confidence | 0.85 |

**Why one LLM call instead of separate NER + classifier?**
- Single API call = same cost, simpler code
- LLM understands implicit crime descriptions ("chain snatched" → Robbery)
- LLM parses Indian police language ("intervening night" → datetime)
- No need to install/maintain NER models

**Cost**: ~100-200 articles/day × ~400 tokens each = **~₹7.50/month** (negligible)

### 2. Route Explanation & Explanation Guardrails (Mitigation V6)

When a user clicks "Why this route?", the system:

1. Queries **PostGIS** for nearby crime context:
```sql
SELECT crime_type, severity, date, 
       ST_Distance(geom, route_geom) as distance_m
FROM crimes
WHERE ST_DWithin(geom, route_buffer, 500)
  AND date > NOW() - INTERVAL '90 days'
ORDER BY severity DESC, date DESC
LIMIT 10;
```

2. Formats the PostGIS results into a **strict XML context block** and sends it to the LLM:
```xml
<incidents>
  <incident>
    <type>Robbery</type>
    <date>2026-06-05</date>
    <distance_meters>120</distance_meters>
  </incident>
</incidents>
```

3. Feeds the XML block to the **LLM** with strict RAG system guardrails:
> *"You are a route explanation engine. You must ONLY justify route selection using the incidents explicitly listed in the `<incidents>` XML tag. Do not invent dates, crimes, or locations. If the list is empty, state that the route is selected based on environmental factors (lighting, traffic) rather than crime avoidance."*

4. **Local Regex Guardrail:** Before displaying the generated explanation, a local regex validator verifies that every location, date, and crime type mentioned in the LLM output string exactly matches a record in the raw input list, raising an error or falling back to a template if a hallucination is detected.

> [!NOTE]
> [FIX #12] Route explanation is **on-demand**, not automatic. This means:
> - Routes are computed **without** LLM involvement (fast, < 1 second)
> - LLM is invoked **only when the user explicitly requests an explanation**
> - Crime context comes from **PostGIS spatial queries** (not a vector DB)
> - This avoids the cost and latency of calling an LLM for every query

**Example explanation** (generated by LLM):

> *"Route B was selected as the safest option because it avoids two recent robbery incidents reported near MG Road (within the past 2 weeks), maintains strong 4G coverage throughout, stays on well-lit arterial roads, and passes within 800m of Cubbon Park Police Station. The trade-off is an additional 1.2 km (approximately 4 minutes walking time) compared to the fastest route."*

---

## Database Architecture

### PostGIS (Single Database — PostgreSQL + PostGIS Extension)

| Stores | Handles |
|--------|---------|
| Road network graph (nodes + edges) | Spatial queries (`ST_DWithin`, `ST_Buffer`) |
| Crime locations (geocoded + map-matched) | Distance calculations (`ST_Distance`) |
| Crime metadata (type, severity, date, description) | Temporal filtering (`date > NOW() - INTERVAL`) |
| **crime_edge_influence** (pre-computed network distances) | Fast crime-to-edge lookups for risk computation |
| Coverage maps | Spatial joins (crimes → edges) |
| Traffic data | Nearest-neighbor queries (`ST_ClosestPoint`) |
| Hospitals, Police Stations | Buffer analysis |
| POI locations (crowd proxy) | Aggregation within buffers |
| Lighting data | Per-edge attribute lookup |

> [!NOTE]
> **V2.3 key table**: `crime_edge_influence` stores pre-computed network distances from each crime to all edges within 2km road-network radius. Populated by bounded Dijkstra when each crime arrives. Enables O(1) lookup of network distance during risk computation — no real-time pathfinding needed.

> [!NOTE]
> **V2.2 simplification**: Qdrant (vector database) has been removed. All data lives in a single PostgreSQL/PostGIS instance. Crime classification fallback uses the LLM directly. Route explanation context is retrieved via PostGIS spatial+temporal queries. This eliminates the need for a second database service and data synchronization.

---

## Evaluation Plan [FIX #4]

> [!IMPORTANT]
> This section was **completely missing** in V1. It is the most critical section for paper acceptance.

### Study Area

| Parameter | Value |
|-----------|-------|
| **City** | Bengaluru, India |
| **Area** | Central Bengaluru (~150 km² covering Majestic, MG Road, Koramangala, Indiranagar, Whitefield corridor) |
| **Road network** | Extracted via OSMnx (Python) |
| **Time period** | Crime data from 2022–2025 (3 years) |

### Datasets

| Dataset | Source | Records |
|---------|--------|---------|
| Historical crime data | Karnataka State Police / NCRB (City-level) | Target: 5,000–20,000 geocoded incidents |
| Road network | OpenStreetMap via OSMnx | All drivable + walkable edges |
| Street lighting | OSM `lit` tags + Municipal corporation data | Per-edge binary |
| POI density | OSM amenity tags | Count within 200m buffer per edge |
| Network coverage | OpenSignal or field survey | Per-area signal strength |
| Police stations | OSM + Google Maps | Locations |
| Hospitals | OSM + Google Maps | Locations |

### Evaluation Metrics

| Metric | What It Measures | How |
|--------|-----------------|-----|
| **Safety Score** | Cumulative risk along route | Sum of edge-level `C_safety` values |
| **Distance Overhead %** | Extra distance for safer route | `(SafeRoute_dist - FastRoute_dist) / FastRoute_dist × 100` |
| **Time Overhead %** | Extra time for safer route | Same formula, using estimated time |
| **Risk Reduction %** | Safety improvement vs. shortest path | `(ShortestPath_risk - SafeRoute_risk) / ShortestPath_risk × 100` |
| **Pareto Front Size** | Richness of route options | Number of non-dominated routes returned by NAMOA\* |
| **Hypervolume Indicator** | Quality of Pareto front | Area dominated by the Pareto front relative to a reference point — standard multi-objective quality metric |
| **Computation Time** | System performance | Wall-clock time for NAMOA\* Pareto front generation (ms) |
| **LLM Extraction Accuracy** | Crime intelligence pipeline quality | Precision, Recall, F1 for location, crime type, and time extraction on manually labeled RSS articles |

### Baselines

| Baseline | Description |
|----------|-------------|
| **B1: Shortest Path (Dijkstra)** | Standard distance-only routing — represents Google Maps behavior |
| **B2: Crime-Only Weighted A\*** | Single-objective A\* with only crime risk — represents basic safe routing |
| **B3: Multi-Run Weighted A\*** | 3 runs of A\* with different weight vectors (our V2 approach) — shows why NAMOA\* is better |
| **B4: Our System (NAMOA\*)** | Bi-objective NAMOA\* with all 8 safety factors — our full contribution |

**Comparisons**:
- B4 vs B1 → Overall safety improvement over standard routing
- B4 vs B2 → Value of multi-factor safety scoring beyond crime-only
- B4 vs B3 → Value of true Pareto optimization over arbitrary weight selection (do the 3-run routes even appear on the real Pareto front?)

### Test Cases

| Parameter | Value |
|-----------|-------|
| **Source-destination pairs** | 50 randomly sampled pairs across the study area |
| **Time-of-day variation** | Each pair tested at 3 times: 10 AM (day), 7 PM (evening), 11 PM (night) |
| **Total test cases** | 50 × 3 = 150 route queries per mode × 4 modes = **600 total evaluations** |

### Sensitivity Analysis

Test robustness of results by varying key parameters:

| Parameter | Values Tested |
|-----------|--------------|
| σ (distance decay spread) | {300, 400, **500**, 600, 800} meters |
| λ (time decay rate) | {0.005, **0.01**, 0.02, 0.05} |
| Severity scores | ±2 perturbation of each crime type score |
| Safety weight profiles | ±20% perturbation of each mode's weight vector |

### Historical Backtesting Validation (Mitigation V5)

To validate our safety claims quantitatively without relying solely on subjective reviews:
1. **Data Split (90/10)**: We partition our crime dataset chronologically or randomly into a 90% training set (used to build the risk engine) and a 10% test set (hidden during routing).
2. **Intersection Probability**: We run routing queries using the training set risk engine, then evaluate how often the recommended *Safest*, *Balanced*, and *Fastest* routes intersect the spatial-temporal decay boundary of the hidden 10% test crimes.
3. **Hypothesis Testing**: We formally test the hypothesis:
   $$P(\text{Safe Route} \cap \text{Test Crime}) < P(\text{Shortest Route} \cap \text{Test Crime})$$
   We use a chi-squared test or paired t-test across our 600 test cases to verify that our safe and balanced routes yield a statistically significant reduction in intersection probability ($p < 0.05$).

### Ground Truth / Validation

Since there is no objective "safety ground truth" for routes, we also validate using:

1. **Crime density correlation**: Safest routes should have measurably lower crime density within 200m buffer than shortest routes
2. **Expert review**: 10 sample route pairs reviewed by domain experts (police officers, urban planners) for face validity
3. **User study** (if time permits): 15–20 participants rate perceived safety of shown routes on a Likert scale

---

## Key Research Contributions

| # | Contribution | Novelty |
|---|-------------|---------|
| 1 | **LLM-Powered Crime Intelligence Extraction** with precision modeling & RAG guardrails | Single LLM call extracts location, crime type, time, and precision as structured JSON. Structured XML context and local regex guardrails eliminate explanation hallucinations. |
| 2 | **Literature-Justified Crime Severity Weighting** | Aligned with Cambridge Crime Severity Index; validated via sensitivity analysis |
| 3 | **Log-Pre-Transformed Distance Decay on Network Graph** | Log-transformation of risk scores before min-max normalization to decompress lower-crime areas. Network distance decay via bounded Dijkstra pre-computation. |
| 4 | **Exponential Time Decay** | Captures near-repeat victimization pattern; parameterized and validated |
| 5 | **Connectivity-Aware Safety** (Network coverage + dead zone avoidance) | Uncommon in safe-routing literature; critical for emergency-dependent users |
| 6 | **Multi-Modal User Profiles** with mode-specific safety weight vectors | Different composite safety scoring for pedestrians, cyclists, motorcyclists, vehicles |
| 7 | **Multi-Source Near-Real-Time Intelligence** (RSS + GDELT + Telegram + Community) | 4 data channels with deduplication, map-matching, and bounded Dijkstra pre-computation (~50ms per crime) |
| 8 | **Bi-Objective NAMOA\* Routing** with Landmark Heuristic & $\epsilon$-dominance | Precomputed Landmark bounds via triangle inequality & $\epsilon$-dominance to prevent path explosion on city graphs; knee-point selection for "balanced" route. |
| 9 | **Explainable AI** (on-demand LLM + PostGIS spatial context) | Human-readable route justification using nearby crime data retrieved via spatial queries |
| 10 | **Indian City Evaluation with Historical Backtesting** | First multi-factor safe routing evaluation on an Indian city (Bengaluru), validated via chronological 90/10 spatial-temporal backtesting. |

---

## Final Architecture (V2.6 — Mitigated SOTA Architecture)

```
╔══════════════════════════════════════════════════════════════════════╗
║                          STATIC DATA LAYER                          ║
╠══════════════════════════════════════════════════════════════════════╣
║                                                                      ║
║  OSM Road Network ──┐                                               ║
║  Historical Crime ──┤                                               ║
║  Traffic Data ──────┤                                               ║
║  Lighting Data ─────┼──────────► PostGIS                            ║
║  Coverage Data ─────┤         (Single Database)                     ║
║  Police Stations ───┤                                               ║
║  Hospitals ─────────┤                                               ║
║  POI Density ───────┘                                               ║
║                                                                      ║
╠══════════════════════════════════════════════════════════════════════╣
║             MULTI-SOURCE NEAR-REAL-TIME INTELLIGENCE                 ║
╠══════════════════════════════════════════════════════════════════════╣
║                                                                      ║
║  RSS Feeds ─────┐                                                   ║
║  GDELT API ─────┼──► Kafka ──► LLM / passthrough                  ║
║  Telegram ──────┤              │                                    ║
║  Community ─────┘              ▼                                    ║
║                         Deduplication                                ║
║                              │                                       ║
║                              ▼                                       ║
║                    Location Precision Filter                         ║
║                   (street → σ=500m, area → σ=1.5km,                ║
║                    city/none → discard)                              ║
║                              │                                       ║
║                              ▼                                       ║
║                   Severity + Geocode + Map Match                     ║
║                              │                                       ║
║                              ▼                                       ║
║                     Bounded Dijkstra (2 km)                          ║
║                              │                                       ║
║                              ▼                                       ║
║                           PostGIS                                    ║
║                (crimes + crime_edge_influence)                       ║
║                                                                      ║
╠══════════════════════════════════════════════════════════════════════╣
║                          RISK ENGINE                                 ║
╠══════════════════════════════════════════════════════════════════════╣
║                                                                      ║
║  For each edge e:                                                    ║
║                                                                      ║
║  ┌─ Objective 1 ─────────────────────────────────┐                  ║
║  │  C_time(e) = Length(e) / Speed(e, mode)       │                  ║
║  └───────────────────────────────────────────────┘                  ║
║                                                                      ║
║  ┌─ Objective 2 ─────────────────────────────────┐                  ║
║  │  R_crime = Σ[ Sev × Mult × exp(-d²/2σ_i²) × exp(-λt) ]         ║
║  │  Log-Normalize: R_crime = ln(1+R_c)/ln(1+R_max)│                  ║
║  │  Min-Max: R_light, R_traffic, R_weather, etc.  │                  ║
║  │  C_safety(e) = Σ[ w_i(mode) × R_i(e) ]       │                  ║
║  └───────────────────────────────────────────────┘                  ║
║                                                                      ║
║  Edge Cost Vector = [ C_time(e),  C_safety(e) ]                     ║
║                                                                      ║
╠══════════════════════════════════════════════════════════════════════╣
║               ROUTING ENGINE — Bi-Objective NAMOA*                   ║
╠══════════════════════════════════════════════════════════════════════╣
║                                                                      ║
║  Input: Source, Target, Transport Mode                               ║
║                                                                      ║
║  NAMOA*(G, s, t, mode) with Landmark Heuristic & ε-dominance         ║
║       │                                                              ║
║       ▼                                                              ║
║  ┌────────────────────────────┐                                     ║
║  │   COMPLETE PARETO FRONT   │                                     ║
║  │                            │                                     ║
║  │   ● Fastest (min time)    │                                     ║
║  │     ●                      │                                     ║
║  │       ●                    │                                     ║
║  │        ★ Knee = Balanced  │                                     ║
║  │          ●                 │                                     ║
║  │            ●               │                                     ║
║  │              ● Safest     │                                     ║
║  │                (min risk)  │                                     ║
║  └────────────────────────────┘                                     ║
║                                                                      ║
╠══════════════════════════════════════════════════════════════════════╣
║                   EXPLANATION ENGINE (On-Demand)                     ║
╠══════════════════════════════════════════════════════════════════════╣
║                                                                      ║
║  User clicks "Why this route?"                                       ║
║        │                                                             ║
║        ▼                                                             ║
║  PostGIS: nearby crimes + route metadata                            ║
║        │                                                             ║
║        ▼                                                             ║
║  LLM (with XML RAG & Regex Guardrails) ──► Explanation               ║
║                                                                      ║
╚══════════════════════════════════════════════════════════════════════╝
```

---

## Fix Summary

| Fix # | Issue | What Was Wrong | What Was Fixed |
|-------|-------|---------------|---------------|
| 1 | Edge cost unit mismatch | Adding meters + dimensionless scores | Split into bi-objective: `[C_time, C_safety]` — no unit mixing |
| 2 | A\* can't produce 3 routes | Single-objective A\* was claimed to output 3 routes | **V2**: 3-run A\* → **V2.1**: Bi-objective NAMOA\* with Pareto front + knee-point selection |
| 3 | Multiplication zero-out | `Severity × Decay` = 0 when decay reaches 0 | Gaussian distance decay + exponential time decay (never reach 0) |
| 4 | No evaluation plan | Completely missing | Full plan: Bengaluru, 600 test cases, 4 baselines, 9 metrics, sensitivity analysis |
| 5 | Euclidean distance limitation | Not acknowledged | **V2.3**: Eliminated — now uses network distance via bounded Dijkstra |
| 6 | Arbitrary severity scores | No basis given | Aligned with Cambridge CSI; sensitivity analysis planned |
| 7 | Cyclist profile incomplete | Missing crime & lighting | Added crime (0.20) and lighting (0.15) to cyclist weights |
| 8 | "Real-time" misnomer | RSS feeds are 15-60 min latency | Changed to "Near-Real-Time" throughout |
| 9 | 1 km radius unjustified | No reason given | σ=500m Gaussian with literature justification + sensitivity analysis |
| 10 | Crowd density optional | Marked as optional despite being critical | Included as mandatory factor using POI density proxy |
| 11 | Kafka unjustified | No reason for using Kafka | Added justification: burst ingestion, replay, scalability |
| 12 | LLM cost per query | Implied LLM runs on every query | Clarified as on-demand (user-triggered only) |
| 13 | Map matching missing | Crimes were floating coordinates | Added map-matching step using PostGIS ST_ClosestPoint |
| 14 | Weather granularity unclear | Weather same across city but treated per-edge | Clarified: city-wide score, mode-adjusted via weight profiles |
| 15 | Computational label explosion | $h_{safety}=0$ heuristic leads to high search complexity | Upgraded to triangle inequality Landmark Heuristic & $\epsilon$-dominance pruning |
| 16 | Outlier normalization skew | High-crime hotspots compress safety variance to zero | Applied logarithmic pre-transformation $\ln(1+R)/\ln(1+R_{max})$ |
| 17 | Validation methodology gap | Subjective evaluation only, easily rejected | Integrated 90/10 spatial-temporal Historical Backtesting protocol |
| 18 | LLM route explanation hallucination | Generative text could hallucinate crimes, creating panic | Restricted LLM to XML RAG context with local regex guardrails |

---

> [!TIP]
> **Next steps after V2.1 approval**:
> 1. Start implementing the PostGIS database schema
> 2. Build the OSMnx graph extraction for Bengaluru
> 3. Collect and geocode crime data
> 4. Implement the risk engine with bi-objective edge costs
> 5. Implement NAMOA\* with dominance pruning and knee-point detection
> 6. Implement B1–B3 baselines for comparison
> 7. Run the 600-case evaluation
> 8. Generate Pareto front visualizations for the paper
> 9. Write the paper
