"""Back up or restore a local demo SQLite database into a new directory."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path


def snapshot(source: Path, destination: Path) -> None:
    db = (source / "copilot.sqlite").resolve(strict=True)
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as original:
        original.execute("SELECT kb_revision FROM kb_state WHERE id = 1").fetchone()
        destination.mkdir(parents=True, exist_ok=False)
        with closing(sqlite3.connect(destination / db.name)) as target:
            original.backup(target)
            if target.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise RuntimeError("SQLite integrity check failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    snapshot(args.source, args.destination)
    print(f"SQLite integrity OK: {args.destination / 'copilot.sqlite'}")
