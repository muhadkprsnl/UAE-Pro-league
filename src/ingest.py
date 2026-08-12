"""
Step 1: Ingestion.

Pulls the two source files programmatically into data/raw/ and writes a
manifest recording where each came from, when, and basic shape stats — so a
rerun is auditable and idempotent rather than a silent manual copy.

If the files are later hosted behind a URL / API instead of shared directly,
only `_fetch_one()` needs to change (swap the local copy for a `requests.get`
download) — nothing downstream in the pipeline needs to know the difference.
"""
import hashlib
import json
import shutil
from datetime import datetime, timezone

import pandas as pd

from config import RAW_DIR, SOURCE_DIR, SOURCE_FILES


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def _fetch_one(name: str, filename: str) -> dict:
    src = SOURCE_DIR / filename
    if not src.exists():
        raise FileNotFoundError(f"Expected source file not found: {src}")

    dest = RAW_DIR / filename
    shutil.copyfile(src, dest)

    df = pd.read_excel(dest, sheet_name=0)
    return {
        "dataset": name,
        "source_path": str(src),
        "staged_path": str(dest),
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
        "sha256": _sha256(dest),
        "rows": len(df),
        "columns": list(df.columns),
    }


def run() -> list[dict]:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    manifest = [_fetch_one(name, fname) for name, fname in SOURCE_FILES.items()]

    manifest_path = RAW_DIR / "ingest_manifest.json"
    with open(manifest_path, "w") as f:
        json.dump(manifest, f, indent=2)

    for entry in manifest:
        print(f"[ingest] {entry['dataset']}: {entry['rows']} rows staged -> {entry['staged_path']}")
    print(f"[ingest] manifest written -> {manifest_path}")
    return manifest


if __name__ == "__main__":
    run()
