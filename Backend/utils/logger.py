import json
import os
from datetime import datetime

LOG_DIR = "logs"
os.makedirs(LOG_DIR, exist_ok=True)

_run_id = datetime.now().strftime("%Y%m%d_%H%M%S")
_log_path = os.path.join(LOG_DIR, f"run_{_run_id}.json")
_data = {}

def log_stage(stage_name: str, payload: dict):
    _data[stage_name] = payload
    with open(_log_path, "w") as f:
        json.dump(_data, f, indent=2)
    print(f"  [LOG] Stage '{stage_name}' written to {_log_path}")

def set_seed(domain: str):
    _data["seed_domain"] = domain
    _data["run_id"] = _run_id