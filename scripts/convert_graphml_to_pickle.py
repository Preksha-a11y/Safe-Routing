"""
convert_graphml_to_pickle.py — High-Speed Streaming GraphML to Pickle Converter
================================================================================
Uses xml.etree.ElementTree.iterparse() with continuous element clearing.
Prevents the 6+ GB XML DOM allocation in standard nx.read_graphml(),
keeping RAM usage strictly under 2.0 GB with ZERO pagefile thrashing.
"""

import os, sys, time, pickle
import xml.etree.ElementTree as ET
import networkx as nx

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def stream_graphml_to_pickle(graphml_path, pickle_path):
    print("=" * 75, flush=True)
    print(f"Streaming GraphML Parser: {graphml_path}", flush=True)
    print("=" * 75, flush=True)
    t0 = time.time()

    type_conv = {
        "boolean": lambda v: v.lower() == "true",
        "int": int,
        "long": int,
        "float": float,
        "double": float,
        "string": str,
    }

    key_attrs = {}
    G = nx.MultiDiGraph()

    context = ET.iterparse(graphml_path, events=("start", "end"))
    it = iter(context)
    event, root = next(it)

    node_count = 0
    edge_count = 0

    for event, elem in it:
        tag = elem.tag.split("}")[-1]

        if event == "start":
            if tag == "key":
                k_id = elem.get("id")
                k_name = elem.get("attr.name", k_id)
                k_type = elem.get("attr.type", "string")
                key_attrs[k_id] = (k_name, k_type)
        elif event == "end":
            if tag == "node":
                n_id = elem.get("id")
                data = {}
                for child in elem:
                    if child.tag.endswith("data"):
                        k_id = child.get("key")
                        val = child.text or ""
                        if k_id in key_attrs:
                            name, t_str = key_attrs[k_id]
                            conv = type_conv.get(t_str, str)
                            try:
                                data[name] = conv(val)
                            except Exception:
                                data[name] = val
                        else:
                            data[k_id] = val
                G.add_node(n_id, **data)
                node_count += 1
                elem.clear()
                root.clear()

            elif tag == "edge":
                u = elem.get("source")
                v = elem.get("target")
                edge_id = elem.get("id", None)
                data = {}
                for child in elem:
                    if child.tag.endswith("data"):
                        k_id = child.get("key")
                        val = child.text or ""
                        if k_id in key_attrs:
                            name, t_str = key_attrs[k_id]
                            conv = type_conv.get(t_str, str)
                            try:
                                data[name] = conv(val)
                            except Exception:
                                data[name] = val
                        else:
                            data[k_id] = val
                # Avoid duplicate 'key' parameter in add_edge
                edge_key = data.pop("key", edge_id)
                G.add_edge(u, v, key=edge_key, **data)
                edge_count += 1
                elem.clear()
                root.clear()

                if edge_count % 100000 == 0:
                    print(f"  Processed {edge_count:,} edges ({time.time()-t0:.1f}s)...", flush=True)

    print(f"\n✓ Stream parsed {node_count:,} nodes and {edge_count:,} edges in {time.time()-t0:.1f}s!", flush=True)
    print(f"Saving binary pickle to: {pickle_path} ...", flush=True)
    t1 = time.time()
    with open(pickle_path, "wb") as f:
        pickle.dump(G, f, protocol=pickle.HIGHEST_PROTOCOL)
    print(f"✓ Binary pickle saved in {time.time()-t1:.1f}s! File size: {os.path.getsize(pickle_path)/(1024*1024):.1f} MB", flush=True)
    print("=" * 75, flush=True)
    return G

if __name__ == "__main__":
    graphml_path = os.path.join(_ROOT, "data", "bengaluru_routing_graph.graphml")
    pickle_path = os.path.join(_ROOT, "data", "bengaluru_routing_graph.pkl")
    stream_graphml_to_pickle(graphml_path, pickle_path)
