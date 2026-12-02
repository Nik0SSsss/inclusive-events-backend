def make_demo_plan(with_elevator=True):
    return {
        "floors": [
            {"id": "ground", "label": "Первый этаж", "width": 600, "height": 400},
            {"id": "upper", "label": "Второй этаж", "width": 600, "height": 400},
        ],
        "points": [
            {"id": point, "label": label, "floor_id": floor, "x": x, "y": y}
            for point, label, floor, x, y in (
                ("entrance", "Вход", "ground", 50, 180),
                ("stairs-bottom", "Лестница, вход", "ground", 240, 180),
                ("stairs-top", "Лестница, выход", "upper", 240, 180),
                ("lift-bottom", "Лифт, первый этаж", "ground", 240, 330),
                ("lift-top", "Лифт, второй этаж", "upper", 240, 330),
                ("hall", "Зал", "upper", 510, 180),
            )
        ],
        "edges": [
            {
                "id": key, "from_id": start, "to_id": end, "kind": kind, "distance_m": distance,
                "step_free": kind != "stairs", "enabled": kind != "elevator" or with_elevator, "bidirectional": True,
            }
            for key, start, end, kind, distance in (
                ("stairs-approach", "entrance", "stairs-bottom", "passage", 10),
                ("stairs", "stairs-bottom", "stairs-top", "stairs", 8),
                ("stairs-exit", "stairs-top", "hall", "passage", 15),
                ("lift-approach", "entrance", "lift-bottom", "passage", 20),
                ("lift", "lift-bottom", "lift-top", "elevator", 8),
                ("lift-exit", "lift-top", "hall", "passage", 25),
            )
        ],
    }
