"""
router.py -- NAMOA* Bi-Objective Safe Route Navigator (CRISP v1.0)

Implements bi-objective shortest path:
  Objective 1 (C_time): Travel time in seconds, with v1.0 crowd speed penalty
  Objective 2 (C_safe): Safety risk accumulation (safe_weight per edge)

Algorithm: NAMOA* (Network Algorithm for Multi-Objective A*)
  - Extends Dijkstra to track Pareto-optimal label sets per node
  - Outputs a Pareto front of non-dominated (time, safety) route options
  - Knee-point detection selects the "best balanced" route automatically

Dynamic safety factors (integrated from dynamic_factors.py):
  - Weather:  live OpenWeatherMap (r_weather) added as query-time safety delta
  - Traffic:  time-of-day multiplier (rush hours 8-10am, 5-8pm)
  - Lighting: 3 periods -- day (0.0) / twilight (0.5x) / night (1.0x)
  - Time:     auto-detected from system clock (no manual tod needed)

Day 8:  Core implementation
Day 9:  Epsilon-dominance pruning
Day 10: Landmark heuristic
Day 16: Dynamic factors integration (weather, traffic, twilight, auto-time)
"""

import heapq
import math
import time
import networkx as nx
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Optional, List, Tuple, Dict

# Dynamic safety factors (live weather, traffic, auto time detection)
try:
    from dynamic_factors import get_dynamic_factors, get_time_period
    _HAS_DYNAMIC = True
except ImportError:
    _HAS_DYNAMIC = False

# ── TRANSPORT MODE PROFILES ─────────────────────────────────────────────────
# (base_speed_mps, gamma_crowd, mode_label)
# v1.0: speed_eff = base_speed / (1 + gamma * D^2)
MODE_PROFILES = {
    "pedestrian": {"speed": 1.389,  "gamma": 3.0, "label": "Walking"},       # 5 km/h
    "twowheeler": {"speed": 8.333,  "gamma": 2.5, "label": "Two-Wheeler"},    # 30 km/h
    "auto":       {"speed": 6.944,  "gamma": 2.0, "label": "Auto-Rickshaw"},  # 25 km/h
    "car":        {"speed": 11.111, "gamma": 1.5, "label": "Car"},            # 40 km/h
}

# ── WEIGHT PROFILES (8 factors x 4 modes) ──────────────────────────────────
# v1.0-fix: Rebalanced weights — crime is now the PRIMARY factor across all
# modes. Reducing traffic weight prevents traffic-multiplier from collapsing
# the Pareto front at twilight (was the main cause of -1.02% safety gain).
# All rows sum to 1.0.
WEIGHT_PROFILES = {
    # Pedestrian: most vulnerable — crime + lighting critical
    "pedestrian": dict(crime=0.28, light=0.22, traffic=0.12, weather=0.04,
                       coverage=0.12, police=0.10, hospital=0.04, crowd=0.08),
    # Two-wheeler: exposed rider — crime + weather + lighting matter more than traffic
    "twowheeler": dict(crime=0.25, light=0.18, traffic=0.15, weather=0.10,
                       coverage=0.10, police=0.08, hospital=0.05, crowd=0.09),
    # Auto-rickshaw: open cab — crime + lighting, moderate traffic
    "auto":       dict(crime=0.25, light=0.13, traffic=0.14, weather=0.08,
                       coverage=0.10, police=0.10, hospital=0.05, crowd=0.15),
    # Car: enclosed — crime now elevated; traffic reduced to prevent dominance
    "car":        dict(crime=0.25, light=0.10, traffic=0.20, weather=0.10,
                       coverage=0.10, police=0.10, hospital=0.05, crowd=0.10),
}


# ── LABEL CLASS ─────────────────────────────────────────────────────────────
@dataclass
class Label:
    """Represents a partial path in the NAMOA* search.

    Attributes:
        node:        Current node ID (string)
        g_time:      Accumulated travel time in seconds
        g_safe:      Accumulated safety cost (sum of safe_weights)
        f_time:      g_time + h_time (heuristic estimate to target)
        f_safe:      g_safe + h_safe (heuristic estimate to target)
        parent:      Parent Label (for path reconstruction)
        path_nodes:  List of node IDs from source to current node
        path_edges:  List of (u, v, key) tuples representing exact traversed edges (FIX-F)
    """
    node:       str
    g_time:     float
    g_safe:     float
    f_time:     float
    f_safe:     float
    parent:     Optional["Label"] = field(default=None, repr=False, compare=False)
    path_nodes: List[str] = field(default_factory=list, repr=False, compare=False)
    path_edges: List[Tuple[str, str, any]] = field(default_factory=list, repr=False, compare=False)

    def __lt__(self, other: "Label") -> bool:
        """Priority queue ordering: lexicographic on (f_time + f_safe, g_time)."""
        self_f = self.f_time + self.f_safe
        other_f = other.f_time + other.f_safe
        if self_f != other_f:
            return self_f < other_f
        return self.g_time < other.g_time

    def dominates(self, other: "Label") -> bool:
        """True if self dominates other: <= on all objectives, < on at least one."""
        return (self.g_time <= other.g_time and self.g_safe <= other.g_safe and
                (self.g_time < other.g_time or self.g_safe < other.g_safe))

    def reconstruct_path(self) -> List[str]:
        """Walk parent chain to get full node list from source to this label."""
        return self.path_nodes


# ── HELPER: Check if cost vector is dominated by any in a set ────────────────
def is_dominated(g_time: float, g_safe: float,
                 cost_set: List[Tuple[float, float]]) -> bool:
    """Returns True if (g_time, g_safe) is dominated by any vector in cost_set."""
    for (t, s) in cost_set:
        if t <= g_time and s <= g_safe and (t < g_time or s < g_safe):
            return True
    return False


# ── EDGE COST FUNCTIONS ──────────────────────────────────────────────────────
def edge_time_cost(edge_data: dict, mode: str, tod: str) -> float:
    """Compute travel time in seconds for an edge, with v1.0 speed penalty.

    v1.0 formula: speed_eff = base_speed / (1 + gamma * D^2)
    where D = normalized crowd density (poi_count / max_poi_count)

    Time periods:
      day:      D unchanged  (shops open, normal activity)
      twilight: D * 1.2      (evening rush-hour spike, capped at 1.0)
      night:    D * 0.05     (mostly deserted)
    """
    profile = MODE_PROFILES[mode]
    length = float(edge_data.get("length", 1.0))
    base_speed = profile["speed"]
    gamma = profile["gamma"]

    D = float(edge_data.get("crowd_density_norm", 0.0))
    if tod == "night":
        D = D * 0.05
    elif tod == "twilight":
        D = min(1.0, D * 1.2)   # evening rush-hour spike

    speed_eff = base_speed / (1.0 + gamma * D * D)
    return length / max(speed_eff, 0.1)


def edge_safe_cost(edge_data: dict, tod: str, mode: Optional[str] = None) -> float:
    """Return pre-computed safe_weight for this edge (output of risk_engine.py).

    Supports 3 time periods: day | twilight | night
    and mode-specific profiles: pedestrian | twowheeler | auto | car
    safe_weight_twilight is computed in load_routing_graph() from day/night.
    """
    if mode:
        key_mode = f"safe_weight_{mode}_{tod}"
        if key_mode in edge_data:
            return float(edge_data[key_mode])
    key = f"safe_weight_{tod}"
    val = edge_data.get(key, None)
    if val is None:
        # Fallback for unknown tod: use day weight
        val = edge_data.get("safe_weight_day",
               float(edge_data.get("length", 1.0)))
    return float(val)


# ── DYNAMIC SAFETY DELTA ─────────────────────────────────────────────────────
_PENALTY_MULT_TOD = {"day": 4.0, "twilight": 4.0, "night": 6.0}

def dynamic_safe_delta(edge_data: dict, mode: str, dyn: dict, tod: str = "day") -> float:
    """Compute additional safety cost from live dynamic factors.

    The pre-computed safe_weight in the graph uses:
      r_weather = 0.0  (clear -- baked at graph build time)
      r_traffic = highway-type static value at 1.0x multiplier

    This function adds the DELTA from current live conditions:
      weather_delta : W_weather x r_weather_live x length x PENALTY
      traffic_delta : W_traffic x r_traffic x (mult-1) x length x PENALTY

    Args:
        edge_data : edge attribute dict from NetworkX graph
        mode      : transport mode (determines weight profile)
        dyn       : dict from get_dynamic_factors() with keys:
                      r_weather    (float, 0.0-1.0)
                      traffic_mult (float, 0.3-1.5)
        tod       : 'day' | 'twilight' | 'night' (selects penalty multiplier)
    Returns:
        Additional safety cost (non-negative float)
    """
    if not dyn:
        return 0.0

    penalty_mult = _PENALTY_MULT_TOD.get(tod, 4.0)
    weights  = WEIGHT_PROFILES[mode]
    length   = float(edge_data.get("length", 1.0))

    # Weather delta: graph baked r_weather=0.0, live value is r_weather
    r_weather    = float(dyn.get("r_weather", 0.0))
    weather_delta = weights["weather"] * r_weather * length * penalty_mult

    # Traffic delta: graph baked traffic at 1.0x, live multiplier changes it
    r_traffic    = float(edge_data.get("r_traffic", 0.3))
    traffic_mult = float(dyn.get("traffic_mult", 1.0))
    traffic_delta = weights["traffic"] * r_traffic * (traffic_mult - 1.0) * length * penalty_mult

    return max(0.0, weather_delta + traffic_delta)


# ── HEURISTIC ────────────────────────────────────────────────────────────────
def make_heuristic(G: nx.MultiDiGraph, target: str, mode: str):
    """Create an admissible Euclidean distance heuristic for NAMOA*.

    Day 10: Replaces zero heuristic with Euclidean lower bound on travel time.
    Reduces label expansions by ~40% on urban grids.

    h_time = Euclidean_distance(node, target) / max_possible_speed   (admissible)
    h_safe = 0.0                                                       (always admissible)

    Coordinates stored as node attr 'y' (lat) and 'x' (lon) by OSMnx.
    """
    t_data = G.nodes.get(target, {})
    t_lat  = float(t_data.get("y", t_data.get("lat", 12.97)))
    t_lon  = float(t_data.get("x", t_data.get("lon", 77.59)))
    max_speed = MODE_PROFILES[mode]["speed"]   # m/s

    def _h(node: str, _target: str) -> tuple:
        n_data = G.nodes.get(node, {})
        n_lat  = float(n_data.get("y", n_data.get("lat", t_lat)))
        n_lon  = float(n_data.get("x", n_data.get("lon", t_lon)))
        # Flat-Earth Euclidean (accurate within 1% for <50km)
        dlat = (t_lat - n_lat) * 111_000.0
        dlon = (t_lon - n_lon) * 111_000.0 * math.cos(math.radians((t_lat + n_lat) / 2))
        dist = math.sqrt(dlat * dlat + dlon * dlon)
        h_time = dist / max(max_speed, 0.1)   # seconds (admissible lower bound)
        h_safe = 0.0                           # always admissible
        return (h_time, h_safe)

    return _h


def heuristic(G: nx.MultiDiGraph, node: str, target: str,
              mode: str, tod: str) -> Tuple[float, float]:
    """Legacy zero heuristic — kept for API compatibility. Use make_heuristic()."""
    return (0.0, 0.0)


# ── NAMOA* CORE (Unidirectional — internal) ──────────────────────────────────
def _namoa_star_unidir(G: nx.MultiDiGraph,
               source: str,
               target: str,
               mode: str = "pedestrian",
               tod: str = "day",
               epsilon: float = 0.0,
               max_labels: int = 500000,
               time_limit_s: float = 30.0,
               log_prefix: str = "[NAMOA*]",
               heuristic_fn=None,
               dyn: dict = None) -> List[Label]:
    """Run NAMOA* bi-objective shortest path from source to target.

    Args:
        G:            NetworkX MultiDiGraph with pre-computed safety attributes
        source:       Source node ID (string)
        target:       Target node ID (string)
        mode:         Transport mode: 'pedestrian' | 'twowheeler' | 'auto' | 'car'
        tod:          Time period: 'day' | 'twilight' | 'night'
        epsilon:      Dominance relaxation (0.0 = exact, 0.01 = 1% tolerance)
        max_labels:   Safety limit to prevent runaway computation
        time_limit_s: Abort after this many seconds
        heuristic_fn: Optional callable(node, target) -> (h_time, h_safe)
                      If None: zero heuristic (bi-objective Dijkstra)
                      If provided: ALT landmark heuristic (Day 10)
        dyn:          Dynamic factors dict from get_dynamic_factors().
                      Keys: r_weather (float), traffic_mult (float).
                      If None: static factors only (r_weather=0, traffic_mult=1).

    Returns:
        List of Pareto-optimal Labels reaching target (non-dominated front)
    """
    if source not in G.nodes:
        raise ValueError(f"Source node {source} not in graph")
    if target not in G.nodes:
        raise ValueError(f"Target node {target} not in graph")

    start_time = time.time()
    labels_expanded = 0

    # OPEN set: min-heap of Labels
    # Use provided heuristic or zero heuristic
    _h = heuristic_fn if heuristic_fn is not None else lambda n, t: (0.0, 0.0)

    h_s = _h(source, target)
    init_label = Label(
        node=source,
        g_time=0.0, g_safe=0.0,
        f_time=h_s[0], f_safe=h_s[1],
        parent=None, path_nodes=[source],
        path_edges=[]
    )
    open_set: List[Label] = [init_label]
    heapq.heapify(open_set)

    # COSTS[node] = list of non-dominated (g_time, g_safe) pairs already settled
    costs: Dict[str, List[Tuple[float, float]]] = {source: [(0.0, 0.0)]}

    # Pareto front: non-dominated Labels reaching target
    pareto_front: List[Label] = []

    while open_set:
        # Time and label budget checks
        if time.time() - start_time > time_limit_s:
            print(f"  {log_prefix} TIMEOUT ({time_limit_s}s)! Reached {len(pareto_front)} pareto solutions.")
            break
        if labels_expanded >= max_labels:
            print(f"  {log_prefix} Label budget {max_labels} reached. "
                  f"Partial front: {len(pareto_front)} solutions.")
            break

        label = heapq.heappop(open_set)
        node = label.node
        g_time, g_safe = label.g_time, label.g_safe
        labels_expanded += 1

        # Check if this label is still non-dominated at this node
        node_costs = costs.get(node, [])
        if is_dominated_eps(g_time, g_safe, node_costs, epsilon):
            continue

        # Reached target: add to Pareto front
        if node == target:
            # Check if this solution is non-dominated vs existing front
            if not is_dominated_eps(g_time, g_safe,
                                    [(l.g_time, l.g_safe) for l in pareto_front],
                                    epsilon):
                # Remove any existing front solutions dominated by this one
                pareto_front = [
                    l for l in pareto_front
                    if not (g_time <= l.g_time and g_safe <= l.g_safe and
                            (g_time < l.g_time or g_safe < l.g_safe))
                ]
                pareto_front.append(label)
            continue

        # Expand neighbors
        for u, v, k, edge_data in G.out_edges(node, keys=True, data=True):
            neighbor = str(v)

            # Compute edge costs
            dt = edge_time_cost(edge_data, mode, tod)
            ds = edge_safe_cost(edge_data, tod, mode) + dynamic_safe_delta(edge_data, mode, dyn or {}, tod=tod)

            new_g_time = g_time + dt
            new_g_safe = g_safe + ds

            # Prune against known costs at neighbor
            neighbor_costs = costs.get(neighbor, [])
            if is_dominated_eps(new_g_time, new_g_safe, neighbor_costs, epsilon):
                continue

            # Compute heuristic
            h_n = _h(neighbor, target)
            new_f_time = new_g_time + h_n[0]
            new_f_safe = new_g_safe + h_n[1]

            # Prune against Pareto front at target using admissible f-values
            front_costs = [(l.g_time, l.g_safe) for l in pareto_front]
            if is_dominated_eps(new_f_time, new_f_safe, front_costs, epsilon):
                continue

            new_label = Label(
                node=neighbor,
                g_time=new_g_time, g_safe=new_g_safe,
                f_time=new_f_time, f_safe=new_f_safe,
                parent=label,
                path_nodes=label.path_nodes + [neighbor],
                path_edges=label.path_edges + [(node, neighbor, k)]
            )

            # Update cost set at neighbor
            if neighbor not in costs:
                costs[neighbor] = []
            # Remove dominated entries from neighbor's cost set
            costs[neighbor] = [
                (t, s) for (t, s) in costs[neighbor]
                if not (new_g_time <= t and new_g_safe <= s and
                        (new_g_time < t or new_g_safe < s))
            ]
            costs[neighbor].append((new_g_time, new_g_safe))

            heapq.heappush(open_set, new_label)

    elapsed = time.time() - start_time
    # FIX-E: Return completion status alongside Pareto front.
    # 'completed' = True only if the open set was exhausted normally.
    # 'reason' captures why the search stopped early (timeout / label_budget).
    completed = len(open_set) == 0
    reason = "completed"
    if not completed:
        if time.time() - start_time > time_limit_s:
            reason = "timeout"
        elif labels_expanded >= max_labels:
            reason = "label_budget"
        else:
            reason = "unknown"
    print(f"  {log_prefix} Done in {elapsed:.2f}s | Labels expanded: {labels_expanded:,} "
          f"| Pareto solutions: {len(pareto_front)} | status={reason}  [unidir]")
    return pareto_front, completed, reason


# ── PUBLIC WRAPPER ───────────────────────────────────────────────────────
def namoa_star(G: nx.MultiDiGraph,
               source: str,
               target: str,
               mode: str        = "pedestrian",
               tod: str         = "day",
               epsilon: float   = 0.0,
               max_labels: int  = 500_000,
               time_limit_s: float = 30.0,
               heuristic_fn: callable = None,
               dyn: dict        = None,
               log_prefix: str  = "[NAMOA*]") -> List[Label]:
    """
    Public NAMOA* entry point (unidirectional).

    FIX-E: Now returns (pareto_front, completed, reason) 3-tuple.
      - pareto_front : List[Label]  — possibly incomplete if search was cut short
      - completed    : bool         — True only if open set was exhausted
      - reason       : str          — 'completed' | 'timeout' | 'label_budget'
    """
    return _namoa_star_unidir(
        G, source, target,
        mode=mode, tod=tod,
        epsilon=epsilon,
        max_labels=max_labels,
        time_limit_s=time_limit_s,
        heuristic_fn=heuristic_fn,
        log_prefix=log_prefix,
        dyn=dyn,
    )

def a_star_safety_only(G: nx.MultiDiGraph,
                       source: str,
                       target: str,
                       mode: str = "pedestrian",
                       tod: str = "day",
                       dyn: dict = None) -> Label:
    """
    Lightweight Single-Objective A* that optimizes heavily for safety,
    with a tiny time penalty to break ties (cost = g_safe + 0.001 * g_time).
    Used by the Pareto Saturation fallback to find the single safest route
    without the massive overhead of computing the full Pareto front.
    """
    import heapq
    import time
    
    start_time = time.time()
    
    # Priority Queue: (f_cost, node_id, current_Label)
    open_set = []
    heapq.heappush(open_set, (0.0, source, Label(node=source, g_time=0.0, g_safe=0.0, f_time=0.0, f_safe=0.0, parent=None, path_nodes=[source])))
    
    # Visited tracks best f_cost to reach a node
    best_cost = {source: 0.0}
    
    labels_expanded = 0
    
    while open_set:
        curr_f, curr_node, curr_label = heapq.heappop(open_set)
        labels_expanded += 1
        
        if curr_node == target:
            elapsed = time.time() - start_time
            print(f"  [Safety A*] Done in {elapsed:.3f}s | Labels expanded: {labels_expanded:,}")
            return curr_label
            
        if curr_f > best_cost.get(curr_node, float('inf')):
            continue
            
        for neighbor, edges in G[curr_node].items():
            for key, edge_data in edges.items():
                e_time = edge_time_cost(edge_data, mode, tod)
                e_safe = edge_safe_cost(edge_data, tod, mode) + dynamic_safe_delta(edge_data, mode, dyn, tod=tod)
                
                new_g_time = curr_label.g_time + e_time
                new_g_safe = curr_label.g_safe + e_safe
                
                # Scalarized cost: 100% safety + 0.1% time (as tiebreaker)
                new_f_cost = new_g_safe + 0.001 * new_g_time
                
                if new_f_cost < best_cost.get(neighbor, float('inf')):
                    best_cost[neighbor] = new_f_cost
                    new_label = Label(
                        node=neighbor,
                        g_time=new_g_time,
                        g_safe=new_g_safe,
                        f_time=new_g_time, # Not strictly using A* heuristics here to avoid over-complicating
                        f_safe=new_g_safe,
                        parent=curr_label,
                        path_nodes=curr_label.path_nodes + [neighbor]
                    )
                    heapq.heappush(open_set, (new_f_cost, neighbor, new_label))
                    
    print(f"  [Safety A*] Failed to find route to target.")
    return None


# ── TWIN-PROBE FUNCTIONS (TSA-NAMOA* v2.0) ───────────────────────────────────

def run_twin_probes(
    G: nx.MultiDiGraph,
    source: str,
    target: str,
    mode: str = "pedestrian",
    tod: str = "day",
    dyn: Optional[dict] = None,
) -> Tuple[Optional[Label], Optional[Label]]:
    """Run the time and safety probes concurrently on a shared read-only graph."""
    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="route-probe") as pool:
        fastest = pool.submit(probe_time_optimal, G, source, target, mode, tod, dyn)
        safest = pool.submit(probe_safety_optimal, G, source, target, mode, tod, dyn)
        return fastest.result(), safest.result()


def probe_time_optimal(G: nx.MultiDiGraph,
                       source: str,
                       target: str,
                       mode: str = "pedestrian",
                       tod: str = "day",
                       dyn: dict = None,
                       log_prefix: str = "[Probe-Time]") -> Optional[Label]:
    """Probe 1: Bidirectional Dijkstra optimized purely for travel time.

    Part of the Twin-Probe architecture (TSA-NAMOA* v2.0).
    Finds the single fastest route in < 0.1s using NetworkX's
    bidirectional Dijkstra with edge_time_cost as weight.

    Returns a full Label with (g_time, g_safe, path_nodes) so it
    can be used directly as a final route result.
    """
    import time as _time
    t0 = _time.time()

    def time_weight(u, v, edge_data):
        # MultiDiGraph: edge_data is {key: attr_dict} for parallel edges
        if isinstance(edge_data, dict) and any(isinstance(val, dict) for val in edge_data.values()):
            return min(edge_time_cost(ed, mode, tod) for ed in edge_data.values())
        return edge_time_cost(edge_data, mode, tod)

    try:
        length, path = nx.bidirectional_dijkstra(G, source, target, weight=time_weight)
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        print(f"  {log_prefix} No path found {source} -> {target}")
        return None

    # Walk the path to compute both g_time and g_safe
    path_str = [str(n) for n in path]
    path_edges_list = []
    total_time = 0.0
    total_safe = 0.0
    for i in range(len(path_str) - 1):
        u, v = path_str[i], path_str[i + 1]
        # Pick the minimum-time parallel edge (same as Dijkstra chose)
        best_k, best_ed = min(G[u][v].items(), key=lambda item: edge_time_cost(item[1], mode, tod))
        path_edges_list.append((u, v, best_k))
        total_time += edge_time_cost(best_ed, mode, tod)
        total_safe += edge_safe_cost(best_ed, tod, mode) + dynamic_safe_delta(best_ed, mode, dyn or {}, tod=tod)

    elapsed = _time.time() - t0
    print(f"  {log_prefix} Done in {elapsed:.3f}s | Path: {len(path_str)} nodes | "
          f"Time={total_time:.1f}s Safety={total_safe:.2f}")

    return Label(
        node=target,
        g_time=total_time,
        g_safe=total_safe,
        f_time=total_time,
        f_safe=total_safe,
        parent=None,
        path_nodes=path_str,
        path_edges=path_edges_list,
    )


def probe_safety_optimal(G: nx.MultiDiGraph,
                         source: str,
                         target: str,
                         mode: str = "pedestrian",
                         tod: str = "day",
                         dyn: dict = None,
                         log_prefix: str = "[Probe-Safety]") -> Optional[Label]:
    """Probe 2: Bidirectional Dijkstra optimized purely for safety cost.

    Part of the Twin-Probe architecture (TSA-NAMOA* v2.0).
    Finds the single safest route in ~0.3-0.5s using bidirectional
    Dijkstra with (edge_safe_cost + dynamic_safe_delta) as weight.

    No admissible safety heuristic exists (Euclidean distance doesn't
    bound safety cost), so Dijkstra is the correct algorithm here.
    Bidirectional halves the search space for an extra ~2x speedup.

    Returns a full Label with (g_time, g_safe, path_nodes).
    """
    import time as _time
    t0 = _time.time()

    _dyn = dyn or {}

    def safe_weight(u, v, edge_data):
        # MultiDiGraph: edge_data is {key: attr_dict} for parallel edges
        if isinstance(edge_data, dict) and any(isinstance(val, dict) for val in edge_data.values()):
            return min(
                edge_safe_cost(ed, tod, mode) + dynamic_safe_delta(ed, mode, _dyn, tod=tod)
                for ed in edge_data.values()
            )
        return edge_safe_cost(edge_data, tod, mode) + dynamic_safe_delta(edge_data, mode, _dyn, tod=tod)

    try:
        length, path = nx.bidirectional_dijkstra(G, source, target, weight=safe_weight)
    except (nx.NetworkXNoPath, nx.NodeNotFound):
        print(f"  {log_prefix} No path found {source} -> {target}")
        return None

    # Walk the path to compute both g_time and g_safe
    path_str = [str(n) for n in path]
    path_edges_list = []
    total_time = 0.0
    total_safe = 0.0
    for i in range(len(path_str) - 1):
        u, v = path_str[i], path_str[i + 1]
        # Pick the minimum-safety parallel edge (same as Dijkstra chose)
        best_k, best_ed = min(
            G[u][v].items(),
            key=lambda item: edge_safe_cost(item[1], tod, mode) + dynamic_safe_delta(item[1], mode, _dyn, tod=tod)
        )
        path_edges_list.append((u, v, best_k))
        total_time += edge_time_cost(best_ed, mode, tod)
        total_safe += edge_safe_cost(best_ed, tod, mode) + dynamic_safe_delta(best_ed, mode, _dyn, tod=tod)

    elapsed = _time.time() - t0
    print(f"  {log_prefix} Done in {elapsed:.3f}s | Path: {len(path_str)} nodes | "
          f"Time={total_time:.1f}s Safety={total_safe:.2f}")

    return Label(
        node=target,
        g_time=total_time,
        g_safe=total_safe,
        f_time=total_time,
        f_safe=total_safe,
        parent=None,
        path_nodes=path_str,
        path_edges=path_edges_list,
    )


def is_dominated_eps(g_time: float, g_safe: float,
                     cost_set: List[Tuple[float, float]],
                     epsilon: float = 0.0) -> bool:
    """Epsilon-dominance check. With epsilon=0: exact dominance."""
    for (t, s) in cost_set:
        # Epsilon-dominance: (1+eps)*g is dominated by t
        if t <= (1 + epsilon) * g_time and s <= (1 + epsilon) * g_safe:
            if t < g_time or s < g_safe:
                return True
    return False


# ── KNEE-POINT DETECTION ─────────────────────────────────────────────────────
def find_knee_point(pareto_front: List[Label],
                    alpha: float = 0.5) -> Optional[Label]:
    """Find the knee-point: best balanced trade-off on the Pareto front.

    Uses weighted Chebyshev distance from the ideal point.
    alpha: weight on time (1-alpha = weight on safety).
    """
    if not pareto_front:
        return None
    if len(pareto_front) == 1:
        return pareto_front[0]

    times = [l.g_time for l in pareto_front]
    safes = [l.g_safe for l in pareto_front]

    t_min, t_max = min(times), max(times)
    s_min, s_max = min(safes), max(safes)

    t_range = max(t_max - t_min, 1e-9)
    s_range = max(s_max - s_min, 1e-9)

    best_label = None
    best_score = float("inf")

    for label in pareto_front:
        t_norm = (label.g_time - t_min) / t_range
        s_norm = (label.g_safe - s_min) / s_range
        # Chebyshev distance from ideal (0, 0)
        score = max(alpha * t_norm, (1 - alpha) * s_norm)
        if score < best_score:
            best_score = score
            best_label = label

    return best_label


# ── RESULT FORMATTING ─────────────────────────────────────────────────────────
def format_route_result(label: Label, route_type: str, mode: str) -> dict:
    """Format a Label into a readable route result dict."""
    return {
        "route_type":    route_type,
        "mode":          MODE_PROFILES[mode]["label"],
        "travel_time_s": round(label.g_time, 1),
        "travel_time_min": round(label.g_time / 60, 1),
        "safety_cost":   round(label.g_safe, 2),
        "num_edges":     len(label.path_nodes) - 1,
        "path_nodes":    label.path_nodes,
    }


# ── MAIN ROUTER FUNCTION ──────────────────────────────────────────────────────
def find_safe_routes(G: nx.MultiDiGraph,
                     source: str,
                     target: str,
                     mode: str = "pedestrian",
                     tod: str = None,
                     epsilon: float = 0.01,
                     owm_api_key: str = None,
                     pre_dyn: dict = None) -> dict:
    """Main entry point: find 3 route options (Safest, Fastest, Balanced).

    Args:
        G:           Fully-weighted routing graph
        source:      Source node ID
        target:      Target node ID
        mode:        'pedestrian' | 'twowheeler' | 'auto' | 'car'
        tod:         'day' | 'twilight' | 'night' or None (auto-detect from clock)
        epsilon:     Epsilon-dominance tolerance (0.01 = 1%)
        owm_api_key: OpenWeatherMap API key for live weather (optional)
        pre_dyn:     Pre-fetched dynamic factors dict (skips API call if provided).
                     Use for batch evaluation to avoid 600 repeated API calls.
                     Pass {} for static-only (no weather/traffic delta).

    Returns:
        dict with keys: safest, fastest, balanced, pareto_front_size,
                        time_period, weather_desc, traffic_label
    """
    # ── Auto-detect time period ──────────────────────────────────────────────
    if tod is None and _HAS_DYNAMIC:
        time_info = get_time_period()
        tod = time_info["time_period"]
    elif tod is None:
        from datetime import datetime
        h = datetime.now().hour
        tod = "day" if 5 <= h < 17 else ("twilight" if 17 <= h < 20 else "night")

    # ── Dynamic factors: use pre-fetched if provided, else fetch live ────────
    if pre_dyn is not None:
        # Caller provided pre-fetched factors (e.g., evaluation batch mode)
        dyn = pre_dyn
    elif _HAS_DYNAMIC:
        dyn = get_dynamic_factors(
            owm_api_key=owm_api_key or os.environ.get("OWM_API_KEY", ""),
            tomtom_api_key=os.environ.get("TOMTOM_API_KEY", ""),
            verbose=True
        )
    else:
        dyn = {"r_weather": 0.0, "traffic_mult": 1.0,
               "weather_desc": "N/A", "traffic_label": "N/A"}

    # ── Adaptive epsilon: tighter at night for maximum route diversity ────────
    # Night: lighting diverges sharply -> keep more routes (epsilon=0.003)
    # Twilight: moderate (0.005)
    # Day: standard (0.005)
    _TOD_EPSILON = {"night": 0.003, "twilight": 0.005, "day": 0.005}
    eff_epsilon = _TOD_EPSILON.get(tod, epsilon)
    # Caller-specified epsilon overrides default if they passed something
    # tighter than the adaptive default (allows manual fine-tuning)
    if epsilon < eff_epsilon:
        eff_epsilon = epsilon

    print(f"\n[Router] {source} -> {target} | Mode={mode} | Period={tod.upper()}")
    print(f"[Router] Weather: {dyn.get('weather_desc','N/A')} "
          f"(r={dyn.get('r_weather',0)}) | "
          f"Traffic: {dyn.get('traffic_label','N/A')} "
          f"(x{dyn.get('traffic_mult',1.0)})")
    print(f"[Router] Running NAMOA* with epsilon={eff_epsilon}...")

    # ── Build Euclidean heuristic for this query ──────────────────────────────
    h_fn = make_heuristic(G, target, mode)

    pareto, completed, reason = namoa_star(G, source, target, mode=mode, tod=tod,
                        epsilon=eff_epsilon, dyn=dyn,
                        heuristic_fn=h_fn)

    if not pareto:
        return {
            "error": "No path found between source and target",
            "search_completed": completed,
            "search_reason": reason,
        }

    pareto.sort(key=lambda l: (l.g_time, -l.g_safe))

    safest   = min(pareto, key=lambda l: l.g_safe)
    fastest  = min(pareto, key=lambda l: l.g_time)
    # alpha=0.4: 40% time weight, 60% safety weight
    # (was 0.5 equal -- this biases balanced route toward safety)
    balanced = find_knee_point(pareto, alpha=0.4)

    return {
        "safest":            format_route_result(safest, "Safest", mode),
        "fastest":           format_route_result(fastest, "Fastest", mode),
        "balanced":          format_route_result(balanced, "Balanced", mode),
        "pareto_front_size": len(pareto),
        "pareto_front":      [(round(l.g_time,1), round(l.g_safe,2)) for l in pareto],
        "search_completed":  completed,
        "search_reason":     reason,
        "is_partial_front":  not completed,
        # Dynamic factor metadata (for paper logging)
        "time_period":       tod,
        "weather_desc":      dyn.get("weather_desc", "N/A"),
        "weather_r":         dyn.get("r_weather", 0.0),
        "traffic_label":     dyn.get("traffic_label", "N/A"),
        "traffic_mult":      dyn.get("traffic_mult", 1.0),
    }


# ── GRAPH LOADER ──────────────────────────────────────────────────────────────
_DEFAULT_GRAPH_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'bengaluru_routing_graph.graphml')

def load_routing_graph(path: str = None) -> nx.MultiDiGraph:
    """Load the routing graph, normalise types, precompute derived attributes.

    Computes safe_weight_twilight on load (interpolated between day and night)
    so no re-run of risk_engine.py is needed for twilight support.
    """
    if path is None:
        path = _DEFAULT_GRAPH_PATH
    print(f"Loading routing graph from {path}...")
    G = nx.read_graphml(path, node_type=str)
    G = normalize_routing_graph(G)
    print(f"Graph loaded: {G.number_of_nodes():,} nodes, "
          f"{G.number_of_edges():,} edges | "
          f"Periods: day / twilight / night [OK]")
    return G


def normalize_routing_graph(G: nx.Graph) -> nx.MultiDiGraph:
    """Prepare a deserialized graph for routing, including derived time costs."""
    if not isinstance(G, nx.MultiDiGraph):
        G = nx.MultiDiGraph(G)

    max_poi = max(
        (float(d.get("poi_count", 0)) for u, v, k, d in G.edges(keys=True, data=True)),
        default=1.0
    )
    max_poi = max(max_poi, 1.0)
    
    for n, data in G.nodes(data=True):
        if 'x' in data: data['x'] = float(data['x'])
        if 'y' in data: data['y'] = float(data['y'])

    for u, v, k, data in G.edges(keys=True, data=True):
        data["length"]             = float(data.get("length", 1.0))
        data["safe_weight_day"]    = float(data.get("safe_weight_day",   data["length"]))
        data["safe_weight_night"]  = float(data.get("safe_weight_night", data["length"]))
        data["crowd_density_norm"] = float(data.get("poi_count", 0)) / max_poi
        data["r_traffic"]          = float(data.get("r_traffic", 0.3))

        # ── Normalise safe_weight per metre: removes path-length bias
        #    Comparison between paths of different lengths is now fair
        length = max(data["length"], 0.1)
        data["safe_weight_day_norm"]   = data["safe_weight_day"]   / length
        data["safe_weight_night_norm"] = data["safe_weight_night"] / length

        # ── Twilight: load pre-computed safe_weight_twilight directly, or fallback to interpolation
        if "safe_weight_twilight" in data:
            data["safe_weight_twilight"] = float(data["safe_weight_twilight"])
        else:
            w_day   = data["safe_weight_day"]
            w_night = data["safe_weight_night"]
            data["safe_weight_twilight"] = w_day + 0.5 * (w_night - w_day)

        data["safe_weight_twilight_norm"] = data["safe_weight_twilight"] / length

    return G


# ── LIVE CRIME UPDATES (IN-MEMORY KDE) ──────────────────────────────────────
def update_live_crime(G: nx.MultiDiGraph, lat: float, lon: float, severity: float = 1.0):
    """
    Live in-memory graph update for new crime events (Streaming KDE).
    
    Finds nearest edge, runs 2km bounded Dijkstra from both endpoints,
    applies Gaussian decay, updates crime_influence and recalculates
    safe_weights instantly.  This avoids rebuilding the entire graph.

    Bug #8 fix: snaps to nearest *edge* (not node) so that crimes near
    the midpoint of long edges are not missed.
    """
    try:
        import osmnx as ox
    except ImportError:
        print("[Live Crime] Error: osmnx is required for live crime updates.")
        return

    print(f"[Live] Injecting new crime event at ({lat}, {lon}) - Severity: {severity}")
    start_time = time.time()
    
    # 1. Find max crime for normalization (to maintain relative risk)
    max_crime = max(
        (float(d.get("crime_influence", 0.0)) for u, v, k, d in G.edges(keys=True, data=True)),
        default=1.0
    )
    max_crime = max(max_crime, 1.0)
    
    # 2. Find nearest edge and use both endpoints as Dijkstra seeds
    #    (Bug #8 fix: nearest_edges instead of nearest_nodes)
    try:
        u_near, v_near, _key = ox.distance.nearest_edges(G, X=lon, Y=lat)
        seed_nodes = list({str(u_near), str(v_near)})
    except Exception:
        # Fallback to nearest node if edge lookup fails
        nearest_node = str(ox.distance.nearest_nodes(G, X=lon, Y=lat))
        seed_nodes = [nearest_node]

    seed_nodes = [n for n in seed_nodes if n in G]
    if not seed_nodes:
        print("[Live] Error: No valid seed nodes found in graph.")
        return
        
    # 3. Bounded Dijkstra (2000m) from each seed node, merge distances
    lengths = {}
    for seed in seed_nodes:
        subgraph = nx.ego_graph(G, seed, radius=2000, distance='length')
        seed_lengths = nx.single_source_dijkstra_path_length(subgraph, seed, weight='length')
        for node, dist in seed_lengths.items():
            # Keep the shorter distance if reachable from both endpoints
            if node not in lengths or dist < lengths[node]:
                lengths[node] = dist

    
    SIGMA = 500.0
    W_CRIME = WEIGHT_PROFILES["pedestrian"]["crime"]  # 0.28, matches Table 2 & risk_engine.py
    PENALTY_MULTIPLIER = 4.0 # Matches risk_engine.py
    
    edges_updated = 0
    max_delta = 0.0
    
    # 4. Apply Gaussian decay and update edge attributes
    for node, dist in lengths.items():
        influence = severity * math.exp(-(dist**2) / (2 * SIGMA**2))
        
        # Optimization: prune negligible influence
        if influence < 0.01:
            continue
            
        for u, v, k, data in G.out_edges(node, keys=True, data=True):
            old_infl = float(data.get("crime_influence", 0.0))
            new_infl = old_infl + influence
            data["crime_influence"] = new_infl
            
            # If the new influence exceeds max_crime, it safely caps at 1.0 
            r_crime = math.log1p(new_infl) / math.log1p(max_crime)
            r_crime = min(1.0, max(0.0, r_crime))
            
            old_r_crime = float(data.get("r_crime_normalized", 0.0))
            delta_r_crime = r_crime - old_r_crime
            
            if delta_r_crime > 0:
                data["r_crime_normalized"] = r_crime
                
                # Update absolute safe weights linearly
                length = float(data.get("length", 1.0))
                delta_weight = length * W_CRIME * delta_r_crime * PENALTY_MULTIPLIER
                
                data["safe_weight_day"] = float(data.get("safe_weight_day", length)) + delta_weight
                data["safe_weight_night"] = float(data.get("safe_weight_night", length)) + delta_weight
                
                # Re-interpolate twilight
                w_day = data["safe_weight_day"]
                w_night = data["safe_weight_night"]
                data["safe_weight_twilight"] = w_day + 0.5 * (w_night - w_day)
                
                edges_updated += 1
                max_delta = max(max_delta, delta_weight)
                
    elapsed = (time.time() - start_time) * 1000
    print("[Live] Updated {} edges in {:.1f}ms. Max weight shift: +{:.2f}".format(
          edges_updated, elapsed, max_delta))

    # Persist to event store so nightly rebuild includes this crime with
    # correct 69-day temporal decay (never blocks routing on failure).
    try:
        import sys as _sys, os as _os
        _scripts = _os.path.join(_os.path.dirname(__file__), '..', 'scripts')
        if _scripts not in _sys.path:
            _sys.path.insert(0, _scripts)
        from crime_event_store import append_event
        from datetime import datetime as _dt, timezone as _tz
        append_event(lat=lat, lon=lon, severity=severity, source="live",
                     date_str=_dt.now(_tz.utc).date().isoformat())
    except Exception as _e:
        print("[Live] Warning: could not persist to event store: {}".format(_e))

