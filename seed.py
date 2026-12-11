"""建立六門範例課程；正式環境帳密必須由環境變數提供。"""
import json
import os
import secrets
from pathlib import Path

from main import db, hash_pw, init_db, parse_subs, chunk, local_embed

ROOT = Path(__file__).resolve().parent
SAMPLE_DATA = ROOT / "sample_data"
VIDEO_IDS = {
    "en1_現在完成式.srt": "XGw2-p2WuJk",
    "en2_介系詞in_on_at.srt": "WCDmkymxfrY",
    "en3_條件句.srt": "RB8cDdvj5uc",
    "ja1_て形變化.srt": "sKS8vSVwRYw",
    "ja2_は與が.srt": "-q6oIyxu34Y",
    "ja3_助詞に・で・を.srt": "hLCj_3K6kKo",
}
LESSONS = [
    ("en1_現在完成式.srt", "英文文法：現在完成式", "en", "have/has + 過去分詞、for/since 與經驗"),
    ("en2_介系詞in_on_at.srt", "英文文法：時間介系詞 in・on・at", "en", "月份、日期、星期與精確時間"),
    ("en3_條件句.srt", "英文文法：條件句", "en", "條件與結果句型"),
    ("ja1_て形變化.srt", "日文入門：て形變化", "ja", "動詞て形的基本變化"),
    ("ja2_は與が.srt", "日文入門：は與が", "ja", "主題與主語的基本區別"),
    ("ja3_助詞に・で・を.srt", "日文入門：助詞 に・で・を", "ja", "常見助詞的基本用法"),
]


def account_credentials():
    """Local demo may use familiar sample accounts; production never may."""
    demo_mode = os.getenv("DEMO_MODE", "1") == "1"
    public_demo = os.getenv("PUBLIC_DEMO_MODE", "0") == "1"
    teacher_email = os.getenv("SEED_TEACHER_EMAIL", "").strip()
    teacher_password = os.getenv("SEED_TEACHER_PASSWORD", "")
    student_email = os.getenv("SEED_STUDENT_EMAIL", "").strip()
    student_password = os.getenv("SEED_STUDENT_PASSWORD", "")
    if public_demo:
        teacher_email = teacher_email or "demo-course-owner@demo.invalid"
        teacher_password = teacher_password or secrets.token_urlsafe(48)
        if student_email and student_email.casefold() != "public-demo-student@demo.invalid":
            raise RuntimeError("公開 Demo 的學生帳號固定使用 public-demo-student@demo.invalid。")
        student_email = "public-demo-student@demo.invalid"
        student_password = student_password or secrets.token_urlsafe(48)
    if demo_mode:
        teacher_email = teacher_email or "teacher@demo.com"
        teacher_password = teacher_password or "demo12345"
        student_email = student_email or "student@demo.com"
        student_password = student_password or "demo12345"

    if not teacher_email or not teacher_password:
        raise RuntimeError("範例課程需要老師帳號；請設定 SEED_TEACHER_EMAIL 與 SEED_TEACHER_PASSWORD。")
    if (student_email and not student_password) or (student_password and not student_email):
        raise RuntimeError("學生帳號請同時設定 SEED_STUDENT_EMAIL 與 SEED_STUDENT_PASSWORD，或兩者都留空。")
    if student_email and student_email.casefold() == teacher_email.casefold():
        raise RuntimeError("範例教師與學生必須使用不同的 Email。")
    if not demo_mode and (teacher_password == "demo12345" or student_password == "demo12345"):
        raise RuntimeError("正式環境不可使用公開的示範密碼 demo12345。")
    return teacher_email, teacher_password, student_email, student_password


init_db()
with db() as c:
    needs_seed = not c.execute("SELECT 1 FROM courses LIMIT 1").fetchone()

if needs_seed:
    teacher_email, teacher_password, student_email, student_password = account_credentials()
    captions = {}
    for filename, title, _lang, _descr in LESSONS:
        path = SAMPLE_DATA / filename
        if not path.is_file():
            raise RuntimeError(f"缺少範例字幕檔：{path}")
        captions[filename] = path.read_text(encoding="utf-8-sig")

    with db() as c:
        teacher = c.execute("SELECT id,role FROM users WHERE email=?", (teacher_email,)).fetchone()
        if teacher:
            if teacher["role"] != "teacher":
                raise RuntimeError("SEED_TEACHER_EMAIL 已存在但不是老師帳號，請改用新的 Email。")
            teacher_id = teacher[0]
        else:
            teacher_id = c.execute(
                "INSERT INTO users(name,email,pw,role) VALUES(?,?,?,'teacher')",
                ("範例教師", teacher_email, hash_pw(teacher_password)),
            ).lastrowid

        student_id = None
        if student_email:
            student = c.execute("SELECT id,role FROM users WHERE email=?", (student_email,)).fetchone()
            if student:
                if student["role"] != "student":
                    raise RuntimeError("SEED_STUDENT_EMAIL 已存在但不是學生帳號，請改用新的 Email。")
                student_id = student[0]
            else:
                student_id = c.execute(
                    "INSERT INTO users(name,email,pw,role) VALUES(?,?,?,'student')",
                    ("範例學生", student_email, hash_pw(student_password)),
                ).lastrowid

        for filename, title, lang, descr in LESSONS:
            subs = captions[filename]
            cues = parse_subs(subs)
            cid = c.execute(
                "INSERT INTO courses(title,lang,descr,owner,status) VALUES(?,?,?,?,'published')",
                (title, lang, descr + "；已預先建立範例字幕索引。", teacher_id),
            ).lastrowid
            vid = c.execute(
                "INSERT INTO videos(course_id,title,file,youtube_id,status,error,source_subs) VALUES(?,?, '', ?, 'completed', '', ?)",
                (cid, title + "（推薦影片）", VIDEO_IDS[filename], subs),
            ).lastrowid
            c.execute("UPDATE videos SET youtube_status='recommended' WHERE id=?", (vid,))
            c.execute("INSERT INTO video_courses(video_id,course_id) VALUES(?,?)", (vid, cid))
            c.executemany(
                "INSERT INTO segments(video_id,start,end,text,vec,mode) VALUES(?,?,?,?,?,'local')",
                [(vid, start, end, text, json.dumps(local_embed(text))) for start, end, text in chunk(cues)],
            )
            if student_id:
                c.execute(
                    "INSERT INTO enrollments(course_id,user_id,status) VALUES(?,?,'active')",
                    (cid, student_id),
                )

        # Local vector search avoids any embedding API calls; Gemini remains the answer model.
        c.execute("INSERT INTO app_config(key,value) VALUES('embedding_mode','local') ON CONFLICT(key) DO UPDATE SET value='local'")

    from populate_quiz_bank import populate as populate_manual_quiz_bank
    populate_manual_quiz_bank()
    print("完成六門範例課程與題庫。")
else:
    print("資料庫已有課程，略過範例初始化。")
