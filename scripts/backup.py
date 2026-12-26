"""Save the database and all stored files to one archive: python scripts/backup.py [file.tar]

Works with SQLite and PostgreSQL, local files and S3, while RepoClew is running. With Docker:
docker compose exec -T app python -m repoclew backup - > repoclew.tar   (not in Windows PowerShell, which changes binary output)
"""

import subprocess
import sys
from datetime import datetime
from pathlib import Path

root = Path(__file__).resolve().parents[1]
target = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else root / "backups" / f"repoclew-{datetime.now():%Y-%m-%d-%H%M%S}.tar"
sys.exit(subprocess.run(["uv", "run", "python", "-m", "repoclew", "backup", str(target)], cwd=root / "backend").returncode)
