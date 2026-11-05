"""
JSON Result and Coverage Logger for PyUVM Verification.
Records execution seed, git commit hash, coverage database summary, and status.
"""

import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict


def get_git_commit_hash() -> str:
    """Retrieves current git commit hash, or 'UNKNOWN' if git fails."""
    try:
        r = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace"
        )
        return r.stdout.strip() if r.returncode == 0 else "UNKNOWN"
    except Exception:
        return "UNKNOWN"


def log_uvm_result(
    output_path: Path,
    env_name: str,
    test_name: str,
    seed: int,
    passed: bool,
    coverage_data: Dict[str, Any] = None,
    error_msg: str = None
) -> Dict[str, Any]:
    """Appends or creates structured JSON result file for UVM test run."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    commit_hash = get_git_commit_hash()
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "commit_hash": commit_hash,
        "env": env_name,
        "test": test_name,
        "seed": seed,
        "passed": passed,
        "error": error_msg,
        "coverage": coverage_data or {}
    }

    # Load existing runs if file exists
    records = []
    if output_path.exists():
        try:
            with open(output_path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, list):
                    records = data
                elif isinstance(data, dict):
                    records = [data]
        except Exception:
            records = []

    records.append(entry)

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(records, f, indent=2)

    return entry
