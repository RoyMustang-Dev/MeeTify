import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

if __name__ == "__main__":
    cmd = [sys.executable, str(ROOT / "run_e2e_verifier.py")]
    raise SystemExit(subprocess.run(cmd, cwd=ROOT).returncode)
