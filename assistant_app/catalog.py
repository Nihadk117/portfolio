import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = (ROOT / "content/profile.json").read_bytes()
VERSION = hashlib.sha256(RAW).hexdigest()[:16]
RECORDS = {r["id"]: r for r in json.loads(RAW)}
