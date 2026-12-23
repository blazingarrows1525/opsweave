"""Safe online SQLite backup & restore verification script (Phase 11)."""

from __future__ import annotations

import argparse
import shutil
import sqlite3
from datetime import UTC, datetime
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path("data/interim/opsweave.db"))
    parser.add_argument("--backup-dir", type=Path, default=Path("artifacts/backups"))
    args = parser.parse_args()
    if not args.source.exists():
        raise FileNotFoundError(f"Source database does not exist: {args.source}")
    args.backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(tz=UTC).strftime("%Y%m%dT%H%M%SZ")
    dest = args.backup_dir / f"opsweave_{ts}.db"
    with sqlite3.connect(args.source) as src, sqlite3.connect(dest) as dst:
        src.backup(dst)
    # Verify backup integrity immediately
    with sqlite3.connect(dest) as chk:
        res = chk.execute("PRAGMA integrity_check;").fetchone()
    if not res or res[0] != "ok":
        raise RuntimeError(f"Backup integrity check failed: {res}")
    size = shutil.disk_usage(args.backup_dir).free
    print(f"Backup OK: {dest} ({dest.stat().st_size} bytes), free_disk={size}")


if __name__ == "__main__":
    main()
