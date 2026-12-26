"""Save the database and all stored files to one archive: python scripts/backup.py [file.tar]

Works with SQLite and PostgreSQL, local files and S3, while RepoWeave is running. With Docker:
docker compose exec -T app python -m repoweave backup - > codescope.tar   (not in Windows PowerShell, which changes binary output)
"""

import subprocess
import sys
from datetime import datetime
from pathlib import Path

root = Path(__file__).resolve().parents[1]
target = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else root / "backups" / f"codescope-{datetime.now():%Y-%m-%d-%H%M%S}.tar"
sys.exit(subprocess.run(["uv", "run", "python", "-m", "repoweave", "backup", str(target)], cwd=root / "backend").returncode)
