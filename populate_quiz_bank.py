"""Backfill the six FocusFlow demo courses with curated, context-based questions."""
import argparse
import json
import sqlite3
import time
from datetime import datetime

from main import BASE, DATA, db
from manual_quiz_bank import build_all

COURSES = {
    "現在完成式": "現在完成式",
    "時間介系詞": "時間介系詞",
    "條件句": "條件句",
    "て形變化": "て形變化",
    "は與が": "は與が",
    "助詞": "助詞 に",
}


def populate(replace=False):
    db_path = DATA / "app.db"
    backup_path = None
    if db_path.exists():
        backup_dir = BASE / "backups"
        backup_dir.mkdir(exist_ok=True)
        backup_path = backup_dir / f"app.db.before-manual-quiz-{datetime.now():%Y%m%d-%H%M%S}.bak"
        source = sqlite3.connect(db_path)
        backup = sqlite3.connect(backup_path)
        try:
            source.backup(backup)
        finally:
            backup.close()
            source.close()

    banks = build_all()
    results = []
    with db() as c:
        for bank_name, title_part in COURSES.items():
            courses = c.execute("SELECT id,title,owner FROM courses WHERE title LIKE ? ORDER BY id", (f"%{title_part}%",)).fetchall()
            if not courses:
                print(f"找不到課程主題：{bank_name}")
                continue
            for course in courses:
                video = c.execute("SELECT v.id FROM videos v JOIN video_courses vc ON vc.video_id=v.id WHERE vc.course_id=? ORDER BY v.id LIMIT 1", (course["id"],)).fetchone()
                if not video:
                    print(f"略過課程 {course['id']}：沒有可關聯的影片")
                    continue
                existing = c.execute("SELECT COUNT(*) FROM quiz_questions WHERE course_id=? AND active=1", (course["id"],)).fetchone()[0]
                if replace and existing:
                    # Keep historical attempt references intact while replacing the active bank.
                    c.execute("UPDATE quiz_questions SET active=0 WHERE course_id=? AND active=1", (course["id"],))
                    existing = 0
                questions = banks[bank_name][existing:40]
                for question in questions:
                    c.execute("""INSERT INTO quiz_questions(course_id,video_id,prompt,options,correct_index,explanation,creator,active,ts)
                        VALUES(?,?,?,?,?,?,?,1,?)""", (course["id"], video["id"], question["prompt"],
                        json.dumps(question["options"], ensure_ascii=False), question["correct_index"],
                        question["explanation"], course["owner"] or 0, time.time()))
                count = c.execute("SELECT COUNT(*) FROM quiz_questions WHERE course_id=? AND active=1", (course["id"],)).fetchone()[0]
                if count != 40:
                    raise RuntimeError(f"課程 {course['id']} 題數不是 40（目前 {count}）")
                results.append((course["id"], course["title"], existing, len(questions)))

    if not results:
        raise RuntimeError("沒有找到可補題的課程")
    if backup_path:
        print(f"資料庫備份：{backup_path}")
    for cid, title, previous, added in results:
        mode = "重建" if replace else "補入"
        print(f"課程 {cid}｜{title}｜{mode} {added} 題｜目前 40/40 題")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="把六門示範課程補成情境式 40 題題庫")
    parser.add_argument("--replace", action="store_true", help="停用舊題，整套換成情境式題目；歷史作答保留")
    populate(parser.parse_args().replace)
