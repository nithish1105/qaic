from collections import deque
from math import prod
from .demo_data import EDGES, SOURCES, VILLAGES


def path_for(source_id: str, village_id: str, allow_transfer: bool = False):
    """Return an open directed path. No path means zero physically reachable supply."""
    adjacency = {}
    for edge in EDGES:
        if edge["status"] != "open" and not (allow_transfer and edge["kind"] == "inter-basin transfer"):
            continue
        adjacency.setdefault(edge["from"], []).append(edge)
    queue = deque([(source_id, [], 1.0, float("inf"))])
    seen = set()
    while queue:
        node, route, efficiency, capacity = queue.popleft()
        if node == village_id:
            delivered_capacity = min((edge["capacity_mcm"] * prod(1 - e["loss_fraction"] for e in route[index:])
                                      for index, edge in enumerate(route)), default=0.0)
            return {"edges": route, "efficiency": efficiency, "capacity_mcm": capacity,
                    "delivered_capacity_mcm": delivered_capacity}
        if node in seen:
            continue
        seen.add(node)
        for edge in adjacency.get(node, []):
            queue.append((edge["to"], route + [edge], efficiency * (1 - edge["loss_fraction"]), min(capacity, edge["capacity_mcm"])))
    return None


def village_path(village: dict, allow_transfer: bool = False):
    if not village.get("main_source"):
        return None
    return path_for(village["main_source"], village["id"], allow_transfer)


def availability(allow_transfer: bool = False):
    reachable = []
    for village in VILLAGES:
        path = village_path(village, allow_transfer=allow_transfer)
        reachable.append({**village, "path": path, "reachable": bool(path)})
    return reachable


def network_summary():
    return {
        "dataset_notice": "DEMONSTRATION DATA — all locations, quantities, connectivity, and measurements are illustrative",
        "sources": SOURCES, "edges": EDGES, "villages": availability(False),
        "transfer_scenario_available": True,
    }
