from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional


def _to_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def run_provider_join(
    meeting_url: str,
    *,
    display_name: str = "MeetiFy",
    profile_dir: Optional[str] = None,
    screenshot_path: Optional[str] = None,
    timeout_seconds: int = 95,
) -> Dict[str, Any]:
    backend_dir = Path(__file__).resolve().parent
    project_root = backend_dir.parent
    worker_script = project_root / "ui" / "e2e" / "join_meeting_worker.js"

    if not worker_script.exists():
        return {
            "state": "error",
            "reason": f"join worker missing: {worker_script}",
        }

    default_profile = project_root / ".meetify-browser-profile"
    default_screenshot = project_root / "artifacts" / "join-worker.png"

    profile_value = profile_dir or str(default_profile)
    screenshot_value = screenshot_path or str(default_screenshot)

    node_bin = os.getenv("NODE_BIN", "node")
    cmd = [
        node_bin,
        str(worker_script),
        meeting_url,
        display_name,
        profile_value,
        screenshot_value,
    ]

    env = os.environ.copy()
    env["PW_DISABLE_SANDBOX"] = "1"
    if _to_bool(os.getenv("MEETIFY_HEADFUL_JOIN"), default=False):
        env["MEETIFY_HEADFUL_JOIN"] = "1"

    try:
        run = subprocess.run(
            cmd,
            cwd=str(project_root / "ui"),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
            env=env,
        )
    except Exception as exc:
        return {"state": "error", "reason": f"join worker execution failed: {exc}"}

    stderr = (run.stderr or "").strip()
    stdout = (run.stdout or "").strip()
    output = stdout or stderr

    parsed: Dict[str, Any]
    try:
        parsed = json.loads(output) if output else {}
    except Exception:
        parsed = {
            "state": "error",
            "reason": "join worker returned non-JSON output",
            "raw_output": output[:2000],
        }

    parsed.setdefault("state", "error")
    parsed.setdefault("reason", "unknown")
    parsed["exit_code"] = run.returncode
    if stderr and "raw_stderr" not in parsed:
        parsed["raw_stderr"] = stderr[:2000]

    return parsed
