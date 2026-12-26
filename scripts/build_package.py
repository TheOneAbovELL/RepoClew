"""Build the installable package with the interface inside: python scripts/build_package.py

The result is backend/dist/repoclew-<version>-py3-none-any.whl. Try it with: uvx --from <that file> repoclew
"""

import shutil
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
npm, uv = shutil.which("npm"), shutil.which("uv")
if not npm or not uv:
    sys.exit("Building needs Node.js 22 (nodejs.org) and uv (docs.astral.sh/uv). Using the package later needs neither Node nor this step.")
if "--interface-is-built" not in sys.argv:
    subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=root / "frontend", check=True)
    subprocess.run([npm, "run", "build"], cwd=root / "frontend", check=True)
shutil.rmtree(root / "backend" / "dist", ignore_errors=True)
subprocess.run([uv, "build", "--wheel", "--out-dir", str(root / "backend" / "dist"), str(root / "backend")], check=True)
