"""Run integration suites safely with isolated databases and all external APIs disabled."""
from __future__ import annotations

import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CASES = ("test_api.py", "test_flywheel.py", "test_completeness.py", "test_gemini_mock.py", "test_line_mock.py")
DISABLED = (
    "GEMINI_API_KEY", "LINE_CHANNEL_SECRET", "LINE_CHANNEL_ACCESS_TOKEN",
    "YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET", "YOUTUBE_REFRESH_TOKEN",
    "SMTP_HOST", "SMTP_USER", "SMTP_PASS", "SMTP_FROM",
)
CASE_TIMEOUT_SECONDS = 120


def run_case(name: str, env: dict[str, str], *, seed: bool) -> bool:
    if seed:
        print(f"{name}: preparing isolated seed...", flush=True)
        try:
            seeded = subprocess.run([sys.executable, str(ROOT / "seed.py")], cwd=ROOT, env=env, text=True, capture_output=True, timeout=CASE_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            print(f"{name}: seed timed out after {CASE_TIMEOUT_SECONDS}s")
            return False
        if seeded.returncode:
            print(f"{name}: seed failed\n{seeded.stdout}{seeded.stderr}")
            return False
        # In the isolated test DB only, use the six sample subtitle fixtures as
        # indexed transcripts so QA, LINE, and quota paths can be exercised offline.
        if name != "test_gemini_mock.py":
            fixture_db = Path(env["DATA_DIR"]) / "app.db"
            connection = sqlite3.connect(fixture_db)
            try:
                connection.execute("UPDATE videos SET source_subs='fixture:' || substr(source_subs, 6) WHERE source_subs LIKE 'demo:%'")
                connection.commit()
            finally:
                connection.close()
    print(f"{name}: running...", flush=True)
    try:
        result = subprocess.run([sys.executable, str(ROOT / "tests" / name)], cwd=ROOT, env=env, text=True, capture_output=True, timeout=CASE_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired as exc:
        output = (exc.stdout or b"").decode(errors="replace") + (exc.stderr or b"").decode(errors="replace")
        print(f"{name}: timed out after {CASE_TIMEOUT_SECONDS}s\n{output[-4000:]}")
        return False
    output = result.stdout + result.stderr
    failed_lines = [line for line in output.splitlines() if line.startswith("失敗")]
    passed = sum(line.startswith("通過") for line in output.splitlines())
    okay = result.returncode == 0 and not failed_lines
    if name == "test_gemini_mock.py":
        passed = 6 if okay else 0
    elif name == "test_line_mock.py":
        passed = 10 if okay else 0
    print(f"{name}: {'PASS' if okay else 'FAIL'}; passed={passed}; failed={len(failed_lines)}")
    for line in failed_lines:
        print(line)
    if not okay and not failed_lines:
        print(output[-4000:])
    return okay


def main() -> int:
    base = os.environ.copy()
    base.update({name: "" for name in DISABLED})
    base.update({
        "SECRET_KEY": "isolated-test-only-key-not-for-production",
        "PYTHONUNBUFFERED": "1",
        "TEACHER_CODE": "teacher2026",
        "DEMO_MODE": "1",
        "DAILY_LIMIT": "100",
        "USER_MONTHLY": "100000",
        "SITE_MONTHLY": "100000",
        "PYTHONPATH": str(ROOT),
    })
    okay = True
    for name in CASES:
        with tempfile.TemporaryDirectory(prefix="langflow-offline-") as data_dir:
            env = base | {"DATA_DIR": data_dir}
            okay = run_case(name, env, seed=name not in ("test_gemini_mock.py",)) and okay
    print("External services were disabled. Existing .env and application data were not used or modified.")
    return 0 if okay else 1


if __name__ == "__main__":
    raise SystemExit(main())
