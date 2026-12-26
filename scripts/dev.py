"""Start everything for development: python scripts/dev.py

API and worker on http://localhost:8000, interface with live reload on http://localhost:3000. Ctrl+C stops both.
"""

import shutil
import subprocess
import sys
import time
from pathlib import Path

root = Path(__file__).resolve().parents[1]
npm, uv = shutil.which("npm"), shutil.which("uv")
if not npm or not uv:
    sys.exit("Install Node.js 22 (nodejs.org) and uv (docs.astral.sh/uv) first.")
if not (root / "frontend" / "node_modules").is_dir():
    subprocess.run([npm, "ci"], cwd=root / "frontend", check=True)
subprocess.run([uv, "sync", "--inexact"], cwd=root / "backend", check=True)
running = [subprocess.Popen([uv, "run", "--no-sync", "python", "-m", "repoweave", "serve"], cwd=root / "backend"), subprocess.Popen([npm, "run", "dev"], cwd=root / "frontend")]
try:
    while all(p.poll() is None for p in running):
        time.sleep(0.5)
except KeyboardInterrupt:
    pass  # both have received it as well
finally:
    for p in running:
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.terminate()
