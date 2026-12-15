"""Online SQLite backup for the standalone Compose deployment."""
import argparse
import os
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


def backup(source: Path, destination: Path) -> Path:
    destination.mkdir(parents=True, mode=0o700, exist_ok=True)
    date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    target = destination / f"daily-{date}.db"
    with tempfile.TemporaryDirectory(dir=destination) as tmpdir:
        tmp = Path(tmpdir) / "snapshot.db"
        uri = source.resolve(strict=True).as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as src, closing(sqlite3.connect(tmp)) as dst:
            src.backup(dst, pages=128)
            if dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise RuntimeError("SQLite integrity check failed")
            for table in ("tickets", "vacations", "tempvoice", "panel"):
                dst.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
        tmp.chmod(0o600)
        os.replace(tmp, target)
    # Rotate only this job's snapshots, never the pre-migration copy.
    snapshots = sorted(destination.glob("daily-????-??-??.db"))
    for older in snapshots[:-7]:
        older.unlink()
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    print("Verified", backup(args.source, args.destination).name)
