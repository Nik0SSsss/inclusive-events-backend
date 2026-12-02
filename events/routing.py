from collections import defaultdict
from heapq import heappop, heappush

from rest_framework.exceptions import ValidationError

from .serializers import EDGE_KINDS

EMPTY_PLAN = {"floors": [], "points": [], "edges": []}


def find_route(plan, from_id, to_id, step_free):
    points = {point["id"]: point for point in plan["points"]}
    invalid = {name: "Точка отсутствует на плане." for name, key in (
        ("from_id", from_id), ("to_id", to_id),
    ) if key not in points}
    if invalid:
        raise ValidationError(invalid)

    graph = defaultdict(list)
    for edge in plan["edges"]:
        if not edge["enabled"] or (step_free and (not edge["step_free"] or edge["kind"] == "stairs")):
            continue
        graph[edge["from_id"]].append((edge["to_id"], edge))
        if edge["bidirectional"]:
            graph[edge["to_id"]].append((edge["from_id"], edge))

    queue = [(0, from_id)]
    distances = {from_id: 0}
    previous = {}
    while queue:
        distance, point = heappop(queue)
        if distance != distances[point]:
            continue
        if point == to_id:
            break
        for neighbor, edge in graph[point]:
            candidate = distance + edge["distance_m"]
            if neighbor not in distances or candidate < distances[neighbor]:
                distances[neighbor] = candidate
                previous[neighbor] = (point, edge)
                heappush(queue, (candidate, neighbor))

    if to_id not in distances:
        return {
            "found": False, "distance_m": None, "points": [], "steps": [],
            "description": "Подходящий маршрут не найден.",
        }

    path = [points[to_id]]
    steps = []
    current = to_id
    while current != from_id:
        origin, edge = previous[current]
        instruction = (
            f"{points[origin]['label']} → {points[current]['label']}. "
            f"{EDGE_KINDS[edge['kind']]}, {edge['distance_m']} м."
        )
        steps.append({
            "edge_id": edge["id"], "from_id": origin, "to_id": current, "kind": edge["kind"],
            "distance_m": edge["distance_m"], "instruction": instruction,
        })
        path.append(points[origin])
        current = origin
    steps.reverse()
    path.reverse()
    return {
        "found": True, "distance_m": distances[to_id], "points": path, "steps": steps,
        "description": " ".join(step["instruction"] for step in steps) if steps else (
            f"Начальная и конечная точки совпадают — {points[from_id]['label']}."
        ),
    }
