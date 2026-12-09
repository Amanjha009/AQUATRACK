import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cwa import load_env_file
from cwa.db import (
    create_water_point,
    init_db,
    list_active_water_points,
    set_point_status,
)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_env_file(os.path.join(BASE_DIR, ".env"))
db_path = os.environ.get("CWA_DB_PATH") or os.path.join(BASE_DIR, "data", "campus-water.db")

init_db(db_path)
existing = list_active_water_points(db_path)
if any(p["is_demo"] for p in existing):
    print("Demo water points already exist.")
else:
    demo1 = create_water_point(
        db_path,
        {
            "name": "DEMO – Sample Point A",
            "building": "DEMO – Block A",
            "floor": "2nd floor",
            "landmark": "DEMO – Near Staircase",
            "description": "Demo-only entry for screenshots. Not a real campus measurement.",
            "accessible": 1,
            "walk_to_min": 2.0,
            "collect_min": 1.0,
            "walk_back_min": 2.0,
        },
        is_demo=1,
    )
    set_point_status(db_path, demo1["id"], "available", "Demo seed status")

    demo2 = create_water_point(
        db_path,
        {
            "name": "DEMO – Sample Point B",
            "building": "DEMO – Block B",
            "floor": "Ground floor",
            "landmark": "DEMO – Corridor",
            "description": "Demo-only entry for screenshots. Not a real campus measurement.",
            "accessible": 1,
            "walk_to_min": 4.0,
            "collect_min": 2.0,
            "walk_back_min": 4.0,
        },
        is_demo=1,
    )
    set_point_status(db_path, demo2["id"], "available", "Demo seed status")
    print(f"Seeded demo points: {demo1['id']}, {demo2['id']}")
