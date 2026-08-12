"""
Run the full pipeline end to end: ingest -> transform -> load.

Usage:
    python run_pipeline.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

import ingest
import transform
import load


def main():
    print("=== 1/3 Ingest ===")
    ingest.run()
    print("\n=== 2/3 Transform ===")
    transform.run()
    print("\n=== 3/3 Load ===")
    load.run()
    print("\nPipeline complete.")


if __name__ == "__main__":
    main()
