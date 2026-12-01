"""Small, atomic JSON journals. A failed refresh must not truncate old data."""
import json
from pathlib import Path


def read(path: Path, default: dict) -> dict:
    return json.loads(path.read_text()) if path.exists() else default


def write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=True) + "\n")
    temporary.replace(path)
