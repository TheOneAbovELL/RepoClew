"""Load an archive into a new, empty installation: python scripts/restore.py file.tar

Stop RepoWeave first. Use the same REPOWEAVE_SECRET_KEY as before, or saved GitHub tokens and keys of model providers cannot be read. With Docker:
docker compose run --rm -T app restore - < codescope.tar
"""

import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
if len(sys.argv) != 2:
    sys.exit("Usage: python scripts/restore.py file.tar")
sys.exit(subprocess.run(["uv", "run", "python", "-m", "repoweave", "restore", str(Path(sys.argv[1]).resolve())], cwd=root / "backend").returncode)
