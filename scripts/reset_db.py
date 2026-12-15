import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cwa import load_env_file
from cwa.db import init_db, reset_db

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_env_file(os.path.join(BASE_DIR, ".env"))
db_path = os.environ.get("CWA_DB_PATH") or os.path.join(BASE_DIR, "data", "campus-water.db")

init_db(db_path)
reset_db(db_path)
print("Database reset (sqlite): all dispensers and complaints cleared.")
