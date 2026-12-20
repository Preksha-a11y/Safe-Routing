#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <future>
#include <limits>
#include <queue>
#include <tuple>
#include <vector>

#ifdef _WIN32
#define EXPORT extern "C" __declspec(dllexport)
#else
#define EXPORT extern "C"
#endif

namespace {
using Index = std::int32_t;
using Clock = std::chrono::steady_clock;
constexpr Index none = -1;

// The Python runner owns these buffers and keeps them alive until both probes join.
struct Graph {
    Index size;
    const Index* out_offsets;
    const Index* in_offsets;
    const Index* in_edges;
    const Index* from;
    const Index* to;
    const double* lat;
    const double* lon;
    const double* time;
    const double* safe;
};

struct Cost {
    double time = 0;
    double safe = 0;
};

struct Route {
    Cost cost;
    std::vector<Index> edges;
};

enum Status { complete, timeout, label_budget };
struct Result {
    std::vector<Route> routes;
    Status status = complete;
};

Route shortest(const Graph& g, Index source, Index target, bool safety) {
    if (source == target) return {};
    const double* weight = safety ? g.safe : g.time;
    using Entry = std::tuple<double, std::uint64_t, Index>;
    struct Direction {
        std::priority_queue<Entry, std::vector<Entry>, std::greater<Entry>> queue;
        std::vector<double> seen;
        std::vector<Index> edge;
        std::vector<bool> settled;

        Direction(Index size, Index start, std::uint64_t order)
            : seen(size, std::numeric_limits<double>::infinity()), edge(size, none), settled(size) {
            seen[start] = 0;
            queue.emplace(0, order, start);
        }
    };
    Direction side[] = {{g.size, source, 0}, {g.size, target, 1}};
    std::uint64_t order = 2;
    double best = std::numeric_limits<double>::infinity();
    Route route;
    int direction = 1;
    while (!side[0].queue.empty() && !side[1].queue.empty()) {
        direction = 1 - direction;
        auto& step = side[direction];
        auto& other = side[1 - direction];
        auto [distance, sequence, node] = step.queue.top();
        step.queue.pop();
        if (step.settled[node]) continue;
        step.settled[node] = true;
        if (other.settled[node]) break;

        const bool reverse = direction == 1;
        const Index* offsets = reverse ? g.in_offsets : g.out_offsets;
        const auto edge_at = [&](Index i) { return reverse ? g.in_edges[i] : i; };
        const auto neighbor_at = [&](Index e) { return reverse ? g.from[e] : g.to[e]; };
        for (Index i = offsets[node]; i < offsets[node + 1];) {
            // Match NetworkX: visit each neighbor once and keep its first cheapest parallel edge.
            Index edge = edge_at(i++);
            Index neighbor = neighbor_at(edge);
            while (i < offsets[node + 1] && neighbor_at(edge_at(i)) == neighbor) {
                Index parallel_edge = edge_at(i++);
                if (weight[parallel_edge] < weight[edge]) edge = parallel_edge;
            }
            double candidate = distance + weight[edge];
            if (step.settled[neighbor] || candidate >= step.seen[neighbor]) continue;
            step.seen[neighbor] = candidate;
            step.edge[neighbor] = edge;
            step.queue.emplace(candidate, order++, neighbor);
            double joined = side[0].seen[neighbor] + side[1].seen[neighbor];
            if (joined >= best) continue;
            best = joined;
            route.edges.clear();
            for (Index e = side[0].edge[neighbor]; e != none; e = side[0].edge[g.from[e]]) {
                route.edges.push_back(e);
            }
            std::reverse(route.edges.begin(), route.edges.end());
            for (Index e = side[1].edge[neighbor]; e != none; e = side[1].edge[g.to[e]]) {
                route.edges.push_back(e);
            }
        }
    }
    for (Index e : route.edges) {
        route.cost.time += g.time[e];
        route.cost.safe += g.safe[e];
    }
    return route;
}

struct Label {
    Index node;
    Cost cost;
    double priority;
    Index parent;
    Index edge;
};

bool earlier(const Label& a, const Label& b) {
    if (a.priority != b.priority) return a.priority < b.priority;
    return a.cost.time < b.cost.time;
}

// Preserve heapq's ordering for exactly tied labels. Their visitation order can
// affect epsilon pruning, as well as which equal-cost path is returned.
class LabelHeap {
    const std::vector<Label>& labels;
    std::vector<Index> heap;

    bool before(Index a, Index b) const { return earlier(labels[a], labels[b]); }

    void move_up(std::size_t pos) {
        Index item = heap[pos];
        while (pos > 0) {
            auto parent = (pos - 1) / 2;
            if (!before(item, heap[parent])) break;
            heap[pos] = heap[parent];
            pos = parent;
        }
        heap[pos] = item;
    }

public:
    explicit LabelHeap(const std::vector<Label>& items) : labels(items) {}
    bool empty() const { return heap.empty(); }

    void push(Index item) {
        heap.push_back(item);
        move_up(heap.size() - 1);
    }

    Index pop() {
        Index first = heap.front();
        Index last = heap.back();
        heap.pop_back();
        if (heap.empty()) return first;
        std::size_t pos = 0;
        for (std::size_t child = 1; child < heap.size(); child = 2 * pos + 1) {
            if (child + 1 < heap.size() && !before(heap[child], heap[child + 1])) ++child;
            heap[pos] = heap[child];
            pos = child;
        }
        heap[pos] = last;
        move_up(pos);
        return first;
    }
};

bool dominates(Cost old, Cost next, double factor) {
    return old.time <= factor * next.time && old.safe <= factor * next.safe &&
           (old.time < next.time || old.safe < next.safe);
}

Result search(const Graph& g, Index source, Index target, double epsilon,
              double speed, Index max_labels, double seconds) {
    auto start = Clock::now();
    constexpr double radians_per_degree = 3.14159265358979323846 / 180.0;
    const auto heuristic = [&](Index node) {
        double dlat = (g.lat[target] - g.lat[node]) * 111000.0;
        double dlon = (g.lon[target] - g.lon[node]) * 111000.0 *
                      std::cos((g.lat[target] + g.lat[node]) / 2 * radians_per_degree);
        return std::sqrt(dlat * dlat + dlon * dlon) / std::max(speed, 0.1);
    };
    std::vector<Label> labels = {{source, {}, heuristic(source), none, none}};
    LabelHeap open(labels);
    open.push(0);
    std::vector<std::vector<Cost>> costs(g.size);
    costs[source].emplace_back();
    std::vector<Index> front;
    const double factor = 1 + epsilon;
    const auto is_dominated = [factor](const std::vector<Cost>& known, Cost trial) {
        return std::any_of(known.begin(), known.end(), [&](Cost old) {
            return dominates(old, trial, factor);
        });
    };
    const auto front_dominates = [&](Cost trial) {
        return std::any_of(front.begin(), front.end(), [&](Index i) {
            return dominates(labels[i].cost, trial, factor);
        });
    };

    Result result;
    Index expanded = 0;
    while (!open.empty()) {
        if (std::chrono::duration<double>(Clock::now() - start).count() > seconds) {
            result.status = timeout;
            break;
        }
        if (expanded >= max_labels) {
            result.status = label_budget;
            break;
        }
        Index index = open.pop();
        Label label = labels[index];
        ++expanded;
        if (is_dominated(costs[label.node], label.cost)) continue;
        if (label.node == target) {
            if (!front_dominates(label.cost)) {
                front.erase(std::remove_if(front.begin(), front.end(), [&](Index i) {
                    return dominates(label.cost, labels[i].cost, 1);
                }), front.end());
                front.push_back(index);
            }
            continue;
        }
        for (Index edge = g.out_offsets[label.node]; edge < g.out_offsets[label.node + 1]; ++edge) {
            Index neighbor = g.to[edge];
            Cost next{label.cost.time + g.time[edge], label.cost.safe + g.safe[edge]};
            auto& known = costs[neighbor];
            if (is_dominated(known, next)) continue;
            double estimated_time = next.time + heuristic(neighbor);
            if (front_dominates({estimated_time, next.safe})) continue;

            known.erase(std::remove_if(known.begin(), known.end(), [&](Cost old) {
                return dominates(next, old, 1);
            }), known.end());
            known.push_back(next);
            labels.push_back({neighbor, next, estimated_time + next.safe, index, edge});
            open.push(static_cast<Index>(labels.size() - 1));
        }
    }
    for (Index index : front) {
        Route route{labels[index].cost, {}};
        for (Index i = index; labels[i].parent != none; i = labels[i].parent) {
            route.edges.push_back(labels[i].edge);
        }
        std::reverse(route.edges.begin(), route.edges.end());
        result.routes.push_back(std::move(route));
    }
    return result;
}
}

EXPORT Result* routing_probes(const Graph* g, Index source, Index target, int parallel) noexcept {
    try {
        Route first, second;
        if (parallel) {
            auto time_probe = std::async(std::launch::async, [&] { return shortest(*g, source, target, false); });
            second = shortest(*g, source, target, true);
            first = time_probe.get();
        } else {
            first = shortest(*g, source, target, false);
            second = shortest(*g, source, target, true);
        }
        if (source != target && (first.edges.empty() || second.edges.empty())) return new Result;
        return new Result{{std::move(first), std::move(second)}};
    } catch (...) {
        return nullptr;
    }
}

EXPORT Result* routing_namoa(const Graph* g, Index source, Index target, double epsilon,
                            double speed, Index max_labels, double seconds) noexcept {
    try {
        return new Result(search(*g, source, target, epsilon, speed, max_labels, seconds));
    } catch (...) {
        return nullptr;
    }
}

EXPORT void routing_free(Result* result) { delete result; }
EXPORT Index routing_count(const Result* result) { return static_cast<Index>(result->routes.size()); }
EXPORT int routing_status(const Result* result) { return result->status; }
EXPORT Index routing_route(const Result* result, Index i, double* time, double* safe, const Index** edges) {
    const auto& route = result->routes[i];
    *time = route.cost.time;
    *safe = route.cost.safe;
    *edges = route.edges.data();
    return static_cast<Index>(route.edges.size());
}
