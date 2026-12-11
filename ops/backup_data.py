"""Create a portable backup of the SQLite database and uploaded media."""
from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import time
import zipfile
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def project_data_dir() -> Path:
    configured = os.environ.get("DATA_DIR")
    if not configured:
        env_file = ROOT / ".env"
        if env_file.exists():
            for line in env_file.read_text(encoding="utf-8").splitlines():
                if line.strip().startswith("DATA_DIR="):
                    configured = line.split("=", 1)[1].strip().strip("\"'")
                    break
    path = Path(configured or "data")
    return path if path.is_absolute() else ROOT / path


def create_backup() -> Path:
    data_dir = project_data_dir()
    database = data_dir / "app.db"
    uploads = data_dir / "uploads"
    if not database.is_file():
        raise FileNotFoundError(f"Database not found: {database}")

    backup_dir = ROOT / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    archive_path = backup_dir / f"langflow-{stamp}.zip"
    if archive_path.exists():
        archive_path = backup_dir / f"langflow-{stamp}-{time.time_ns() % 1_000_000:06d}.zip"

    with tempfile.TemporaryDirectory(prefix="langflow-backup-") as temp:
        snapshot = Path(temp) / "app.db"
        # sqlite3.Connection's context manager commits/rolls back but does not close.
        # Explicitly close both handles before TemporaryDirectory removes the snapshot,
        # especially on Windows where an open SQLite file cannot be unlinked.
        with closing(sqlite3.connect(database)) as source, closing(sqlite3.connect(snapshot)) as target:
            source.backup(target)
            check = target.execute("PRAGMA integrity_check").fetchone()[0]
            if check != "ok":
                raise RuntimeError(f"SQLite integrity check failed: {check}")

        manifest = {
            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "database": "data/app.db",
            "uploads_included": True,
            "data_directory": str(data_dir),
        }
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_STORED) as archive:
            archive.write(snapshot, "data/app.db")
            archive.writestr("data/uploads/", "")
            if uploads.is_dir():
                for path in uploads.rglob("*"):
                    if path.is_file() and not path.is_symlink():
                        archive.write(path, path.relative_to(data_dir).as_posix())
            archive.writestr("backup-info.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    return archive_path


if __name__ == "__main__":
    print(create_backup())
