"""Restore a backup made by backup_data.py. Requires an explicit --confirm."""
from __future__ import annotations

import argparse
import os
import sqlite3
import tempfile
import time
import zipfile
from pathlib import Path, PurePosixPath

from backup_data import create_backup, project_data_dir


def validate_archive(archive: zipfile.ZipFile) -> None:
    names = archive.namelist()
    if "data/app.db" not in names:
        raise ValueError("Backup does not contain data/app.db")
    for name in names:
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or "\\" in name:
            raise ValueError(f"Unsafe path in backup: {name}")
        if name == "backup-info.json" or name == "data/app.db" or name == "data/uploads/":
            continue
        if path.parts[:2] != ("data", "uploads"):
            raise ValueError(f"Unexpected file in backup: {name}")


def restore(archive_path: Path) -> None:
    data_dir = project_data_dir()
    database = data_dir / "app.db"
    uploads = data_dir / "uploads"
    stamp = time.strftime("%Y%m%d-%H%M%S")

    with zipfile.ZipFile(archive_path) as archive:
        validate_archive(archive)
        with tempfile.TemporaryDirectory(prefix="langflow-restore-", dir=data_dir.parent) as temp:
            stage = Path(temp)
            archive.extractall(stage)
            staged_db = stage / "data" / "app.db"
            staged_uploads = stage / "data" / "uploads"
            staged_uploads.mkdir(parents=True, exist_ok=True)
            with sqlite3.connect(staged_db) as connection:
                if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise RuntimeError("Backup database failed SQLite integrity check")
                tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if not {"users", "courses", "videos", "questions"}.issubset(tables):
                    raise RuntimeError("Backup is not a LangFlow database")

            safety_backup = create_backup() if database.is_file() else None
            data_dir.mkdir(parents=True, exist_ok=True)
            old_uploads = data_dir / f"uploads_before_restore_{stamp}"
            failed_uploads = data_dir / f"uploads_failed_restore_{stamp}"
            if old_uploads.exists() or failed_uploads.exists():
                suffix = str(time.time_ns() % 1_000_000)
                old_uploads = data_dir / f"uploads_before_restore_{stamp}_{suffix}"
                failed_uploads = data_dir / f"uploads_failed_restore_{stamp}_{suffix}"

            moved_old = False
            installed_new = False
            try:
                if uploads.exists():
                    os.replace(uploads, old_uploads)
                    moved_old = True
                os.replace(staged_uploads, uploads)
                installed_new = True
                os.replace(staged_db, database)
            except Exception:
                if installed_new and uploads.exists():
                    os.replace(uploads, failed_uploads)
                if moved_old and old_uploads.exists():
                    os.replace(old_uploads, uploads)
                raise

    print(f"Restored from: {archive_path}")
    if safety_backup:
        print(f"Pre-restore safety backup: {safety_backup}")
    if moved_old:
        print(f"Previous uploads preserved at: {old_uploads}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Restore LangFlow data from a backup archive")
    parser.add_argument("archive", type=Path, help="Path to a backup .zip created by backup_data.py")
    parser.add_argument("--confirm", action="store_true", help="Confirm restore; stop LangFlow before running")
    args = parser.parse_args()
    if not args.confirm:
        parser.error("restore changes the active database; stop LangFlow and pass --confirm")
    if not args.archive.is_file():
        parser.error("backup file not found")
    restore(args.archive.resolve())
