r"""Compare native routing algorithms and probe scheduling on fixed Bengaluru queries.

In an x64 MSVC developer shell from the repository root:
    mkdir build\native-routing
    cl /std:c++17 /O2 /fp:precise /EHsc /LD scripts_trisp\native_routing.cpp /Fo:build\native-routing\native_routing.obj /Fe:build\native-routing\native_routing.dll
    python scripts_trisp/benchmark_native_routing.py --library build/native-routing/native_routing.dll

The input pickle is the trusted local cache built by this project.
"""
from __future__ import annotations

import argparse
from contextlib import redirect_stdout
import ctypes as ct
from dataclasses import dataclass, field
from functools import reduce
import hashlib
import json
import math
import os
from operator import add
from pathlib import Path
import pickle
import platform
from random import Random
from statistics import mean, median
import sys
from time import perf_counter
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / name) for name in ("src", "scripts")]

import router
import tsa_routing
from pareto_saturation import ProbeSpreadEMA, _TOD_EPSILON_BASE


PERIODS = ("day", "twilight", "night")
FACTORS = ("crime", "light", "traffic", "weather", "crowd")
B3_WEIGHT_TOTAL = {"pedestrian": 0.74, "twowheeler": 0.77, "auto": 0.75, "car": 0.75}
TIME_LIMIT = 15.0
LABEL_LIMIT = 500_000
NATIVE = {
    "b2_native": (False, False),
    "b3_native_serial": (True, False),
    "b3_native_parallel": (True, True),
    "trisp_native_serial": (True, False),
    "trisp_native_parallel": (True, True),
}
INDEX = ct.c_int32
INDEX_PTR = ct.POINTER(INDEX)
DOUBLE_PTR = ct.POINTER(ct.c_double)
REASONS = ("completed", "timeout", "label_budget")


class GraphView(ct.Structure):
    _fields_ = [
        ("size", INDEX), ("out_offsets", INDEX_PTR), ("in_offsets", INDEX_PTR),
        ("in_edges", INDEX_PTR), ("source", INDEX_PTR), ("target", INDEX_PTR),
        ("lat", DOUBLE_PTR), ("lon", DOUBLE_PTR), ("time", DOUBLE_PTR), ("safe", DOUBLE_PTR),
    ]


class PackedGraph:
    def __init__(self, graph):
        self.nodes = list(graph)
        self.index = {node: i for i, node in enumerate(self.nodes)}
        self.edges = list(graph.edges(keys=True))
        self.edge_data = [graph.edges[edge] for edge in self.edges]
        edge_index = {edge: i for i, edge in enumerate(self.edges)}
        out_counts = np.fromiter((graph.out_degree[n] for n in self.nodes), dtype=np.int32)
        in_counts = np.fromiter((graph.in_degree[n] for n in self.nodes), dtype=np.int32)
        self.out_offsets = np.concatenate((np.zeros(1, dtype=np.int32), out_counts.cumsum(dtype=np.int32)))
        self.in_offsets = np.concatenate((np.zeros(1, dtype=np.int32), in_counts.cumsum(dtype=np.int32)))
        self.in_edges = np.fromiter(
            (edge_index[src, dst, key] for dst in self.nodes for src, _, key in graph.in_edges(dst, keys=True)),
            dtype=np.int32, count=len(self.edges),
        )
        self.source = np.fromiter((self.index[u] for u, _, _ in self.edges), dtype=np.int32)
        self.target = np.fromiter((self.index[v] for _, v, _ in self.edges), dtype=np.int32)
        self.lat = np.fromiter((graph.nodes[n]["y"] for n in self.nodes), dtype=np.float64)
        self.lon = np.fromiter((graph.nodes[n]["x"] for n in self.nodes), dtype=np.float64)

    def costs(self, mode, period, dynamic):
        started = perf_counter()
        times = np.fromiter(
            (router.edge_time_cost(d, mode, period) for d in self.edge_data),
            dtype=np.float64, count=len(self.edges),
        )
        base8 = np.fromiter(
            (router.edge_safe_cost(d, period, mode) for d in self.edge_data),
            dtype=np.float64, count=len(self.edges),
        )
        # This is the uniform-penalty B3-A scoring rule from the factorial runner.
        weights = [router.WEIGHT_PROFILES[mode][factor] / B3_WEIGHT_TOTAL[mode] for factor in FACTORS]
        risk_fields = ("r_crime_normalized", f"r_light_{period}", "r_traffic", "r_weather", f"r_crowd_{period}")
        defaults = (0.0, 0.0, 0.3, 0.0, 0.0)
        factors = tuple(zip(weights, risk_fields, defaults))
        base5 = np.fromiter(
            (float(d["length"]) * (1.0 + 4.0 * reduce(add, (
                w * float(d.get(key, default)) for w, key, default in factors
            ))) for d in self.edge_data),
            dtype=np.float64, count=len(self.edges),
        )
        delta = np.fromiter(
            (router.dynamic_safe_delta(d, mode, dynamic, period) for d in self.edge_data),
            dtype=np.float64, count=len(self.edges),
        )
        safe8, safe5 = base8 + delta, base5 + delta
        costs = {"b2": (times, safe8), "trisp": (times, safe8), "b3": (times, safe5)}
        if any(not np.isfinite(a).all() or np.any(a < 0) for a in (times, safe8, safe5)):
            raise ValueError("Dijkstra and NAMOA* require finite, nonnegative edge costs")
        views = {
            key: GraphView(
                len(self.nodes), self.out_offsets.ctypes.data_as(INDEX_PTR),
                self.in_offsets.ctypes.data_as(INDEX_PTR), self.in_edges.ctypes.data_as(INDEX_PTR),
                self.source.ctypes.data_as(INDEX_PTR), self.target.ctypes.data_as(INDEX_PTR),
                self.lat.ctypes.data_as(DOUBLE_PTR), self.lon.ctypes.data_as(DOUBLE_PTR),
                time.ctypes.data_as(DOUBLE_PTR), safe.ctypes.data_as(DOUBLE_PTR),
            )
            for key, (time, safe) in costs.items()
        }
        for key, view in views.items():
            view.edge_cost_buffers = costs[key]
        return views, (base8, base5), perf_counter() - started


class Native:
    def __init__(self, library, graph):
        self.graph = graph
        self.dll = ct.CDLL(str(library.resolve()))
        view_ptr = ct.POINTER(GraphView)
        descriptors = (
            ("routing_probes", (view_ptr, INDEX, INDEX, ct.c_int), ct.c_void_p),
            ("routing_namoa", (view_ptr, INDEX, INDEX, ct.c_double, ct.c_double, INDEX, ct.c_double), ct.c_void_p),
            ("routing_count", (ct.c_void_p,), INDEX),
            ("routing_status", (ct.c_void_p,), ct.c_int),
            ("routing_route", (ct.c_void_p, INDEX, DOUBLE_PTR, DOUBLE_PTR, ct.POINTER(INDEX_PTR)), INDEX),
            ("routing_free", (ct.c_void_p,), None),
        )
        for name, args, result in descriptors:
            function = getattr(self.dll, name)
            function.argtypes = args
            function.restype = result

    def result(self, handle, source, target):
        if not handle:
            raise RuntimeError("Native search failed")
        try:
            routes = []
            for i in range(self.dll.routing_count(handle)):
                time, safety, edges = ct.c_double(), ct.c_double(), INDEX_PTR()
                count = self.dll.routing_route(handle, i, ct.byref(time), ct.byref(safety), ct.byref(edges))
                path = [self.graph.edges[edges[j]] for j in range(count)]
                routes.append(router.Label(
                    target, time.value, safety.value, time.value, safety.value,
                    path_nodes=[source, *(v for _, v, _ in path)], path_edges=path,
                ))
            reason = REASONS[self.dll.routing_status(handle)]
            return routes, reason == "completed", reason
        finally:
            self.dll.routing_free(handle)

    def probes(self, view, source, target, parallel):
        handle = self.dll.routing_probes(
            ct.byref(view), self.graph.index[source], self.graph.index[target], parallel
        )
        routes, _, _ = self.result(handle, source, target)
        return tuple(routes) if routes else (None, None)

    def namoa(self, view, source, target, epsilon, mode):
        handle = self.dll.routing_namoa(
            ct.byref(view), self.graph.index[source], self.graph.index[target], epsilon,
            router.MODE_PROFILES[mode]["speed"], LABEL_LIMIT, TIME_LIMIT,
        )
        return self.result(handle, source, target)


@dataclass
class Run:
    latency_s: float = 0.0
    probe_s: float | None = None
    namoa_s: float | None = None
    short_circuited: bool = False
    sigma: float | None = None
    completed: bool = False
    reason: str = "unroutable"
    candidate_count: int = 0
    probes: tuple = field(default_factory=tuple)
    front: tuple = field(default_factory=tuple)
    selected: object = None


def run_query(graph, row, twin_probes, dynamic, native=None, view=None, parallel=False):
    source, target = str(row["src_node"]), str(row["tgt_node"])
    mode, tod = row["mode"], row["tod"]
    run = Run()

    def probes(_, src, tgt, **kwargs):
        start = perf_counter()
        if native is not None:
            results = native.probes(view, src, tgt, parallel)
        else:
            results = (
                router.probe_time_optimal(graph, src, tgt, **kwargs),
                router.probe_safety_optimal(graph, src, tgt, **kwargs),
            )
        run.probe_s = perf_counter() - start
        run.probes = results
        return results

    def namoa(_, src, tgt, *, epsilon, **kwargs):
        start = perf_counter()
        if native is not None:
            result = native.namoa(view, src, tgt, epsilon, mode)
        else:
            result = router.namoa_star(graph, src, tgt, epsilon=epsilon, **kwargs)
        run.namoa_s = perf_counter() - start
        run.front = tuple(result[0])
        return result

    if twin_probes:
        # Same saturation, adaptive epsilon, early exit and route selection for both implementations.
        ema = ProbeSpreadEMA()
        with patch.object(tsa_routing, "run_twin_probes", probes), patch.object(tsa_routing, "namoa_star", namoa):
            start = perf_counter()
            result = tsa_routing.run_tsa(
                graph, graph, mode, tod, dynamic, source, target, ema_instance=ema, time_limit_s=TIME_LIMIT,
            )
            run.latency_s = perf_counter() - start
        if result:
            (run.selected, run.short_circuited, run.sigma, run.candidate_count,
             run.completed, run.reason) = result
    else:
        start = perf_counter()
        front, run.completed, run.reason = namoa(
            graph, source, target, mode=mode, tod=tod, epsilon=_TOD_EPSILON_BASE[tod],
            heuristic_fn=router.make_heuristic(graph, target, mode), dyn=dynamic,
            max_labels=LABEL_LIMIT, time_limit_s=TIME_LIMIT,
        )
        run.selected = min(front, key=lambda label: label.g_safe, default=None)
        run.latency_s = perf_counter() - start
        run.candidate_count = len(front)
    return run


def route_record(route):
    if route is None:
        return None
    # Exact directed multiedge identity, including the keys of parallel edges.
    digest = hashlib.sha256(json.dumps(route.path_edges, separators=(",", ":")).encode()).hexdigest()
    return {"time_s": route.g_time, "safety_cost": route.g_safe, "path_sha256": digest}


def result_record(run):
    return {
        "latency_s": run.latency_s, "probe_s": run.probe_s, "namoa_s": run.namoa_s,
        "short_circuited": run.short_circuited, "sigma": run.sigma,
        "completed": run.completed, "reason": run.reason, "candidate_count": run.candidate_count,
        "probes": [route_record(p) for p in run.probes],
        "front": [route_record(p) for p in run.front],
        "selected": route_record(run.selected),
    }


def same_outcome(left, right):
    if any(left[k] != right[k] for k in ("short_circuited", "sigma", "completed", "reason", "candidate_count")):
        return False

    def same_route(a, b):
        if a is None or b is None:
            return a is b
        return a["path_sha256"] == b["path_sha256"] and all(
            math.isclose(a[k], b[k], rel_tol=1e-12, abs_tol=1e-8) for k in ("time_s", "safety_cost")
        )

    return (
        same_route(left["selected"], right["selected"])
        and len(left["front"]) == len(right["front"])
        and all(same_route(a, b) for a, b in zip(left["front"], right["front"]))
        and len(left["probes"]) == len(right["probes"])
        and all(same_route(a, b) for a, b in zip(left["probes"], right["probes"]))
    )


def query_groups(od_file, graph, count, smoke):
    rows = json.loads(od_file.read_text(encoding="utf-8"))
    for mode in router.MODE_PROFILES:
        for period in PERIODS:
            candidates = sorted(
                (r for r in rows if r["mode"] == mode and r["tod"] == period
                 and r["src_node"] in graph and r["tgt_node"] in graph),
                key=lambda r: (r["dist_m"], r["src_node"], r["tgt_node"]),
            )
            if len(candidates) < count:
                raise ValueError(f"Only {len(candidates)} queries for {mode}/{period}")
            yield mode, period, [candidates[(2 * i + 1) * len(candidates) // (2 * count)]
                                 for i in range(count)]
            if smoke:
                return


def run_group(graph, packed, native, mode, period, query_rows, repeats, rng, sink, dynamic, native_only):
    views, (base8, base5), preparation_s = packed.costs(mode, period, dynamic)
    records = [{"query": row, "native": {}, "python": {}} for row in query_rows]
    for record in records:
        row = record["query"]
        order = list(NATIVE)
        trials = {name: [] for name in order}
        expected = {}
        for trial in range(-1, repeats):
            rng.shuffle(order)
            for name in order:
                algorithm = name.split("_")[0]
                twin, parallel = NATIVE[name]
                with redirect_stdout(sink):
                    run = run_query(graph, row, twin, dynamic, native, views[algorithm], parallel)
                if trial < 0:
                    expected[name] = result_record(run)
                else:
                    if not same_outcome(expected[name], result_record(run)):
                        raise RuntimeError(f"Native result varies across repeated calls to {name}: {row}")
                    trials[name].append({k: getattr(run, k) for k in ("latency_s", "probe_s", "namoa_s")})
        record["native"] = {k: {"outcome": expected[k], "trials": v} for k, v in trials.items()}

    if native_only:
        return records, preparation_s

    for algorithm in ("b2", "trisp", "b3"):
        if algorithm == "b3":
            # Use the original Python search and its usual edge cost lookup with the B3 weights.
            key = f"safe_weight_{mode}_{period}"
            for data, cost in zip(packed.edge_data, base5):
                data[key] = float(cost)
        try:
            for record in records:
                with redirect_stdout(sink):
                    record["python"][algorithm] = result_record(
                        run_query(graph, record["query"], algorithm != "b2", dynamic)
                    )
        finally:
            if algorithm == "b3":
                for data, cost in zip(packed.edge_data, base8):
                    data[key] = float(cost)
    return records, preparation_s


def summarize(records):
    algorithms = {"b2": "b2_native", "b3": "b3_native_serial", "trisp": "trisp_native_serial"}
    python_methods = {k: name for k, name in algorithms.items() if all(k in r["python"] for r in records)}
    matched = [
        r for r in records if all(r["native"][name]["outcome"]["completed"]
                                 and r["native"][name]["outcome"]["selected"] is not None for name in NATIVE)
    ]

    def query_time(row, name, stage="latency_s"):
        return median(t[stage] for t in row["native"][name]["trials"])

    timing = {}
    for name in NATIVE:
        timing[name] = {}
        for stage in ("latency_s", "probe_s", "namoa_s"):
            query_medians = [
                query_time(r, name, stage)
                for r in matched if r["native"][name]["trials"][0][stage] is not None
            ]
            if query_medians:
                timing[name][stage] = {"n": len(query_medians), "mean": mean(query_medians),
                                       "median": median(query_medians)}
    parity = {
        k: [i for i, r in enumerate(records) if not same_outcome(
            r["python"][k], r["native"][name]["outcome"]
        )]
        for k, name in python_methods.items()
    }
    scheduling = {
        k: [i for i, r in enumerate(records) if not same_outcome(
            r["native"][k + "_native_serial"]["outcome"], r["native"][k + "_native_parallel"]["outcome"]
        )]
        for k in ("b3", "trisp")
    }
    by_period = {}
    for period in PERIODS:
        subset = [r for r in matched if r["query"]["tod"] == period]
        if subset:
            by_period[period] = {name: mean(query_time(r, name) for r in subset) for name in NATIVE}

    paired = {}
    for algorithm in ("b3", "trisp"):
        serial, parallel = (f"{algorithm}_native_{mode}" for mode in ("serial", "parallel"))
        paired[algorithm] = {
            "short_circuited": sum(r["native"][serial]["outcome"]["short_circuited"] for r in matched),
            "probe_parallel_wins": sum(query_time(r, parallel, "probe_s") < query_time(r, serial, "probe_s")
                                       for r in matched),
            "total_parallel_wins": sum(query_time(r, parallel) < query_time(r, serial) for r in matched),
        }
    python_timing = {}
    for algorithm, name in python_methods.items():
        paired_rows = [r for r in matched if same_outcome(r["python"][algorithm], r["native"][name]["outcome"])]
        if paired_rows:
            python_timing[algorithm] = {
                "n": len(paired_rows),
                "python_mean": mean(r["python"][algorithm]["latency_s"] for r in paired_rows),
                "native_serial_mean": mean(query_time(r, name) for r in paired_rows),
            }
    return {
        "native_matched": len(matched), "native_timing_s": timing, "native_mean_by_period_s": by_period,
        "native_paired_scheduling": paired, "python_to_native_serial_s": python_timing,
        "python_parity_mismatches": parity, "native_scheduling_mismatches": scheduling,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--graph", type=Path, default=ROOT / "data/bengaluru_routing_graph.pkl")
    parser.add_argument("--od-pairs", type=Path, default=ROOT / "data/eval_od_pairs.json")
    parser.add_argument("--output", type=Path, default=ROOT / "data_trisp/native_routing_benchmark.json")
    parser.add_argument("--per-stratum", type=int, default=2)
    parser.add_argument("--repeats", type=int, default=7)
    parser.add_argument("--smoke", action="store_true", help="Use only the first mode/period")
    parser.add_argument("--traffic-snapshot", type=Path, help="Read a frozen TomTom flow response summary")
    parser.add_argument("--native-only", action="store_true", help="Run native scheduling and baseline comparisons")
    args = parser.parse_args()
    if args.per_stratum < 1 or args.repeats < 1:
        parser.error("--per-stratum and --repeats must be positive")
    dynamic = {"traffic_mult": 1.0, "r_weather": 0.0}
    snapshot = None
    if args.traffic_snapshot:
        flow = json.loads(args.traffic_snapshot.read_text(encoding="utf-8"))
        if flow.get("source") != "live_tomtom" or not flow.get("captured_at"):
            parser.error("Traffic snapshot must contain a live TomTom source and capture time")
        multiplier = float(flow["traffic_mult"])
        if not 1.0 <= multiplier <= 2.0:
            parser.error("TomTom multiplier must be between 1.0 and 2.0")
        dynamic["traffic_mult"] = multiplier
        snapshot = {k: flow[k] for k in (
            "source", "captured_at", "traffic_mult", "traffic_label", "current_speed",
            "free_flow_speed", "confidence", "lat", "lon",
        ) if k in flow}
    start = perf_counter()
    print(f"Loading {args.graph}...", flush=True)
    with args.graph.open("rb") as source:
        graph = router.normalize_routing_graph(pickle.load(source))
    print(f"Packing {graph.number_of_nodes():,} nodes and {graph.number_of_edges():,} directed edges.", flush=True)
    packed = PackedGraph(graph)
    report = {
        "graph": str(args.graph), "nodes": len(packed.nodes), "edges": len(packed.edges),
        "od_pairs": str(args.od_pairs), "python": sys.version, "platform": platform.platform(),
        "logical_cpus": os.cpu_count(), "processor": platform.processor(),
        "gil_enabled": getattr(sys, "_is_gil_enabled", lambda: True)(),
        "load_and_pack_s": perf_counter() - start, "edge_cost_prep_s": {},
        "traffic_snapshot": snapshot,
        "configuration": {
            "warmup_trials": 1, "native_timed_trials": args.repeats, "python_timed_trials": int(not args.native_only),
            "queries_per_mode_period": args.per_stratum, "smoke": args.smoke,
            "traffic_mult": dynamic["traffic_mult"], "weather": dynamic["r_weather"],
            "fresh_ema_per_trial": True, "namoa_time_limit_s": TIME_LIMIT,
            "label_limit": LABEL_LIMIT, "b3_scoring": "factorial B3-A, 5 factors, uniform penalty 4.0",
            "selection": "distance mid-quantiles by mode and period among pairs with both endpoints present",
        },
        "queries": [],
    }
    native = Native(args.library, packed)
    rng = Random(20261001)
    with open(os.devnull, "w") as sink:
        for mode, period, queries in query_groups(args.od_pairs, graph, args.per_stratum, args.smoke):
            print(f"Running {mode}/{period} ({len(queries)} queries)...", flush=True)
            records, preparation_s = run_group(
                graph, packed, native, mode, period, queries, args.repeats, rng, sink, dynamic, args.native_only,
            )
            report["queries"].extend(records)
            report["edge_cost_prep_s"][f"{mode}/{period}"] = preparation_s
            by_group = summarize(records)
            print(f"  Python parity mismatches: {by_group['python_parity_mismatches']}; "
                  f"native scheduling mismatches: {by_group['native_scheduling_mismatches']}", flush=True)
    report["summary"] = summarize(report["queries"])
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(json.dumps(report["summary"], indent=2), flush=True)
    print(f"Saved {args.output}", flush=True)


if __name__ == "__main__":
    main()
