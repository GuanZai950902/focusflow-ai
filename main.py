"""LangFlow：英文／日文教學影片 AI 問答（FastAPI + SQLite）"""
import base64, hashlib, hmac, http.client, json, math, os, re, secrets, sqlite3, tempfile, time, unicodedata, urllib.error, urllib.parse, urllib.request
import mimetypes
from pathlib import Path
from typing import Optional
from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

BASE = Path(__file__).parent

def load_env_file(path):
    """載入專案根目錄 .env；作業系統已設定的環境變數優先。"""
    if not path.is_file(): return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line: continue
        key, value = line.split("=", 1); value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'": value = value[1:-1]
        os.environ.setdefault(key.strip(), value)

load_env_file(BASE / ".env")
DATA = Path(os.getenv("DATA_DIR", BASE / "data")); (DATA / "uploads").mkdir(parents=True, exist_ok=True)
SECRET = os.getenv("SECRET_KEY", "dev-secret").encode()
SESSION_TTL_SECONDS = max(60, int(os.getenv("SESSION_TTL_SECONDS", "604800")))
TEACHER_CODE = os.getenv("TEACHER_CODE", "teacher2026")
GEMINI = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
MODE = "gemini" if GEMINI else "local"
EMBED_MODE = "gemini_qa_v2" if GEMINI else "local"
EMBED_FALLBACK = False
DAILY_LIMIT = int(os.getenv("DAILY_LIMIT", "5"))
MIN_SCORE = float(os.getenv("MIN_SCORE", "0.45" if GEMINI else "0.115"))  # 兩種模式的分數尺度不同
FOLLOWUP = re.compile(r"^(那|所以|還有|另外|然後|接著|再|它|這個|這樣|為什麼|為何|舉|可以舉)|呢[？?]?$")
DEMO = os.getenv("DEMO_MODE", "1") == "1"  # 一鍵示範登入；正式上線請設 DEMO_MODE=0
PUBLIC_DEMO = os.getenv("PUBLIC_DEMO_MODE", "0") == "1"  # 公開展示時自動進入學生示範帳號
REGISTRATION_ENABLED = os.getenv("REGISTRATION_ENABLED", "1") == "1"
PUBLIC_DEMO_EMAIL = "public-demo-student@demo.invalid"
DEMO_ACCOUNTS = {"student": "student@demo.com", "teacher": "teacher@demo.com"}
if not DEMO:
    if len(SECRET) < 32 or SECRET == b"dev-secret":
        raise RuntimeError("正式模式需設定至少 32 字元的 SECRET_KEY")
    if REGISTRATION_ENABLED and not PUBLIC_DEMO and (len(TEACHER_CODE) < 12 or TEACHER_CODE == "teacher2026"):
        raise RuntimeError("正式模式需設定至少 12 字元的 TEACHER_CODE")
CLUSTER = float(os.getenv("CLUSTER_SCORE", "0.8" if GEMINI else "0.6"))  # 相似問題合併門檻
SHORT_EXT = {".mp4", ".webm", ".mov", ".m4v"}
USER_MONTHLY = int(os.getenv("USER_MONTHLY", "100"))   # 每人每月提問上限
SITE_MONTHLY = int(os.getenv("SITE_MONTHLY", "3000"))  # 全站每月提問上限
BATCH_MAX = 10
SMTP = {k: os.getenv("SMTP_" + k.upper(), "") for k in ("host", "port", "user", "pass", "from")}
FAQ_SCORE = float(os.getenv("FAQ_SCORE", "0.9"))
YT = {k: os.getenv("YOUTUBE_" + k.upper(), "") for k in ("client_id", "client_secret", "refresh_token")}
LINE = {"secret": os.getenv("LINE_CHANNEL_SECRET", ""), "token": os.getenv("LINE_CHANNEL_ACCESS_TOKEN", ""), "basic_id": os.getenv("LINE_BASIC_ID", "")}
LOCK_FAILS, LOCK_SEC = 5, 15 * 60
LANGS = {"en": "英文", "ja": "日文"}
app = FastAPI(title="LangFlow")

def daily_limit_for(user):
    """回傳個別學生額度；未設定時沿用全站預設。"""
    value = user.get("daily_limit")
    return DAILY_LIMIT if value is None else max(0, int(value))

# ---------- 資料庫 ----------
def db():
    c = sqlite3.connect(DATA / "app.db"); c.row_factory = sqlite3.Row; return c

def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT, email TEXT UNIQUE, pw TEXT, role TEXT, active INTEGER DEFAULT 1, daily_limit INTEGER DEFAULT NULL);
        CREATE TABLE IF NOT EXISTS courses(id INTEGER PRIMARY KEY, title TEXT, lang TEXT, descr TEXT, owner INTEGER, status TEXT DEFAULT 'published');
        CREATE TABLE IF NOT EXISTS enrollments(id INTEGER PRIMARY KEY, course_id INTEGER, user_id INTEGER, status TEXT DEFAULT 'active', UNIQUE(course_id,user_id));
        CREATE TABLE IF NOT EXISTS videos(id INTEGER PRIMARY KEY, course_id INTEGER, title TEXT, file TEXT, youtube_id TEXT, status TEXT, error TEXT);
        CREATE TABLE IF NOT EXISTS segments(id INTEGER PRIMARY KEY, video_id INTEGER, start REAL, end REAL, text TEXT, vec TEXT, mode TEXT);
        CREATE TABLE IF NOT EXISTS questions(id INTEGER PRIMARY KEY, user_id INTEGER, course_id INTEGER, q TEXT, answer TEXT, refused INTEGER, ts REAL, conv TEXT DEFAULT '', sources TEXT DEFAULT '[]');
        CREATE TABLE IF NOT EXISTS teacher_replies(id INTEGER PRIMARY KEY, user_id INTEGER, course_id INTEGER, conv TEXT, teacher_id INTEGER, text TEXT, ts REAL);
        CREATE TABLE IF NOT EXISTS quiz_questions(id INTEGER PRIMARY KEY, course_id INTEGER, video_id INTEGER, prompt TEXT NOT NULL, options TEXT NOT NULL, correct_index INTEGER NOT NULL, explanation TEXT NOT NULL, creator INTEGER NOT NULL, active INTEGER DEFAULT 1, ts REAL);
        CREATE TABLE IF NOT EXISTS quiz_autofill(course_id INTEGER PRIMARY KEY, video_id INTEGER NOT NULL, status TEXT NOT NULL, error TEXT DEFAULT '', updated_at REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS quiz_attempts(id INTEGER PRIMARY KEY, user_id INTEGER, course_id INTEGER, question_ids TEXT, answers TEXT DEFAULT '{}', score INTEGER, submitted INTEGER DEFAULT 0, ts REAL);
        CREATE TABLE IF NOT EXISTS faqs(id INTEGER PRIMARY KEY, course_id INTEGER, q TEXT, vec TEXT, mode TEXT, answer TEXT, sources TEXT, ts REAL);
        CREATE TABLE IF NOT EXISTS app_config(key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS watch(user_id INTEGER, video_id INTEGER, pct REAL DEFAULT 0, completed INTEGER DEFAULT 0, PRIMARY KEY(user_id,video_id));
        CREATE TABLE IF NOT EXISTS notifications(id INTEGER PRIMARY KEY, user_id INTEGER, text TEXT, read INTEGER DEFAULT 0, ts REAL);
        CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY, user_id INTEGER, category TEXT, severity TEXT, descr TEXT, status TEXT DEFAULT '待處理', note TEXT DEFAULT '', ts REAL);
        CREATE TABLE IF NOT EXISTS shorts(id INTEGER PRIMARY KEY, course_id INTEGER, question TEXT, script TEXT, evidence TEXT, status TEXT DEFAULT 'draft', video TEXT DEFAULT '', note TEXT DEFAULT '', generator TEXT, ts REAL);
        CREATE TABLE IF NOT EXISTS video_courses(video_id INTEGER, course_id INTEGER, PRIMARY KEY(video_id, course_id));
        CREATE TABLE IF NOT EXISTS batches(id INTEGER PRIMARY KEY, course_id INTEGER, user_id INTEGER, ts REAL);
        CREATE TABLE IF NOT EXISTS resets(email TEXT PRIMARY KEY, code_hash TEXT, exp REAL, fails INTEGER DEFAULT 0, ts REAL);
        CREATE TABLE IF NOT EXISTS login_fails(email TEXT, ts REAL);
        CREATE TABLE IF NOT EXISTS line_bind_codes(code_hash TEXT PRIMARY KEY, user_id INTEGER, exp REAL);
        CREATE TABLE IF NOT EXISTS line_accounts(line_user_id TEXT PRIMARY KEY, user_id INTEGER UNIQUE, current_course_id INTEGER DEFAULT 0, conversation TEXT DEFAULT '', bound_at REAL);
        CREATE TABLE IF NOT EXISTS short_versions(id INTEGER PRIMARY KEY, short_id INTEGER, version INTEGER, script TEXT, feedback TEXT DEFAULT '', creator INTEGER, ts REAL, UNIQUE(short_id,version));
        CREATE TABLE IF NOT EXISTS discarded_topics(id INTEGER PRIMARY KEY, course_id INTEGER, question TEXT, creator INTEGER, ts REAL, UNIQUE(course_id,question));
        CREATE TABLE IF NOT EXISTS event_log(id INTEGER PRIMARY KEY, actor_id INTEGER, event TEXT, course_id INTEGER DEFAULT 0, resource_id INTEGER DEFAULT 0, ts REAL);
        CREATE TABLE IF NOT EXISTS line_events(event_id TEXT PRIMARY KEY, ts REAL);
        """)
        for tbl, col, ddl in [("users", "active", "INTEGER DEFAULT 1"), ("courses", "status", "TEXT DEFAULT 'published'"), ("questions", "conv", "TEXT DEFAULT ''"), ("questions", "sources", "TEXT DEFAULT '[]'"),
                          ("users", "daily_limit", "INTEGER DEFAULT NULL"), ("users", "avatar", "TEXT DEFAULT ''"), ("videos", "batch_id", "INTEGER DEFAULT 0"), ("videos", "source_subs", "TEXT DEFAULT ''"), ("videos", "youtube_status", "TEXT DEFAULT ''"), ("videos", "youtube_error", "TEXT DEFAULT ''"), ("videos", "youtube_managed", "INTEGER DEFAULT 0"), ("shorts", "creator", "INTEGER DEFAULT 0"), ("shorts", "youtube_id", "TEXT DEFAULT ''"), ("shorts", "youtube_status", "TEXT DEFAULT ''"), ("reports", "images", "TEXT DEFAULT '[]'")]:
            if col not in [r[1] for r in c.execute(f"PRAGMA table_info({tbl})")]:
                c.execute(f"ALTER TABLE {tbl} ADD COLUMN {col} {ddl}")  # 舊版資料庫自動升級
        c.execute("UPDATE questions SET conv='legacy_' || id WHERE conv IS NULL OR conv='' ")
        c.execute("UPDATE users SET role='teacher' WHERE role='admin'")
        c.execute("INSERT OR IGNORE INTO video_courses SELECT id, course_id FROM videos")  # 影片與課程改為多對多
        for sh in c.execute("SELECT id, script, creator, ts FROM shorts").fetchall():
            if not c.execute("SELECT 1 FROM short_versions WHERE short_id=?", (sh["id"],)).fetchone():
                c.execute("INSERT OR IGNORE INTO short_versions(short_id,version,script,creator,ts) VALUES(?,1,?,?,?)", (sh["id"], sh["script"], sh["creator"], sh["ts"]))
init_db()

# ---------- 帳號與權限 ----------
def hash_pw(pw, salt=None):
    salt = salt or secrets.token_hex(8)
    return salt + "$" + hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 100_000).hex()
def check_pw(pw, stored): return hmac.compare_digest(hash_pw(pw, stored.split("$")[0]), stored)
def make_token(uid):
    body = base64.urlsafe_b64encode(f"{uid}|{int(time.time()) + SESSION_TTL_SECONDS}".encode()).decode()
    return body + "." + hmac.new(SECRET, body.encode(), "sha256").hexdigest()

def current_user(authorization: str = Header(default=""), t: str = ""):
    try:
        body, sig = (authorization.removeprefix("Bearer ") or t).split(".")
        assert hmac.compare_digest(sig, hmac.new(SECRET, body.encode(), "sha256").hexdigest())
        uid, exp = base64.urlsafe_b64decode(body).decode().split("|")
        assert int(exp) > time.time()
        with db() as c: u = c.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
        assert u and u["active"]
        return dict(u)
    except Exception:
        raise HTTPException(401, "請先登入")

def need(*roles):
    def dep(u=Depends(current_user)):
        if u["role"] not in roles: raise HTTPException(403, "你沒有權限執行此操作")
        return u
    return dep
teacher_only, management_only, staff = need("teacher"), need("teacher"), need("teacher")

def access(u, cid, write=False):
    """課程存取授權：教師可管理全站課程；學生須有效修課且課程已發布。"""
    with db() as c:
        course = c.execute("SELECT * FROM courses WHERE id=?", (cid,)).fetchone()
        if not course: raise HTTPException(404, "找不到課程")
        if u["role"] == "teacher":
            return dict(course)
        if write: raise HTTPException(403, "只有老師可以管理課程")
        ok = c.execute("SELECT 1 FROM enrollments WHERE course_id=? AND user_id=? AND status='active'", (cid, u["id"])).fetchone()
    if not ok or course["status"] != "published": raise HTTPException(403, "你沒有這門課的修課資格")
    return dict(course)

def video_of(u, vid, write=False):
    """寫入須管理影片的主課程；讀取只要能存取任一掛載的課程即可。"""
    with db() as c:
        v = c.execute("SELECT * FROM videos WHERE id=?", (vid,)).fetchone()
        cids = [r[0] for r in c.execute("SELECT course_id FROM video_courses WHERE video_id=?", (vid,))]
    if not v: raise HTTPException(404, "找不到影片")
    if write: access(u, v["course_id"], True); return dict(v)
    err = None
    for cid in cids:
        try: access(u, cid); return dict(v)
        except HTTPException as e: err = e
    raise err or HTTPException(403, "你沒有這支影片的存取權限")

IMG_MAGIC = {".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff", ".png": b"\x89PNG", ".webp": b"RIFF"}

async def save_upload(f, max_mb, prefix="", exts=None, label="檔案"):
    """串流存檔並限制大小，超過就刪掉殘檔。"""
    ext = Path(f.filename or "").suffix.lower()
    if exts and ext not in exts: raise HTTPException(400, f"{label}格式不符，請上傳 " + "、".join(sorted(exts)))
    name = f"{prefix}{secrets.token_hex(6)}{ext}"; size = 0
    with open(DATA / "uploads" / name, "wb") as out:
        while part := await f.read(1 << 20):
            size += len(part)
            if size > max_mb * 1024 * 1024: out.close(); (DATA / "uploads" / name).unlink(missing_ok=True); raise HTTPException(400, f"{label}上限 {max_mb}MB")
            out.write(part)
    return name

async def read_image(f, max_bytes, label):
    """讀取圖片並以副檔名＋檔頭驗證是 JPEG／PNG／WebP。"""
    ext = Path(f.filename or "").suffix.lower(); data = await f.read(max_bytes + 1)
    if len(data) > max_bytes: raise HTTPException(400, f"{label}過大")
    if ext not in IMG_MAGIC or not data.startswith(IMG_MAGIC[ext]) or (ext == ".webp" and data[8:12] != b"WEBP"): raise HTTPException(400, "圖片只接受 JPEG、PNG、WebP")
    return data, ext

class Reg(BaseModel): name: str; email: str; password: str; teacher_code: str = ""
class ForgotIn(BaseModel): email: str
class ResetIn(BaseModel): email: str; code: str; password: str
class MountIn(BaseModel): course_id: int
class Login(BaseModel): email: str; password: str
class Profile(BaseModel): name: Optional[str] = None; email: Optional[str] = None; password: Optional[str] = None; current_password: str = ""
class CourseIn(BaseModel): title: str; lang: str; descr: str = ""
class CourseEdit(BaseModel): title: Optional[str] = None; descr: Optional[str] = None; status: Optional[str] = None
class Ask(BaseModel): question: str; conversation: str = ""
class EnrollIn(BaseModel): lines: str
class Watch(BaseModel): pct: float = 0
class ReportIn(BaseModel): category: str; severity: str; descr: str
class UserEdit(BaseModel): role: Optional[str] = None; active: Optional[bool] = None; name: Optional[str] = None; daily_limit: Optional[int] = None
class ReportEdit(BaseModel): status: str; note: str = ""
class Announce(BaseModel): text: str
class CourseOwnerEdit(BaseModel): owner_id: int
class TeacherReply(BaseModel): text: str
class QuizQuestionIn(BaseModel): video_id: Optional[int] = None; prompt: str; options: list[str]; correct_index: int; explanation: str
class QuizGenerateIn(BaseModel): video_id: int; count: int = 5
class QuizAutofillIn(BaseModel): video_id: int
class QuizSubmit(BaseModel): answers: dict[str, int]

@app.post("/api/register")
def register(r: Reg):
    if not REGISTRATION_ENABLED: raise HTTPException(404, "目前未開放自行註冊")
    if len(r.password) < 8: raise HTTPException(400, "密碼至少 8 個字元")
    if r.teacher_code and PUBLIC_DEMO: raise HTTPException(400, "公開展示模式不開放教師註冊")
    if r.teacher_code and r.teacher_code != TEACHER_CODE: raise HTTPException(400, "老師註冊碼錯誤")
    role = "teacher" if r.teacher_code else "student"
    try:
        with db() as c: cur = c.execute("INSERT INTO users(name,email,pw,role) VALUES(?,?,?,?)", (r.name, r.email.lower().strip(), hash_pw(r.password), role))
    except sqlite3.IntegrityError: raise HTTPException(400, "此 Email 已註冊")
    return {"token": make_token(cur.lastrowid), "name": r.name, "role": role}

@app.post("/api/login")
def login(r: Login):
    login_id = r.email.lower().strip()
    email = DEMO_ACCOUNTS.get(login_id, login_id); now = time.time()
    with db() as c:
        fails = [x[0] for x in c.execute("SELECT ts FROM login_fails WHERE email=? AND ts>? ORDER BY ts", (email, now - LOCK_SEC))]
        if len(fails) >= LOCK_FAILS:
            raise HTTPException(429, f"登入失敗次數過多，帳號暫時鎖定，請 {math.ceil((fails[-1] + LOCK_SEC - now) / 60)} 分鐘後再試")
        u = c.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
        if not u or not check_pw(r.password, u["pw"]):
            c.execute("INSERT INTO login_fails VALUES(?,?)", (email, now)); c.commit()  # 先提交，否則丟例外時會被還原
            left = LOCK_FAILS - len(fails) - 1
            raise HTTPException(401, f"帳號或密碼錯誤，還可嘗試 {left} 次" if left > 0 else "登入失敗次數過多，帳號已鎖定 15 分鐘")
        if not u["active"]: raise HTTPException(403, "此帳號已停用，請聯絡老師")
        c.execute("DELETE FROM login_fails WHERE email=?", (email,))
    log_event(u["id"], "login")
    return {"token": make_token(u["id"]), "name": u["name"], "role": u["role"]}

@app.post("/api/demo-login/{role}")
def demo_login(role: str):
    """示範用一鍵登入，只對應三個固定示範帳號。DEMO_MODE=0 時關閉。"""
    if not DEMO or role not in DEMO_ACCOUNTS: raise HTTPException(404, "未開放")
    with db() as c: u = c.execute("SELECT * FROM users WHERE email=? AND role=? AND active=1", (DEMO_ACCOUNTS[role], role)).fetchone()
    if not u: raise HTTPException(404, "找不到示範帳號，請先執行 python seed.py")
    log_event(u["id"], "login")
    return {"token": make_token(u["id"]), "name": u["name"], "role": u["role"]}

@app.post("/api/public-demo-session")
def public_demo_session():
    """公開展示只核發學生示範身分，不提供教師管理權限。"""
    if not PUBLIC_DEMO: raise HTTPException(404, "未開放")
    with db() as c:
        u = c.execute("SELECT * FROM users WHERE email=? AND role='student' AND active=1", (PUBLIC_DEMO_EMAIL,)).fetchone()
        if not u: raise HTTPException(503, "公開示範帳號尚未初始化")
        c.execute("INSERT OR IGNORE INTO enrollments(course_id,user_id,status) SELECT id,?,'active' FROM courses WHERE status='published'", (u["id"],))
    log_event(u["id"], "login")
    return {"token": make_token(u["id"]), "name": u["name"], "role": "student"}

@app.get("/api/me")
def me(u=Depends(current_user)): return {"name": u["name"], "email": u["email"], "role": u["role"], "avatar": bool(u["avatar"])}

@app.post("/api/me/avatar")
async def set_avatar(file: UploadFile = File(...), u=Depends(current_user)):
    data, ext = await read_image(file, 1 << 20, "頭像（上限 1 MiB）")
    name = f"avatar_{u['id']}_{secrets.token_hex(4)}{ext}"; (DATA / "uploads" / name).write_bytes(data)
    if u["avatar"]: (DATA / "uploads" / u["avatar"]).unlink(missing_ok=True)
    with db() as c: c.execute("UPDATE users SET avatar=? WHERE id=?", (name, u["id"]))
    return {"ok": True}

@app.get("/api/me/avatar")
def get_avatar(u=Depends(current_user)):
    """頭像只有本人登入後才能讀取。"""
    if not u["avatar"]: raise HTTPException(404)
    return FileResponse(DATA / "uploads" / u["avatar"])

@app.delete("/api/me/avatar")
def del_avatar(u=Depends(current_user)):
    if u["avatar"]: (DATA / "uploads" / u["avatar"]).unlink(missing_ok=True)
    with db() as c: c.execute("UPDATE users SET avatar='' WHERE id=?", (u["id"],))
    return {"ok": True}

def send_mail(to, subject, body):
    """設定 SMTP_HOST 等環境變數才會真的寄信；否則把內容印在主機日誌（開發用）。"""
    if not smtp_configured():
        if DEMO:
            print(f"[開發模式，未設定 SMTP] 寄給 {to}：{subject}｜{body}", flush=True)
            return
        raise RuntimeError("正式模式未設定完整 SMTP，無法寄送郵件")
    import smtplib; from email.message import EmailMessage
    m = EmailMessage(); m["To"], m["Subject"], m["From"] = to, subject, SMTP["from"] or SMTP["user"]; m.set_content(body)
    with smtplib.SMTP(SMTP["host"], int(SMTP["port"] or 587), timeout=20) as s:
        s.starttls()
        if SMTP["user"]: s.login(SMTP["user"], SMTP["pass"])
        s.send_message(m)

def code_hash(email, code): return hmac.new(SECRET, f"{email}|{code}".encode(), "sha256").hexdigest()

def smtp_configured():
    return bool(SMTP["host"] and (SMTP["from"] or SMTP["user"]))

@app.post("/api/forgot")
def forgot(r: ForgotIn, bg: BackgroundTasks):
    """寄 6 位數驗證碼（10 分鐘有效）。不論帳號是否存在都回相同訊息，避免被拿來探測帳號。"""
    email = r.email.lower().strip()
    if not DEMO and not smtp_configured():
        return {"ok": True, "message": "忘記密碼郵件服務尚未設定，請聯絡老師或系統維護者"}
    with db() as c:
        u = c.execute("SELECT active FROM users WHERE email=?", (email,)).fetchone()
        old = c.execute("SELECT ts FROM resets WHERE email=?", (email,)).fetchone()
        if u and u["active"] and not (old and time.time() - old["ts"] < 60):
            code = f"{secrets.randbelow(10**6):06d}"
            c.execute("INSERT OR REPLACE INTO resets(email,code_hash,exp,fails,ts) VALUES(?,?,?,0,?)", (email, code_hash(email, code), time.time() + 600, time.time()))
            bg.add_task(send_mail, email, "LangFlow 重設密碼驗證碼", f"你的驗證碼是 {code}，10 分鐘內有效。若不是你本人操作，請忽略這封信。")
    return {"ok": True, "message": "若此 Email 已註冊，驗證碼已寄出"}

@app.post("/api/reset")
def reset(r: ResetIn):
    email = r.email.lower().strip()
    if len(r.password) < 8: raise HTTPException(400, "新密碼至少 8 個字元")
    with db() as c:
        row = c.execute("SELECT * FROM resets WHERE email=?", (email,)).fetchone()
        if not row or row["exp"] < time.time() or row["fails"] >= 5: raise HTTPException(400, "驗證碼無效或已過期，請重新申請")
        if not hmac.compare_digest(row["code_hash"], code_hash(email, r.code.strip())):
            c.execute("UPDATE resets SET fails=fails+1 WHERE email=?", (email,)); c.commit()  # 先提交，否則丟例外時會被還原
            left = 4 - row["fails"]
            raise HTTPException(400, f"驗證碼錯誤，還可嘗試 {left} 次" if left > 0 else "驗證碼錯誤次數過多，已失效，請重新申請")
        c.execute("UPDATE users SET pw=? WHERE email=?", (hash_pw(r.password), email)); c.execute("DELETE FROM resets WHERE email=?", (email,)); c.execute("DELETE FROM login_fails WHERE email=?", (email,))
    return {"ok": True}

@app.patch("/api/me")
def edit_me(p: Profile, u=Depends(current_user)):
    if (p.email or p.password) and not check_pw(p.current_password, u["pw"]): raise HTTPException(400, "變更 Email 或密碼須輸入正確的目前密碼")
    if p.password and len(p.password) < 8: raise HTTPException(400, "新密碼至少 8 個字元")
    sets, vals = [], []
    if p.name: sets.append("name=?"); vals.append(p.name)
    if p.email: sets.append("email=?"); vals.append(p.email.lower().strip())
    if p.password: sets.append("pw=?"); vals.append(hash_pw(p.password))
    if sets:
        try:
            with db() as c: c.execute(f"UPDATE users SET {','.join(sets)} WHERE id=?", (*vals, u["id"]))
        except sqlite3.IntegrityError: raise HTTPException(400, "此 Email 已被使用")
    return {"ok": True}

# ---------- 向量與切段 ----------
STOP = set("的了嗎呢吧啊是在有和跟與或也都就要會能可以怎麼什麼哪為何如何請問這那個我你他她它？?，。、！!")
def local_embed(text, dim=512):
    """離線向量：n-gram 雜湊。英文用單字；中日文用單字＋字元 2-gram（略過常見虛詞）。"""
    v = [0.0] * dim; t = text.lower()
    chars = [ch for ch in t if not ch.isascii() and ch not in STOP and not ch.isspace()]
    toks = [(w, 1.0) for w in re.findall(r"[a-z0-9']+", t)]
    toks += [(ch, 0.6) for ch in chars] + [(t[i:i+2], 1.0) for i in range(len(t) - 1) if not t[i].isascii() and t[i:i+2].strip() and not (t[i] in STOP or t[i+1] in STOP)]
    for tok, w in toks: v[int(hashlib.md5(tok.encode()).hexdigest(), 16) % dim] += w
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]

def enable_local_embedding_fallback():
    """Persist a local-only embedding mode after Gemini embedding quota is exhausted."""
    global EMBED_MODE, EMBED_FALLBACK, MIN_SCORE
    with db() as c:
        c.execute("INSERT INTO app_config(key,value) VALUES('embedding_mode','local') ON CONFLICT(key) DO UPDATE SET value='local'")
        rows=c.execute("SELECT id,text FROM segments WHERE mode!='local' OR mode IS NULL").fetchall()
        c.executemany("UPDATE segments SET vec=?,mode='local' WHERE id=?", [(json.dumps(local_embed(r["text"])), r["id"]) for r in rows])
        c.execute("DELETE FROM faqs")
    EMBED_MODE="local"; EMBED_FALLBACK=True; MIN_SCORE=0.115

def restore_embedding_preference():
    global EMBED_MODE, EMBED_FALLBACK, MIN_SCORE
    with db() as c: row=c.execute("SELECT value FROM app_config WHERE key='embedding_mode'").fetchone()
    if row and row[0]=="local":
        EMBED_MODE="local"; EMBED_FALLBACK=True; MIN_SCORE=0.115

restore_embedding_preference()

def gemini_post(path, body):
    req = urllib.request.Request(f"https://generativelanguage.googleapis.com/v1beta/{path}", json.dumps(body).encode(), {"Content-Type": "application/json", "x-goog-api-key": GEMINI})
    return json.load(urllib.request.urlopen(req, timeout=60))

def embed(texts, mode=None, task_type=None):
    selected_mode = mode or MODE
    if EMBED_FALLBACK: return [local_embed(t) for t in texts]
    if selected_mode.startswith("gemini"):
        out = []
        for i in range(0, len(texts), 50):
            requests = []
            for t in texts[i:i+50]:
                item = {"model": "models/gemini-embedding-001", "content": {"parts": [{"text": t}]}}
                if task_type: item["taskType"] = task_type
                requests.append(item)
            try:
                r = gemini_post("models/gemini-embedding-001:batchEmbedContents", {"requests": requests})
            except urllib.error.HTTPError as ex:
                if ex.code == 429:
                    enable_local_embedding_fallback()
                    return [local_embed(t) for t in texts]
                detail = {401: "Gemini API 金鑰無效", 403: "Gemini API 金鑰沒有此模型的權限", 404: "找不到 Gemini 向量模型", 429: "Gemini 向量服務用量或頻率已達限制"}.get(ex.code, f"Gemini 向量服務暫時回應 HTTP {ex.code}")
                raise HTTPException(502, detail + "；請稍後重試。") from ex
            except (urllib.error.URLError, TimeoutError) as ex:
                raise HTTPException(502, "目前連不上 Gemini 語意檢索服務，請檢查網路後重試。") from ex
            vectors = r.get("embeddings", [])
            if len(vectors) != len(requests) or any(not e.get("values") for e in vectors):
                raise HTTPException(502, "Gemini 向量服務沒有回傳完整索引，請稍後重試。")
            out += [e["values"] for e in vectors]
        return out
    return [local_embed(t) for t in texts]

def cosine(a, b):
    d = sum(x * y for x, y in zip(a, b))
    return d / ((math.sqrt(sum(x*x for x in a)) * math.sqrt(sum(y*y for y in b))) or 1)

def chunk(cues, max_chars=220, max_sec=45):
    """把逐句字幕合併成片段：每段不超過 220 字或 45 秒。"""
    out, cur = [], None
    for s, e, t in cues:
        if cur and (len(cur[2]) + len(t) > max_chars or e - cur[0] > max_sec): out.append(tuple(cur)); cur = None
        if cur: cur[1], cur[2] = e, cur[2] + " " + t
        else: cur = [s, e, t]
    if cur: out.append(tuple(cur))
    return out

def parse_subs(text):
    def sec(x): return sum(float(v) * 60 ** i for i, v in enumerate(reversed(x.replace(",", ".").split(":"))))
    cues = []
    for block in re.split(r"\n\s*\n", text.replace("\r", "")):
        m = re.search(r"([\d:.,]+)\s*-->\s*([\d:.,]+)", block)
        if m:
            body = " ".join(l.strip() for l in block[m.end():].strip().split("\n") if l.strip())
            if body: cues.append((sec(m.group(1)), sec(m.group(2)), body))
    return cues

class YouTubeCaptionsUnavailable(Exception): pass

def youtube_transcript_api_cues(video_id, lang):
    from youtube_transcript_api import YouTubeTranscriptApi
    languages = ["ja", "en"] if lang == "ja" else ["en", "ja"]
    api = YouTubeTranscriptApi(); listing = api.list(video_id)
    try: transcript = listing.find_transcript(languages)
    except Exception:
        available = list(listing)
        if not available: raise YouTubeCaptionsUnavailable("YouTube 沒有提供可讀取的字幕")
        transcript = available[0]
    fetched = transcript.fetch()
    rows = fetched.to_raw_data() if hasattr(fetched, "to_raw_data") else list(fetched)
    cues=[]
    for row in rows:
        text=re.sub(r"\s+", " ", str(row.get("text", ""))).strip()
        start=max(0.0,float(row.get("start",0))); end=max(start+0.05,start+float(row.get("duration",0.5)))
        if text: cues.append((start,end,text))
    if not cues: raise YouTubeCaptionsUnavailable("YouTube 字幕沒有可索引的文字")
    return cues

def youtube_transcript_ytdlp_cues(video_id, lang):
    """Fallback: let yt-dlp save manual/automatic captions to a temp SRT/VTT file."""
    try: from yt_dlp import YoutubeDL
    except ModuleNotFoundError as ex: raise RuntimeError("尚未安裝 yt-dlp") from ex
    languages = ["ja", "ja.*", "en", "en.*"] if lang == "ja" else ["en", "en.*", "ja", "ja.*"]
    with tempfile.TemporaryDirectory(prefix="focusflow-captions-") as temp_dir:
        opts={"skip_download":True,"writesubtitles":True,"writeautomaticsub":True,"subtitleslangs":languages,
              "subtitlesformat":"srt/best","outtmpl":str(Path(temp_dir)/"%(id)s.%(ext)s"),"quiet":True,"no_warnings":True,"noplaylist":True}
        try:
            with YoutubeDL(opts) as ydl: ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}",download=True)
        except Exception as ex: raise RuntimeError(f"yt-dlp 字幕擷取失敗：{type(ex).__name__}") from ex
        files=[*Path(temp_dir).glob("*.srt"),*Path(temp_dir).glob("*.vtt"),*Path(temp_dir).glob("*.srv3")]
        for file in files:
            try:
                text=file.read_text(encoding="utf-8-sig",errors="ignore")
                cues=parse_subs(text)
                if cues: return cues
            except OSError: pass
    raise YouTubeCaptionsUnavailable("youtube-transcript-api 與 yt-dlp 都找不到可讀取字幕")

def youtube_transcript_cues(video_id, lang):
    """Try the transcript API first, then use yt-dlp caption extraction."""
    errors=[]
    try: return youtube_transcript_api_cues(video_id,lang), "youtube-transcript-api"
    except Exception as ex: errors.append(str(ex) or type(ex).__name__)
    try: return youtube_transcript_ytdlp_cues(video_id,lang), "yt-dlp-captions"
    except YouTubeCaptionsUnavailable as ex: raise YouTubeCaptionsUnavailable(str(ex)) from ex
    except Exception as ex: raise YouTubeCaptionsUnavailable(f"兩種字幕擷取方式都失敗（{type(ex).__name__}）；將改用音訊轉錄") from ex

def download_youtube_audio(video_id, temp_dir):
    """Fetch an audio-only stream for local transcription when captions are absent."""
    try: from yt_dlp import YoutubeDL
    except ModuleNotFoundError as ex: raise RuntimeError("缺少 yt-dlp，無法取得影片音訊") from ex
    from yt_dlp.utils import match_filter_func
    template=str(Path(temp_dir)/"audio.%(ext)s")
    opts={"format":"bestaudio/best","outtmpl":template,"noplaylist":True,"quiet":True,"no_warnings":True,
          "max_filesize":200*1024*1024,"match_filter":match_filter_func("!is_live & duration < 5400")}
    try:
        with YoutubeDL(opts) as ydl: info=ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}",download=True)
        candidates=[Path(temp_dir)/f"audio.{info.get('ext','')}"]
        requested=info.get("requested_downloads") or []
        candidates.extend(Path(row["filepath"]) for row in requested if row.get("filepath"))
        for path in candidates:
            if path.is_file() and path.stat().st_size <= 200*1024*1024: return path
        raise RuntimeError("yt-dlp 沒有產生可用的音訊檔")
    except Exception as ex:
        if isinstance(ex,RuntimeError): raise
        raise RuntimeError(f"無法取得 YouTube 音訊：{type(ex).__name__}") from ex

def process_youtube_video(video_id):
    """Caption-first YouTube ingestion; use local Whisper only when both caption sources fail."""
    with db() as c:
        video=c.execute("SELECT v.youtube_id,v.title,v.course_id,c.lang,c.owner FROM videos v JOIN courses c ON c.id=v.course_id WHERE v.id=?",(video_id,)).fetchone()
    if not video: return
    try:
        try: cues,source=youtube_transcript_cues(video["youtube_id"],video["lang"])
        except YouTubeCaptionsUnavailable:
            with tempfile.TemporaryDirectory(prefix="focusflow-audio-") as temp_dir:
                audio=download_youtube_audio(video["youtube_id"],temp_dir)
                cues=transcribe(audio); source="faster-whisper"
                if not cues: raise RuntimeError("影片沒有辨識到語音內容")
                text=cues_to_srt(cues)
        else: text=cues_to_srt(cues)
        with db() as c: c.execute("UPDATE videos SET source_subs=?,status='queued',error='' WHERE id=?",(text,video_id))
        process_video(video_id,None,text)
        with db() as c: result=c.execute("SELECT status,error FROM videos WHERE id=?",(video_id,)).fetchone()
        if result and result["status"]=="completed": log_event(video["owner"],"youtube_transcript_imported",video["course_id"],video_id)
    except Exception as ex:
        message=str(ex)[:200]
        with db() as c: c.execute("UPDATE videos SET status='failed',error=? WHERE id=?",(message,video_id))
        notify([video["owner"]],f"影片「{video['title']}」字幕匯入失敗：{message}")

def cues_to_srt(cues):
    def stamp(value):
        ms = max(0, round(float(value) * 1000))
        hours, ms = divmod(ms, 3_600_000); minutes, ms = divmod(ms, 60_000); seconds, ms = divmod(ms, 1000)
        return f"{hours:02}:{minutes:02}:{seconds:02},{ms:03}"
    return "\n\n".join(f"{i}\n{stamp(start)} --> {stamp(end)}\n{text}" for i,(start,end,text) in enumerate(cues,1))

def transcribe(path):
    """語音轉文字：語言自動偵測，才能處理「中文講解夾英日文例句」。"""
    from faster_whisper import WhisperModel
    segs, _ = WhisperModel(os.getenv("WHISPER_MODEL", "small"), device="cpu", compute_type="int8").transcribe(str(path), language=None, vad_filter=True)
    return [(s.start, s.end, s.text.strip()) for s in segs if s.text.strip()]

def store_segments(video_id, cues):
    parts = chunk(cues)
    vecs = embed([p[2] for p in parts], EMBED_MODE, "RETRIEVAL_DOCUMENT" if MODE == "gemini" else None)
    with db() as c:
        c.execute("DELETE FROM segments WHERE video_id=?", (video_id,))
        c.executemany("INSERT INTO segments(video_id,start,end,text,vec,mode) VALUES(?,?,?,?,?,?)", [(video_id, p[0], p[1], p[2], json.dumps(v), EMBED_MODE) for p, v in zip(parts, vecs)])
    return len(parts)

def clear_faq(cid):
    with db() as c: c.execute("DELETE FROM faqs WHERE course_id=?", (cid,))

def notify(user_ids, text):
    with db() as c: c.executemany("INSERT INTO notifications(user_id,text,read,ts) VALUES(?,?,0,?)", [(i, text, time.time()) for i in user_ids])

def log_event(actor_id, event, course_id=0, resource_id=0):
    with db() as c: c.execute("INSERT INTO event_log(actor_id,event,course_id,resource_id,ts) VALUES(?,?,?,?,?)", (actor_id, event, course_id or 0, resource_id or 0, time.time()))

def youtube_configured():
    return all(YT.values())

def youtube_access_token():
    if not youtube_configured(): raise RuntimeError("尚未設定 YouTube OAuth 憑證")
    data = urllib.parse.urlencode({"client_id": YT["client_id"], "client_secret": YT["client_secret"], "refresh_token": YT["refresh_token"], "grant_type": "refresh_token"}).encode()
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=data, headers={"Content-Type": "application/x-www-form-urlencoded"})
    try: return json.load(urllib.request.urlopen(req, timeout=30))["access_token"]
    except Exception as ex: raise RuntimeError(f"YouTube OAuth 更新失敗：{ex}") from ex

def youtube_upload(path, title, description="", privacy="unlisted"):
    """用 Refresh Token 取得短效權杖，再以 YouTube resumable upload 傳影片。"""
    if not youtube_configured(): return ""
    path = Path(path)
    if not path.is_file(): raise RuntimeError("找不到要上傳的影片檔")
    token = youtube_access_token(); mime = mimetypes.guess_type(path.name)[0] or "video/mp4"
    meta = {"snippet": {"title": (title or path.stem)[:100], "description": (description or "")[:5000]}, "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}}
    init = urllib.request.Request("https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status", data=json.dumps(meta).encode(), headers={"Authorization": "Bearer " + token, "Content-Type": "application/json; charset=UTF-8", "X-Upload-Content-Type": mime, "X-Upload-Content-Length": str(path.stat().st_size)}, method="POST")
    try:
        with urllib.request.urlopen(init, timeout=60) as response: loc = response.headers.get("Location")
        if not loc: raise RuntimeError("YouTube 沒有回傳續傳網址")
        parsed = urllib.parse.urlsplit(loc); conn = http.client.HTTPSConnection(parsed.hostname, timeout=1200)
        conn.putrequest("PUT", urllib.parse.urlunsplit(("", "", parsed.path, parsed.query, "")))
        conn.putheader("Authorization", "Bearer " + token); conn.putheader("Content-Type", mime); conn.putheader("Content-Length", str(path.stat().st_size)); conn.endheaders()
        with path.open("rb") as f:
            while chunk := f.read(1024 * 1024): conn.send(chunk)
        response = conn.getresponse(); raw = response.read(); conn.close()
        if response.status not in (200, 201): raise RuntimeError(f"YouTube 上傳失敗（HTTP {response.status}）：{raw[:500].decode(errors='replace')}")
        return json.loads(raw)["id"]
    except Exception as ex:
        if isinstance(ex, RuntimeError): raise
        detail = getattr(ex, "read", lambda: b"")()
        raise RuntimeError(f"YouTube 上傳失敗：{detail[:500].decode(errors='replace') or ex}") from ex

def youtube_set_privacy(video_id, privacy):
    if not video_id or not youtube_configured(): return
    payload = json.dumps({"id": video_id, "status": {"privacyStatus": privacy}}).encode()
    req = urllib.request.Request("https://www.googleapis.com/youtube/v3/videos?part=status", data=payload, headers={"Authorization": "Bearer " + youtube_access_token(), "Content-Type": "application/json"}, method="PUT")
    try: urllib.request.urlopen(req, timeout=60).read()
    except Exception as ex: raise RuntimeError(f"無法將 YouTube 影片設為 {privacy}：{ex}") from ex

def upload_lesson_youtube(video_id):
    with db() as c: v = c.execute("SELECT id,title,file,youtube_id,course_id FROM videos WHERE id=?", (video_id,)).fetchone()
    if not v or not v["file"] or v["youtube_id"] or not youtube_configured(): return
    with db() as c: c.execute("UPDATE videos SET youtube_status='uploading',youtube_error='' WHERE id=?", (video_id,))
    try:
        yid = youtube_upload(DATA / "uploads" / v["file"], v["title"], f"課程影片：{v['title']}", "unlisted")
        with db() as c: c.execute("UPDATE videos SET youtube_id=?,youtube_status='uploaded',youtube_error='',youtube_managed=1 WHERE id=?", (yid, video_id))
        log_event(0, "youtube_lesson_uploaded", v["course_id"], video_id)
    except Exception as ex:
        with db() as c: c.execute("UPDATE videos SET youtube_status='failed',youtube_error=? WHERE id=?", (str(ex)[:500], video_id))
        with db() as c: owner = c.execute("SELECT owner FROM courses WHERE id=?", (v["course_id"],)).fetchone()
        if owner: notify([owner[0]], f"影片「{v['title']}」已完成索引，但 YouTube 上傳失敗：{str(ex)[:120]}")

def process_video(video_id, path, subs):
    def setst(s, e=""):
        with db() as c: c.execute("UPDATE videos SET status=?, error=? WHERE id=?", (s, e, video_id))
    with db() as c:
        v = c.execute("SELECT v.title, v.course_id, c.owner FROM videos v JOIN courses c ON c.id=v.course_id WHERE v.id=?", (video_id,)).fetchone()
        cids = [r[0] for r in c.execute("SELECT course_id FROM video_courses WHERE video_id=?", (video_id,))]
    if not v: return
    setst("processing")
    try:
        for cid in cids: clear_faq(cid)  # 重試或重新處理期間，不使用可能引用舊索引的快取答案
        cues = parse_subs(subs) if subs else transcribe(path)
        if not cues: raise ValueError("沒有辨識到任何內容")
        store_segments(video_id, cues); setst("completed")
        upload_lesson_youtube(video_id)
        with db() as c:
            cids = [r[0] for r in c.execute("SELECT course_id FROM video_courses WHERE video_id=?", (video_id,))]
            sids = {r[0] for r in c.execute(f"SELECT user_id FROM enrollments WHERE status='active' AND course_id IN ({','.join('?'*len(cids))})", cids)} if cids else set()
        for cid in cids: clear_faq(cid)
        notify(sorted(sids), f"影片「{v['title']}」已處理完成，可以開始提問了")
        for cid in cids:
            with db() as c: owner=c.execute("SELECT owner FROM courses WHERE id=?", (cid,)).fetchone()
            if owner: auto_fill_quiz_bank(cid, video_id, owner[0])
    except ModuleNotFoundError:
        setst("failed", "未安裝語音辨識套件，請上傳 .srt／.vtt 字幕檔，或安裝 faster-whisper"); notify([v["owner"]], f"影片「{v['title']}」處理失敗")
    except Exception as ex:
        setst("failed", str(ex)[:200]); notify([v["owner"]], f"影片「{v['title']}」處理失敗")

# ---------- 課程管理 ----------
@app.get("/api/courses")
def list_courses(u=Depends(current_user)):
    base = """SELECT c.*, (SELECT COUNT(*) FROM video_courses vc JOIN videos v ON v.id=vc.video_id WHERE vc.course_id=c.id AND v.status='completed') AS videos,
              (SELECT COUNT(*) FROM enrollments e WHERE e.course_id=c.id AND e.status='active') AS students FROM courses c"""
    with db() as c:
        if u["role"] == "teacher": rows = c.execute(base + " ORDER BY CASE WHEN c.id=7 THEN 0 ELSE 1 END, c.id")
        else: rows = c.execute(base + " JOIN enrollments en ON en.course_id=c.id AND en.user_id=? AND en.status='active' WHERE c.status='published' ORDER BY CASE WHEN c.id=7 THEN 0 ELSE 1 END, c.id", (u["id"],))
        return [dict(r) for r in rows]

@app.post("/api/courses")
def create_course(r: CourseIn, u=Depends(teacher_only)):
    if r.lang not in LANGS: raise HTTPException(400, "目前只支援英文 (en) 與日文 (ja)")
    if not r.title.strip(): raise HTTPException(400, "請輸入課程名稱")
    with db() as c: cur = c.execute("INSERT INTO courses(title,lang,descr,owner,status) VALUES(?,?,?,?,'draft')", (r.title.strip(), r.lang, r.descr, u["id"]))
    return {"id": cur.lastrowid}

@app.patch("/api/courses/{cid}")
def edit_course(cid: int, r: CourseEdit, u=Depends(staff)):
    access(u, cid, True)
    if r.status and r.status not in ("draft", "published", "archived"): raise HTTPException(400, "狀態只能是 draft、published、archived")
    with db() as c:
        for col, val in (("title", r.title), ("descr", r.descr), ("status", r.status)):
            if val is not None: c.execute(f"UPDATE courses SET {col}=? WHERE id=?", (val, cid))
    return {"ok": True}

@app.delete("/api/courses/{cid}")
def delete_course(cid: int, u=Depends(staff)):
    access(u, cid, True)
    with db() as c: videos = c.execute("SELECT id,youtube_id,youtube_managed FROM videos WHERE course_id=?", (cid,)).fetchall()
    for v in videos:
        with db() as c: shared = c.execute("SELECT 1 FROM video_courses WHERE video_id=? AND course_id!=?", (v["id"], cid)).fetchone()
        if not shared and v["youtube_id"] and v["youtube_managed"]:
            if not youtube_configured(): raise HTTPException(503, "刪除此課程前需設定 YouTube OAuth，才能將已上傳影片轉為私人")
            youtube_set_privacy(v["youtube_id"], "private")
    with db() as c:
        for v in c.execute("SELECT id, file, youtube_id, youtube_managed FROM videos WHERE course_id=?", (cid,)).fetchall():
            others = [r[0] for r in c.execute("SELECT course_id FROM video_courses WHERE video_id=? AND course_id!=?", (v["id"], cid))]
            if others: c.execute("UPDATE videos SET course_id=? WHERE id=?", (others[0], v["id"]))  # 影片還掛在其他課程，移交主課程而不刪除
            else:
                c.execute("DELETE FROM segments WHERE video_id=?", (v["id"],)); c.execute("DELETE FROM watch WHERE video_id=?", (v["id"],))
                if v["file"]: (DATA / "uploads" / v["file"]).unlink(missing_ok=True)
        for sh in c.execute("SELECT video FROM shorts WHERE course_id=?", (cid,)).fetchall():
            if sh["video"]: (DATA / "uploads" / sh["video"]).unlink(missing_ok=True)
        c.execute("DELETE FROM videos WHERE course_id=?", (cid,)); c.execute("DELETE FROM video_courses WHERE course_id=?", (cid,))
        for t in ("enrollments", "faqs", "questions", "teacher_replies", "quiz_attempts", "quiz_questions", "shorts"): c.execute(f"DELETE FROM {t} WHERE course_id=?", (cid,))
        c.execute("DELETE FROM courses WHERE id=?", (cid,))
    return {"ok": True}

@app.delete("/api/courses/{cid}/faq")
def wipe_faq(cid: int, u=Depends(staff)): access(u, cid, True); clear_faq(cid); return {"ok": True}

# ---------- 修課名單 ----------
@app.get("/api/courses/{cid}/enrollments")
def enrollments(cid: int, u=Depends(staff)):
    access(u, cid, True)
    with db() as c:
        return [dict(r) for r in c.execute("""SELECT u.id, u.name, u.email, e.status FROM enrollments e JOIN users u ON u.id=e.user_id WHERE e.course_id=? ORDER BY u.email""", (cid,))]

@app.post("/api/courses/{cid}/enroll")
def enroll(cid: int, r: EnrollIn, u=Depends(staff)):
    """每行一位：email 或 email,學號。尚無帳號者以學號當初始密碼建立學生帳號；單次最多 200 筆。"""
    access(u, cid, True)
    lines = [l.strip() for l in r.lines.splitlines() if l.strip()]
    if len(lines) > 200: raise HTTPException(400, "單次最多匯入 200 筆")
    added, created, skipped = 0, 0, []
    with db() as c:
        for line in lines:
            parts = re.split(r"[,\t ]+", line, maxsplit=1); email = parts[0]; sid = parts[1] if len(parts) > 1 else ""
            email = email.lower()
            if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email): skipped.append({"line": line, "reason": "Email 格式不正確"}); continue
            usr = c.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
            if not usr:
                if len(sid.strip()) < 8: skipped.append({"line": line, "reason": "尚無帳號，需提供至少 8 碼學號當初始密碼"}); continue
                uid = c.execute("INSERT INTO users(name,email,pw,role) VALUES(?,?,?,'student')", (email.split("@")[0], email, hash_pw(sid.strip()))).lastrowid; created += 1
            elif usr["role"] != "student": skipped.append({"line": line, "reason": "此帳號不是學生"}); continue
            else: uid = usr["id"]
            c.execute("INSERT INTO enrollments(course_id,user_id,status) VALUES(?,?, 'active') ON CONFLICT(course_id,user_id) DO UPDATE SET status='active'", (cid, uid)); added += 1
    return {"added": added, "created": created, "skipped": skipped}

@app.post("/api/courses/{cid}/revoke/{uid}")
def revoke(cid: int, uid: int, u=Depends(staff)):
    access(u, cid, True)
    with db() as c:
        c.execute("UPDATE enrollments SET status='revoked' WHERE course_id=? AND user_id=?", (cid, uid))
        c.execute("UPDATE line_accounts SET current_course_id=0,conversation='' WHERE user_id=? AND current_course_id=?", (uid, cid))
    return {"ok": True}

# ---------- 影片 ----------
@app.get("/api/courses/{cid}/videos")
def list_videos(cid: int, u=Depends(current_user)):
    access(u, cid)
    with db() as c:
        rows = c.execute("""SELECT v.id, v.title, v.status, v.error, v.youtube_id, v.youtube_status, v.youtube_error, v.source_subs, v.batch_id, v.course_id AS primary_course, (v.file!='') AS has_file,
            COALESCE((SELECT completed FROM watch w WHERE w.video_id=v.id AND w.user_id=?),0) AS completed,
            (SELECT COUNT(*) FROM watch w WHERE w.video_id=v.id AND w.completed=1) AS done_count
            FROM videos v JOIN video_courses vc ON vc.video_id=v.id WHERE vc.course_id=? ORDER BY v.id""", (u["id"], cid)).fetchall()
        rows = [dict(r) | {"demo_subtitle": str(r["source_subs"] or "").startswith("demo:"),
                           "has_transcript": bool(r["status"] == "completed" and not str(r["source_subs"] or "").startswith("demo:") and c.execute("SELECT 1 FROM segments WHERE video_id=? LIMIT 1", (r["id"],)).fetchone())} for r in rows]
    return [r | {"has_file": bool(r["has_file"]), "mounted": r["primary_course"] != cid} for r in rows]

def yt_id(url):
    m = re.search(r"(?:v=|youtu\.be/|embed/)([\w-]{11})", url or ""); return m.group(1) if m else ""

def new_video(cid, title, fname, ytid, batch=0, source_subs=""):
    with db() as c:
        vid = c.execute("INSERT INTO videos(course_id,title,file,youtube_id,status,error,batch_id,source_subs) VALUES(?,?,?,?,?,?,?,?)", (cid, title, fname, ytid, "queued", "", batch, source_subs)).lastrowid
        c.execute("INSERT INTO video_courses VALUES(?,?)", (vid, cid))
    return vid

@app.post("/api/courses/{cid}/videos")
async def add_video(cid: int, bg: BackgroundTasks, title: str = Form(...), youtube_url: str = Form(""),
                    video: Optional[UploadFile] = File(None), subtitle: Optional[UploadFile] = File(None), u=Depends(staff)):
    access(u, cid, True); fname = ""
    has_video = bool(video and video.filename); has_youtube = bool(youtube_url.strip())
    if has_video and has_youtube: raise HTTPException(400, "影片檔與 YouTube 連結請擇一提供")
    ytid = yt_id(youtube_url) if has_youtube else ""
    if has_youtube and not ytid: raise HTTPException(400, "YouTube 連結格式不正確")
    if not has_video and not has_youtube: raise HTTPException(400, "請上傳影片檔，或提供 YouTube 連結與字幕檔")
    if has_youtube and not (subtitle and subtitle.filename): raise HTTPException(400, "YouTube 連結目前需要搭配 .srt 或 .vtt 字幕檔")
    subs = ""
    if subtitle and subtitle.filename:
        raw_subs = await subtitle.read((5 << 20) + 1)
        if len(raw_subs) > (5 << 20): raise HTTPException(400, "字幕檔上限 5 MiB")
        subs = raw_subs.decode("utf-8-sig", "ignore")
    if has_video: fname = await save_upload(video, 500, label="單支影片")
    if ytid:
        with db() as c:
            if c.execute("SELECT 1 FROM videos v JOIN video_courses vc ON vc.video_id=v.id WHERE vc.course_id=? AND v.youtube_id=?", (cid, ytid)).fetchone(): raise HTTPException(400, "這門課已加入相同的 YouTube 影片")
    vid = new_video(cid, title, fname, ytid, source_subs=subs)
    bg.add_task(process_video, vid, DATA / "uploads" / fname, subs)
    return {"id": vid}

@app.post("/api/courses/{cid}/batches")
async def add_batch(cid: int, bg: BackgroundTasks, files: list[UploadFile] = File(...), subtitles: list[UploadFile] = File(default=[]), u=Depends(staff)):
    """一次最多 10 支。字幕檔以「檔名（不含副檔名）相同」對應到影片；單支失敗不影響其他支。"""
    access(u, cid, True); files = [f for f in files if f.filename]
    if not files: raise HTTPException(400, "請選擇影片檔")
    if len(files) > BATCH_MAX: raise HTTPException(400, f"一次最多 {BATCH_MAX} 支影片")
    subs = {}
    for f in subtitles:
        if not f.filename: continue
        raw_subs = await f.read((5 << 20) + 1)
        if len(raw_subs) > (5 << 20): raise HTTPException(400, f"字幕檔「{f.filename}」超過 5 MiB")
        subs[Path(f.filename).stem] = raw_subs.decode("utf-8-sig", "ignore")
    with db() as c: bid = c.execute("INSERT INTO batches(course_id,user_id,ts) VALUES(?,?,?)", (cid, u["id"], time.time())).lastrowid
    items = []
    for f in files:
        stem = Path(f.filename).stem
        try: fname = await save_upload(f, 500, label=f"「{f.filename}」")
        except HTTPException as ex: items.append({"title": stem, "ok": False, "error": ex.detail}); continue  # 這支失敗，其他照常處理
        source_subs = subs.get(stem, "")
        vid = new_video(cid, stem, fname, "", bid, source_subs); bg.add_task(process_video, vid, DATA / "uploads" / fname, source_subs); items.append({"id": vid, "title": stem, "ok": True})
    return {"batch": bid, "items": items}

@app.get("/api/courses/{cid}/batches")
def list_batches(cid: int, u=Depends(staff)):
    access(u, cid, True)
    with db() as c:
        out = []
        for b in c.execute("SELECT * FROM batches WHERE course_id=? ORDER BY id DESC LIMIT 10", (cid,)).fetchall():
            vs = [dict(r) for r in c.execute("SELECT id, title, status, error FROM videos WHERE batch_id=?", (b["id"],))]
            out.append({"id": b["id"], "ts": b["ts"], "videos": vs, "completed": sum(v["status"] == "completed" for v in vs), "failed": sum(v["status"] == "failed" for v in vs), "pending": sum(v["status"] in ("queued", "processing") for v in vs)})
    return out

@app.get("/api/videos/{vid}/mounts")
def mounts(vid: int, u=Depends(staff)):
    v = video_of(u, vid, True)
    with db() as c: return [dict(r) | {"primary": r["id"] == v["course_id"]} for r in c.execute("SELECT c.id, c.title FROM video_courses vc JOIN courses c ON c.id=vc.course_id WHERE vc.video_id=?", (vid,))]

@app.post("/api/videos/{vid}/mount")
def mount(vid: int, m: MountIn, u=Depends(staff)):
    """把既有影片掛載到另一門自己可管理的課程；不複製影片與逐字稿，兩門課共用。"""
    video_of(u, vid, True); access(u, m.course_id, True)
    with db() as c: c.execute("INSERT OR IGNORE INTO video_courses VALUES(?,?)", (vid, m.course_id))
    clear_faq(m.course_id); return {"ok": True}

@app.delete("/api/videos/{vid}/mount/{cid}")
def unmount(vid: int, cid: int, u=Depends(staff)):
    v = video_of(u, vid, True)
    if cid == v["course_id"]: raise HTTPException(400, "主課程不能解除掛載，要移除請改為刪除影片")
    with db() as c:
        c.execute("DELETE FROM video_courses WHERE video_id=? AND course_id=?", (vid, cid))
        c.execute("UPDATE quiz_questions SET active=0 WHERE video_id=? AND course_id=? AND active=1", (vid, cid))
    clear_faq(cid); return {"ok": True}  # 解除掛載不刪除影片本身

@app.post("/api/videos/{vid}/subtitles")
async def replace_video_subtitles(vid: int, bg: BackgroundTasks, subtitle: UploadFile = File(...), u=Depends(staff)):
    """Attach the actual captions for an existing YouTube lesson; these become Q&A/script evidence."""
    v = video_of(u, vid, True)
    if not v["youtube_id"]:
        raise HTTPException(400, "此功能用於已連結 YouTube 的影片；本機影片可重新上傳影片與字幕。")
    if Path(subtitle.filename or "").suffix.lower() not in (".srt", ".vtt"):
        raise HTTPException(400, "請上傳 .srt 或 .vtt 字幕檔")
    raw = await subtitle.read((5 << 20) + 1)
    if len(raw) > (5 << 20):
        raise HTTPException(400, "字幕檔上限 5 MiB")
    text = raw.decode("utf-8-sig", "ignore")
    cues = parse_subs(text)
    if not cues:
        raise HTTPException(400, "字幕檔沒有可讀取的時間碼與文字")
    with db() as c:
        c.execute("UPDATE videos SET source_subs=?,status='queued',error='' WHERE id=?", (text, vid))
    bg.add_task(process_video, vid, None, text)
    return {"ok": True, "cue_count": len(cues), "status": "queued"}

@app.post("/api/videos/{vid}/youtube-transcript")
def import_youtube_transcript(vid: int, bg: BackgroundTasks, u=Depends(staff)):
    """Queue caption-first import, with local Whisper fallback if the video has no captions."""
    v = video_of(u, vid, True)
    if not v["youtube_id"]: raise HTTPException(400, "這支影片沒有 YouTube 連結")
    with db() as c: c.execute("UPDATE videos SET status='queued',error='' WHERE id=?", (vid,))
    bg.add_task(process_youtube_video, vid)
    return {"ok": True, "status": "queued", "strategy": "YouTube 字幕 → yt-dlp 字幕 → 本機 faster-whisper"}

@app.post("/api/videos/{vid}/retry")
def retry(vid: int, bg: BackgroundTasks, u=Depends(staff)):
    v = video_of(u, vid, True)
    if v["status"] != "failed": raise HTTPException(400, "只有失敗的影片可以重試")
    if v["youtube_id"] and not v["file"]:
        with db() as c: c.execute("UPDATE videos SET status='queued',error='' WHERE id=?", (vid,))
        if v.get("source_subs") and not str(v["source_subs"]).startswith("demo:"):
            bg.add_task(process_video, vid, None, v["source_subs"])
            return {"ok": True, "retry": "reindex_existing_transcript"}
        bg.add_task(process_youtube_video, vid); return {"ok": True}
    bg.add_task(process_video, vid, DATA / "uploads" / v["file"], v.get("source_subs") or ""); return {"ok": True}

@app.delete("/api/videos/{vid}")
def delete_video(vid: int, u=Depends(staff)):
    v = video_of(u, vid, True)
    if v["youtube_id"] and v["youtube_managed"]:
        if not youtube_configured(): raise HTTPException(503, "刪除此影片前需設定 YouTube OAuth，才能將已上傳影片轉為私人")
        youtube_set_privacy(v["youtube_id"], "private")
    with db() as c:
        cids = [r[0] for r in c.execute("SELECT course_id FROM video_courses WHERE video_id=?", (vid,))]
        c.execute("UPDATE quiz_questions SET active=0 WHERE video_id=? AND active=1", (vid,))
        for t in ("segments", "watch"): c.execute(f"DELETE FROM {t} WHERE video_id=?", (vid,))
        c.execute("DELETE FROM video_courses WHERE video_id=?", (vid,)); c.execute("DELETE FROM videos WHERE id=?", (vid,))
    if v["file"]: (DATA / "uploads" / v["file"]).unlink(missing_ok=True)
    for cid in cids: clear_faq(cid)  # 所有掛載過的課程快取都要清
    return {"ok": True}

@app.post("/api/videos/{vid}/youtube/retry")
def retry_youtube_upload(vid: int, bg: BackgroundTasks, u=Depends(staff)):
    v = video_of(u, vid, True)
    if not youtube_configured(): raise HTTPException(503, "尚未設定 YouTube OAuth 憑證")
    if v["status"] != "completed" or not v["file"]: raise HTTPException(400, "只有已完成索引的本機影片可以上傳 YouTube")
    if v["youtube_id"]: raise HTTPException(400, "這支影片已經有 YouTube 連結")
    bg.add_task(upload_lesson_youtube, vid); return {"ok": True}

@app.get("/media/{vid}")
def media(vid: int, u=Depends(current_user)):
    v = video_of(u, vid)
    if not v["file"]: raise HTTPException(404)
    return FileResponse(DATA / "uploads" / v["file"])

@app.post("/api/videos/{vid}/watch")
def watch(vid: int, w: Watch, u=Depends(need("student"))):
    video_of(u, vid); pct = max(0.0, min(100.0, w.pct))
    with db() as c:
        c.execute("INSERT INTO watch(user_id,video_id,pct,completed) VALUES(?,?,?,?) ON CONFLICT(user_id,video_id) DO UPDATE SET pct=MAX(pct,excluded.pct), completed=MAX(completed,excluded.completed)", (u["id"], vid, pct, int(pct >= 80)))
        return {"completed": bool(c.execute("SELECT completed FROM watch WHERE user_id=? AND video_id=?", (u["id"], vid)).fetchone()[0])}

@app.post("/api/videos/{vid}/open")
def log_video_open(vid: int, u=Depends(current_user)):
    v = video_of(u, vid)
    log_event(u["id"], "video_open", v["course_id"], vid)
    return {"ok": True}

# ---------- 問答 ----------
def retrieve(cid, question, k=4, query_vectors=None):
    with db() as c:
        rows = c.execute("""SELECT s.*, v.title, v.youtube_id, v.source_subs, (v.file != '') AS has_file FROM segments s JOIN videos v ON v.id=s.video_id JOIN video_courses vc ON vc.video_id=v.id WHERE vc.course_id=? AND v.status='completed' AND v.source_subs NOT LIKE 'demo:%'""", (cid,)).fetchall()
    query_vectors = query_vectors or {}
    qv = {m: query_vectors[m] if m in query_vectors else embed([question], m, "QUESTION_ANSWERING" if m == "gemini_qa_v2" else None)[0] for m in {r["mode"] for r in rows}}
    scored = sorted(((cosine(qv[r["mode"]], json.loads(r["vec"])), r) for r in rows), key=lambda x: -x[0])
    return [{"video_id": r["video_id"], "title": r["title"], "start": r["start"], "end": r["end"], "text": r["text"], "score": round(s, 3), "youtube_id": r["youtube_id"], "has_file": bool(r["has_file"]), "demo_subtitle": str(r["source_subs"] or "").startswith("demo:")} for s, r in scored[:k]]

def generate(question, hits, lang, turns):
    if GEMINI:
        ctx = "\n".join(f"[{i+1}] ({h['title']} {int(h['start'])}s) {h['text']}" for i, h in enumerate(hits))
        past = "".join(f"學生：{q}\n助教：{a}\n" for q, a in turns)
        topic_titles = " ".join(str(h.get("title", "")) for h in hits)
        preposition_topic = lang == "en" and re.search(r"in\s*[・,/，、]\s*on\s*[・,/，、]\s*at", topic_titles, re.I)
        topic_instruction = (
            "這題屬於時間介係詞 in/on/at 比較。先講判斷規則，不要先摘要課程或堆片語：at + 精確時間點（at 7:30）；on + 星期／日期（on Monday）；in + 月份、年份、季節或較長時段（in July, in 2026, in the morning）。可補充 at night、on time（準時）與 in time（來得及）作例外／片語。用繁體中文、分點、例子簡短。一般文法規則可直接說明；不要假稱影片有教到未出現在引用片段中的內容。\n"
            if preposition_topic else ""
        )
        prompt = (f"你是{LANGS[lang]}課的助教。先理解學生口語、同義詞、錯字或不完整句子背後真正想問的概念。回答第一句直接說重點；若問詞語差異，逐項說明各自的使用時機並配例句，不要只重述課程預告或列無關片語。\n"
                  f"用容易理解的繁體中文，外語例句保留原文。教材片段用 [1]、[2] 標引用；若一般知識有助於說明規則，可清楚標為『一般用法』，不要說成老師在影片中講過。材料只支持部分影片細節時，回答有依據的部分並指出限制；完全無法回答核心問題時才說『資料不足』。不要輸出任何網址、YouTube 連結或 Markdown 超連結，來源由介面提供。\n"
                  f"{topic_instruction}\n課堂內容：\n{ctx}\n\n先前對話：\n{past or '（無）'}\n學生問題：{question}")
        try:
            response = gemini_post(f"models/{GEMINI_MODEL}:generateContent", {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.2, "maxOutputTokens": 512}})
        except urllib.error.HTTPError as ex:
            detail = {401: "Gemini API 金鑰無效", 403: "Gemini API 金鑰沒有此模型的權限", 404: "找不到設定的 Gemini 回答模型", 429: "Gemini API 用量或頻率已達限制"}.get(ex.code, f"Gemini 回答服務暫時回應 HTTP {ex.code}")
            raise HTTPException(502, detail + "；請稍後重試。") from ex
        except (urllib.error.URLError, TimeoutError) as ex:
            raise HTTPException(502, "目前連不上 Gemini 回答服務，請檢查網路後重試。") from ex
        candidates = response.get("candidates", [])
        parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
        answer = "\n".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
        if not answer:
            raise HTTPException(502, "Gemini 沒有產生可用的回答；請稍後重試，提問額度不會因此扣除。")
        answer = re.sub(r"\[([^\]]+)\]\(https?://[^)]+\)", r"\1", answer)
        answer = re.sub(r"(?:https?://|www\.)\S+", "", answer)
        answer = re.sub(r"[ \t]+\n", "\n", answer)
        return answer.strip()
    return "根據老師的講解：" + hits[0]["text"]  # 離線模式：直接引用最相關的片段

@app.post("/api/courses/{cid}/ask")
def ask(cid: int, a: Ask, u=Depends(current_user)):
    return answer_question(cid, a, u)

def time_preposition_comparison(course, question):
    title = str(course.get("title", "")).lower()
    q = question.lower()
    is_time_preposition_course = "時間介係詞" in title or ("in" in title and "on" in title and "at" in title and "介係詞" in title)
    asks_for_comparison = bool(re.search(r"差異|差別|區分|怎麼分|如何分|使用時機|分別|用法", q))
    if not is_time_preposition_course or not asks_for_comparison:
        return None
    return (
        "一般文法整理：先判斷你說的是哪一種時間。\n"
        "• at：精確時刻或時間點，例如 at 7:30（七點半）、at noon（中午）。\n"
        "• on：特定的一天或日期，例如 on Monday（星期一）、on June 5（6月5日）；也說 on Monday morning。\n"
        "• in：較長的時間範圍，例如 in July（七月）、in 2026（2026年）、in winter（冬天）、in the morning（早上）。\n"
        "判斷口訣：at 看時刻點，on 看哪一天，in 看一段較長的期間。例外記 at night。\n"
        "另外兩個固定片語：on time = 準時；in time = 及時、還來得及。"
    )

def answer_question(cid, a, u):
    course = access(u, cid); q = a.question.strip()
    if not q: raise HTTPException(400, "請輸入問題")
    if len(q) > 50: raise HTTPException(400, "問題請在 50 字以內")
    conv = a.conversation or secrets.token_hex(4)
    day_start = time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d"))
    with db() as c:
        if a.conversation and not c.execute("SELECT 1 FROM questions WHERE user_id=? AND course_id=? AND conv=? LIMIT 1", (u["id"], cid, conv)).fetchone():
            conv = secrets.token_hex(4)
        used = c.execute("SELECT COUNT(*) FROM questions WHERE user_id=? AND ts>=?", (u["id"], day_start)).fetchone()[0]
        turns = [(r["q"], r["answer"]) for r in c.execute("SELECT q,answer FROM questions WHERE user_id=? AND course_id=? AND conv=? AND refused=0 ORDER BY id DESC LIMIT 2", (u["id"], cid, conv))][::-1] if a.conversation else []
        has_real_transcript = c.execute("""SELECT 1 FROM segments s JOIN videos v ON v.id=s.video_id JOIN video_courses vc ON vc.video_id=v.id
            WHERE vc.course_id=? AND v.status='completed' AND v.source_subs NOT LIKE 'demo:%' LIMIT 1""", (cid,)).fetchone()
    user_limit = daily_limit_for(u)
    if u["role"] == "student" and used >= user_limit: raise HTTPException(429, f"今日提問已達上限（{user_limit} 題），明天再來")
    m0 = time.mktime(time.strptime(time.strftime("%Y-%m-01"), "%Y-%m-%d"))
    with db() as c:
        mine = c.execute("SELECT COUNT(*) FROM questions WHERE user_id=? AND ts>=?", (u["id"], m0)).fetchone()[0]
        site = c.execute("SELECT COUNT(*) FROM questions WHERE ts>=?", (m0,)).fetchone()[0]
    if mine >= USER_MONTHLY: raise HTTPException(429, f"你本月的提問額度已用完（{USER_MONTHLY} 題）")
    if site >= SITE_MONTHLY: raise HTTPException(429, "全站本月的提問額度已達上限，請下個月再試或聯絡系統維護者")
    if not has_real_transcript:
        is_greeting = bool(re.fullmatch(r"(嗨|哈囉|你好|您好|hi|hello)[！!。\s]*", q, re.I))
        answer = ("嗨！這門課目前還沒有影片實際字幕，我可以先記下這段對話；等老師匯入 YouTube 字幕或上傳 .srt／.vtt 後，就能依影片內容回答問題。"
                  if is_greeting else "這門課目前只有示範字幕，尚未匯入影片實際字幕或語音逐字稿。你的問題和回覆已保存在對話中；請老師匯入 YouTube 字幕或上傳對應的 .srt／.vtt，完成索引後再依影片內容回答。")
        with db() as c:
            c.execute("INSERT INTO questions(user_id,course_id,q,answer,refused,ts,conv,sources) VALUES(?,?,?,?,?,?,?,?)",
                      (u["id"], cid, q, answer, int(not is_greeting), time.time(), conv, "[]"))
        log_event(u["id"], "question_refused" if not is_greeting else "question", cid)
        return {"answer": answer, "refused": not is_greeting, "cached": False, "sources": [], "remaining": max(0, user_limit-used-1), "conversation": conv}
    remaining = max(0, user_limit - used - 1)
    fixed_answer = time_preposition_comparison(course, q)
    if fixed_answer:
        with db() as c:
            c.execute("INSERT INTO questions(user_id,course_id,q,answer,refused,ts,conv,sources) VALUES(?,?,?,?,?,?,?,?)",
                      (u["id"], cid, q, fixed_answer, 0, time.time(), conv, "[]"))
        log_event(u["id"], "question", cid)
        return {"answer": fixed_answer, "refused": False, "cached": False, "sources": [], "remaining": remaining, "conversation": conv}
    def log(ans, refused, sources=None):
        with db() as c: c.execute("INSERT INTO questions(user_id,course_id,q,answer,refused,ts,conv,sources) VALUES(?,?,?,?,?,?,?,?)", (u["id"], cid, q, ans, int(refused), time.time(), conv, json.dumps(sources or [], ensure_ascii=False)))
    qvec = None
    if not turns:  # 無對話歷史才查 FAQ 快取
        qvec = embed([q], EMBED_MODE, "QUESTION_ANSWERING" if MODE == "gemini" else None)[0]
        with db() as c: faqs = c.execute("SELECT * FROM faqs WHERE course_id=? AND mode=?", (cid, EMBED_MODE)).fetchall()
        best = max(((cosine(qvec, json.loads(f["vec"])), f) for f in faqs), key=lambda x: x[0], default=(0, None))
        if best[1] is not None and best[0] >= FAQ_SCORE:
            cached_sources = json.loads(best[1]["sources"] or "[]")
            log(best[1]["answer"], False, cached_sources)
            log_event(u["id"], "question", cid)
            return {"answer": best[1]["answer"], "refused": False, "cached": True, "sources": cached_sources, "remaining": remaining, "conversation": conv}
    # 首輪的 FAQ 查詢向量可直接共用，避免為同一問題多呼叫一次 Gemini Embeddings。
    query_vectors = {EMBED_MODE: qvec} if qvec is not None else None
    hits = [h for h in retrieve(cid, q, query_vectors=query_vectors) if h["score"] >= MIN_SCORE]
    if not hits and turns and FOLLOWUP.search(q):  # 只有「那 eat 呢」這類追問才帶上前一題再查，避免無關新問題沾到前文
        hits = [h for h in retrieve(cid, turns[-1][0] + " " + q) if h["score"] >= MIN_SCORE]
    if not hits: ans, refused = "資料不足：老師的課程內容裡找不到這個問題的依據。", True
    else:
        ans = generate(q, hits, course["lang"], turns)
        refused = re.sub(r"^[\s「『*_#]+", "", ans).startswith("資料不足")
        if refused: hits = []
    log(ans, refused, hits)
    log_event(u["id"], "question_refused" if refused else "question", cid)
    if not refused and qvec is not None:
        with db() as c: c.execute("INSERT INTO faqs(course_id,q,vec,mode,answer,sources,ts) VALUES(?,?,?,?,?,?,?)", (cid, q, json.dumps(qvec), EMBED_MODE, ans, json.dumps(hits), time.time()))
    return {"answer": ans, "refused": refused, "cached": False, "sources": hits, "remaining": remaining, "conversation": conv}

@app.get("/api/courses/{cid}/history")
def history(cid: int, u=Depends(current_user)):
    access(u, cid)
    with db() as c: return [dict(r) for r in c.execute("SELECT q,answer,refused,ts FROM questions WHERE user_id=? AND course_id=? ORDER BY id DESC LIMIT 20", (u["id"], cid))]

@app.get("/api/courses/{cid}/conversations")
def conversations(cid: int, u=Depends(current_user)):
    access(u, cid)
    with db() as c:
        return [dict(r) for r in c.execute("""SELECT conv, MAX(ts) AS updated_at, COUNT(*) AS turns,
            (SELECT q FROM questions first_q WHERE first_q.user_id=? AND first_q.course_id=? AND first_q.conv=q.conv ORDER BY first_q.id LIMIT 1) AS preview
            FROM questions q WHERE user_id=? AND course_id=? AND conv!='' GROUP BY conv ORDER BY updated_at DESC LIMIT 50""",
            (u["id"], cid, u["id"], cid))]

@app.get("/api/courses/{cid}/conversations/{conv}")
def conversation_history(cid: int, conv: str, u=Depends(current_user)):
    access(u, cid)
    with db() as c:
        rows = c.execute("SELECT q,answer,refused,ts,sources FROM questions WHERE user_id=? AND course_id=? AND conv=? ORDER BY id", (u["id"], cid, conv)).fetchall()
        replies = c.execute("SELECT tr.text,tr.ts,u.name FROM teacher_replies tr JOIN users u ON u.id=tr.teacher_id WHERE tr.user_id=? AND tr.course_id=? AND tr.conv=?", (u["id"], cid, conv)).fetchall()
    if not rows: raise HTTPException(404, "找不到這段對話")
    result = []
    for row in rows:
        item = dict(row)
        try: item["sources"] = json.loads(item["sources"] or "[]")
        except (TypeError, json.JSONDecodeError): item["sources"] = []
        result.extend([{"kind":"student_question","text":item["q"],"ts":item["ts"]},
                       {"kind":"ai_answer","answer":item["answer"],"refused":item["refused"],"sources":item["sources"],"ts":item["ts"]}])
    result.extend({"kind":"teacher_reply","text":r["text"],"teacher":r["name"],"ts":r["ts"]} for r in replies)
    return sorted(result, key=lambda x: x["ts"])

@app.get("/api/courses/{cid}/teacher-conversations")
def teacher_conversations(cid: int, u=Depends(teacher_only)):
    access(u, cid, True)
    with db() as c:
        rows = c.execute("""SELECT q.user_id,q.conv,
            MAX(MAX(q.ts),COALESCE((SELECT MAX(r.ts) FROM teacher_replies r WHERE r.user_id=q.user_id AND r.course_id=q.course_id AND r.conv=q.conv),0)) AS updated_at,
            COUNT(*) AS turns,u.name,u.email,
            (SELECT q2.q FROM questions q2 WHERE q2.user_id=q.user_id AND q2.course_id=q.course_id AND q2.conv=q.conv ORDER BY q2.id LIMIT 1) AS preview,
            (SELECT COUNT(*) FROM teacher_replies r WHERE r.user_id=q.user_id AND r.course_id=q.course_id AND r.conv=q.conv) AS replies
            FROM questions q JOIN users u ON u.id=q.user_id WHERE q.course_id=? AND q.conv!='' AND u.role='student'
            GROUP BY q.user_id,q.conv ORDER BY updated_at DESC LIMIT 100""", (cid,)).fetchall()
    return [dict(r) for r in rows]

@app.get("/api/courses/{cid}/teacher-conversations/{uid}/{conv}")
def teacher_conversation(cid: int, uid: int, conv: str, u=Depends(teacher_only)):
    access(u, cid, True)
    with db() as c:
        exists = c.execute("SELECT 1 FROM questions q JOIN users u ON u.id=q.user_id WHERE q.user_id=? AND q.course_id=? AND q.conv=? AND u.role='student' LIMIT 1", (uid,cid,conv)).fetchone()
        rows = c.execute("SELECT q.q,q.answer,q.refused,q.ts,q.sources FROM questions q JOIN users u ON u.id=q.user_id WHERE q.user_id=? AND q.course_id=? AND q.conv=? AND u.role='student' ORDER BY q.id", (uid,cid,conv)).fetchall()
        replies = c.execute("SELECT tr.text,tr.ts,u.name FROM teacher_replies tr JOIN users u ON u.id=tr.teacher_id WHERE tr.user_id=? AND tr.course_id=? AND tr.conv=?", (uid,cid,conv)).fetchall()
    if not exists: raise HTTPException(404,"找不到這段對話")
    result=[]
    for row in rows:
        item=dict(row)
        try: item["sources"]=json.loads(item["sources"] or "[]")
        except (TypeError,json.JSONDecodeError): item["sources"]=[]
        result.extend([{"kind":"student_question","text":item["q"],"ts":item["ts"]},
                       {"kind":"ai_answer","answer":item["answer"],"refused":item["refused"],"sources":item["sources"],"ts":item["ts"]}])
    result.extend({"kind":"teacher_reply","text":r["text"],"teacher":r["name"],"ts":r["ts"]} for r in replies)
    return sorted(result,key=lambda x:x["ts"])

@app.post("/api/courses/{cid}/teacher-conversations/{uid}/{conv}/reply")
def teacher_reply(cid: int, uid: int, conv: str, r: TeacherReply, u=Depends(teacher_only)):
    access(u,cid,True); text=r.text.strip()
    if not text or len(text)>1000: raise HTTPException(400,"回覆請輸入 1 到 1000 字")
    with db() as c:
        if not c.execute("SELECT 1 FROM questions q JOIN users u ON u.id=q.user_id WHERE q.user_id=? AND q.course_id=? AND q.conv=? AND u.role='student' LIMIT 1",(uid,cid,conv)).fetchone(): raise HTTPException(404,"找不到這段對話")
        c.execute("INSERT INTO teacher_replies(user_id,course_id,conv,teacher_id,text,ts) VALUES(?,?,?,?,?,?)",(uid,cid,conv,u["id"],text,time.time()))
    notify([uid],"老師已回覆你的課程對話")
    return {"ok":True}

# ---------- 通知與問題回報 ----------
@app.get("/api/notifications")
def notifications(u=Depends(current_user)):
    with db() as c:
        rows = [dict(r) for r in c.execute("SELECT id,text,read,ts FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 50", (u["id"],))]
    return {"items": rows, "unread": sum(1 for r in rows if not r["read"])}

@app.post("/api/notifications/read")
def read_notifications(id: Optional[int] = None, u=Depends(current_user)):
    with db() as c:
        if id: c.execute("UPDATE notifications SET read=1 WHERE id=? AND user_id=?", (id, u["id"]))
        else: c.execute("UPDATE notifications SET read=1 WHERE user_id=?", (u["id"],))
    return {"ok": True}

# ---------- LINE Bot：一次性綁定、切換修課與課程問答 ----------
def line_configured(): return bool(LINE["secret"] and LINE["token"])

def line_api(path, payload):
    if not line_configured(): raise RuntimeError("尚未設定 LINE Messaging API 憑證")
    req = urllib.request.Request("https://api.line.me/v2/bot/" + path, data=json.dumps(payload, ensure_ascii=False).encode(), headers={"Authorization": "Bearer " + LINE["token"], "Content-Type": "application/json"})
    try: return urllib.request.urlopen(req, timeout=20).read()
    except Exception as ex:
        body = getattr(ex, "read", lambda: b"")()
        raise RuntimeError(f"LINE API 呼叫失敗：{body[:300].decode(errors='replace') or ex}") from ex

def line_reply(reply_token, text, courses=None):
    message = {"type": "text", "text": str(text)[:4900]}
    if courses:
        message["quickReply"] = {"items": [{"type": "action", "action": {"type": "postback", "label": c["title"][:20], "data": f"course_id={c['id']}", "displayText": c["title"]}} for c in courses[:13]]}
    line_api("message/reply", {"replyToken": reply_token, "messages": [message]})

def line_signature_ok(body, signature):
    if not LINE["secret"] or not signature: return False
    expected = base64.b64encode(hmac.new(LINE["secret"].encode(), body, hashlib.sha256).digest()).decode()
    return hmac.compare_digest(expected, signature)

def process_line_event(event):
    event_id = event.get("webhookEventId")
    if event_id:
        with db() as c:
            try: c.execute("INSERT INTO line_events(event_id,ts) VALUES(?,?)", (event_id, time.time()))
            except sqlite3.IntegrityError: return  # LINE redelivery 不重複扣提問額度
    token = event.get("replyToken", "")
    source = event.get("source", {}); line_uid = source.get("userId", "")
    if not token or not line_uid: return
    msg = event.get("message", {})
    text = (msg.get("text", "") if msg.get("type") == "text" else "").strip()
    if event.get("type") == "postback": text = event.get("postback", {}).get("data", "")
    try:
        with db() as c: bound = c.execute("SELECT la.*,u.active,u.role FROM line_accounts la JOIN users u ON u.id=la.user_id WHERE la.line_user_id=?", (line_uid,)).fetchone()
        if re.fullmatch(r"[0-9A-F]{8}", text.upper()):
            code_hash_value = hmac.new(SECRET, text.upper().encode(), "sha256").hexdigest()
            with db() as c: row = c.execute("SELECT user_id FROM line_bind_codes WHERE code_hash=? AND exp>?", (code_hash_value, time.time())).fetchone()
            if row:
                with db() as c:
                    c.execute("DELETE FROM line_bind_codes WHERE code_hash=?", (code_hash_value,))
                    c.execute("DELETE FROM line_accounts WHERE user_id=? OR line_user_id=?", (row["user_id"], line_uid))
                    c.execute("INSERT INTO line_accounts(line_user_id,user_id,current_course_id,conversation,bound_at) VALUES(?,?,0,'',?) ON CONFLICT(line_user_id) DO UPDATE SET user_id=excluded.user_id,current_course_id=0,conversation='',bound_at=excluded.bound_at", (line_uid, row["user_id"], time.time()))
                log_event(row["user_id"], "line_bind")
                line_reply(token, "帳號綁定成功。輸入「切換課程」選擇課程後，就可以提問。")
            elif bound:
                line_reply(token, "這組綁定碼已使用或已過期；目前 LINE 帳號仍維持原綁定。若要重新綁定，請在網站產生新的綁定碼。")
            else:
                line_reply(token, "綁定碼無效或已過期。請在網站重新產生綁定碼，再直接傳送新的 8 碼代碼。")
            return
        if not bound:
            line_reply(token, "請先在 LangFlow 網站的「LINE 提問」頁產生綁定碼，再直接傳送 8 碼代碼；不需要先傳其他訊息。")
            return
        if not bound["active"] or bound["role"] != "student":
            line_reply(token, "此帳號目前無法使用課程問答，請聯絡老師。"); return
        if text == "解除綁定":
            with db() as c: c.execute("DELETE FROM line_accounts WHERE line_user_id=?", (line_uid,))
            line_reply(token, "已解除 LINE 綁定。"); return
        with db() as c:
            courses = [dict(r) for r in c.execute("""SELECT c.id,c.title FROM courses c JOIN enrollments e ON e.course_id=c.id
                WHERE e.user_id=? AND e.status='active' AND c.status='published'
                ORDER BY CASE WHEN c.id=7 THEN 0 ELSE 1 END, c.title""", (bound["user_id"],))]
        if text == "切換課程":
            if not courses: line_reply(token, "目前沒有可提問的已發布課程，請確認課程已加入影片與字幕。"); return
            line_reply(token, "請選擇課程；若清單沒有顯示，請輸入完整課程名稱：", courses); return
        chosen = None
        if text.startswith("course_id="):
            try: chosen = next((c for c in courses if c["id"] == int(text.split("=", 1)[1])), None)
            except ValueError: pass
        else: chosen = next((c for c in courses if c["title"] == text), None)
        if chosen:
            with db() as c:
                has_video = c.execute("SELECT EXISTS(SELECT 1 FROM video_courses vc JOIN videos v ON v.id=vc.video_id WHERE vc.course_id=? AND v.status!='failed')", (chosen["id"],)).fetchone()[0]
            if not has_video:
                line_reply(token, f"課程「{chosen['title']}」尚未加入影片，暫時無法提問。")
                return
            with db() as c: c.execute("UPDATE line_accounts SET current_course_id=?,conversation=? WHERE line_user_id=?", (chosen["id"], secrets.token_hex(4), line_uid))
            line_reply(token, f"目前課程已切換為「{chosen['title']}」。直接輸入問題即可提問。\n也可以輸入「切換課程」更換課程。"); return
        if text == "切換課程" or not text:
            line_reply(token, "請輸入課程問題，或輸入「切換課程」。"); return
        course = next((c for c in courses if c["id"] == bound["current_course_id"]), None)
        if not course:
            line_reply(token, "尚未選擇提問課程。輸入「切換課程」開始選擇。"); return
        with db() as c: user = c.execute("SELECT * FROM users WHERE id=?", (bound["user_id"],)).fetchone()
        result = answer_question(course["id"], Ask(question=text, conversation=bound["conversation"]), dict(user))
        with db() as c: c.execute("UPDATE line_accounts SET conversation=? WHERE line_user_id=?", (result["conversation"], line_uid))
        answer_lines = result["answer"].splitlines()
        # LINE answers stay focused on the explanation: omit trailing source/video
        # recommendations and their timestamp references, while retaining inline citations.
        while answer_lines:
            while answer_lines and not answer_lines[-1].strip(): answer_lines.pop()
            if answer_lines and re.match(r"^\s*\[\d+\]\s+\S", answer_lines[-1]): answer_lines.pop()
            else: break
        answer = "\n".join(answer_lines).rstrip()
        answer = re.sub(r"(?im)^\s*(?:推薦影片|推薦影片來源|影片來源|來源影片)\s*[:：].*$", "", answer).rstrip()
        line_reply(token, answer)
    except HTTPException as ex:
        try: line_reply(token, f"{ex.detail}")
        except Exception: pass
    except Exception as ex:
        try: line_reply(token, f"目前無法完成提問：{str(ex)[:250]}")
        except Exception: pass

@app.get("/api/line/status")
def line_status(u=Depends(need("student"))):
    if not line_configured(): return {"configured": False, "linked": False, "basic_id": LINE["basic_id"]}
    with db() as c: r = c.execute("SELECT bound_at FROM line_accounts WHERE user_id=?", (u["id"],)).fetchone()
    return {"configured": True, "linked": bool(r), "bound_at": r["bound_at"] if r else None, "basic_id": LINE["basic_id"]}

@app.post("/api/line/code")
def create_line_code(u=Depends(need("student"))):
    if not line_configured(): raise HTTPException(503, "尚未設定 LINE Messaging API，請聯絡系統維護者")
    code = secrets.token_hex(4).upper(); digest = hmac.new(SECRET, code.encode(), "sha256").hexdigest()
    with db() as c:
        c.execute("DELETE FROM line_bind_codes WHERE user_id=?", (u["id"],))
        c.execute("INSERT INTO line_bind_codes(code_hash,user_id,exp) VALUES(?,?,?)", (digest, u["id"], time.time() + 600))
    return {"code": code, "expires_in": 600, "basic_id": LINE["basic_id"]}

@app.delete("/api/line/bind")
def delete_line_binding(u=Depends(need("student"))):
    with db() as c: c.execute("DELETE FROM line_accounts WHERE user_id=?", (u["id"],)); c.execute("DELETE FROM line_bind_codes WHERE user_id=?", (u["id"],))
    return {"ok": True}

@app.post("/api/line/webhook")
async def line_webhook(request: Request, bg: BackgroundTasks, x_line_signature: str = Header(default="")):
    if not line_configured(): raise HTTPException(503, "LINE Messaging API 尚未設定")
    body = await request.body()
    if not line_signature_ok(body, x_line_signature): raise HTTPException(401, "LINE 簽章驗證失敗")
    try: events = json.loads(body).get("events", [])
    except json.JSONDecodeError: raise HTTPException(400, "Webhook JSON 格式錯誤")
    for event in events: bg.add_task(process_line_event, event)
    return {"ok": True}

@app.post("/api/reports")
async def report(category: str = Form(...), severity: str = Form(...), descr: str = Form(...), images: list[UploadFile] = File(default=[]), u=Depends(need("student", "teacher"))):
    images = [i for i in images if i.filename]
    if severity not in ("低", "中", "高") or not descr.strip(): raise HTTPException(400, "請填寫類別、影響程度與描述")
    if len(images) > 3: raise HTTPException(400, "最多上傳 3 張截圖")
    blobs = [await read_image(i, 10 << 20, "截圖（每張上限 10 MiB）") for i in images]  # 先全部驗證，通過才寫檔
    names = []
    for data, ext in blobs:
        name = f"report_{secrets.token_hex(6)}{ext}"; (DATA / "uploads" / name).write_bytes(data); names.append(name)
    with db() as c: c.execute("INSERT INTO reports(user_id,category,severity,descr,ts,images) VALUES(?,?,?,?,?,?)", (u["id"], category, severity, descr.strip(), time.time(), json.dumps(names)))
    return {"ok": True}

@app.get("/api/reports/{rid}/image/{i}")
def report_image(rid: int, i: int, u=Depends(current_user)):
    with db() as c: r = c.execute("SELECT * FROM reports WHERE id=?", (rid,)).fetchone()
    if not r or (u["role"] != "teacher" and r["user_id"] != u["id"]): raise HTTPException(404, "找不到截圖")
    names = json.loads(r["images"])
    if not 0 <= i < len(names): raise HTTPException(404, "找不到截圖")
    return FileResponse(DATA / "uploads" / names[i])

# ---------- 儀表板 ----------
@app.get("/api/dashboard")
def dashboard(u=Depends(current_user)):
    """依角色提供不同儀表板：學生看學習進度，教師看課程狀況及全站管理統計。"""
    now = time.time(); courses = list_courses(u)
    day_start = time.mktime(time.strptime(time.strftime("%Y-%m-%d"), "%Y-%m-%d"))
    with db() as c:
        if u["role"] == "student":
            for co in courses:
                co["done"] = c.execute("SELECT COUNT(*) FROM watch w JOIN video_courses vc ON vc.video_id=w.video_id WHERE vc.course_id=? AND w.user_id=? AND w.completed=1", (co["id"], u["id"])).fetchone()[0]
            used = c.execute("SELECT COUNT(*) FROM questions WHERE user_id=? AND ts>=?", (u["id"], day_start)).fetchone()[0]
            total_questions = c.execute("SELECT COUNT(*) FROM questions WHERE user_id=?", (u["id"],)).fetchone()[0]
            weekly_questions = c.execute("SELECT COUNT(*) FROM questions WHERE user_id=? AND ts>=?", (u["id"], now - 7 * 86400)).fetchone()[0]
            available_videos = sum(co["videos"] for co in courses)
            completed_videos = sum(co["done"] for co in courses)
            completion_rate = round(100 * completed_videos / available_videos, 1) if available_videos else 0
            recent = [dict(r) for r in c.execute("SELECT q, refused, ts FROM questions WHERE user_id=? ORDER BY id DESC LIMIT 5", (u["id"],))]
            unread = c.execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND read=0", (u["id"],)).fetchone()[0]
            return {"role": "student", "courses": courses, "remaining_today": max(0, daily_limit_for(u) - used), "recent": recent, "unread": unread,
                    "weekly_questions": weekly_questions, "total_questions": total_questions, "completion_rate": completion_rate}
        for co in courses:
            co["q7"] = c.execute("SELECT COUNT(*) FROM questions WHERE course_id=? AND ts>?", (co["id"], now - 7 * 86400)).fetchone()[0]
            co["refused7"] = c.execute("SELECT COUNT(*) FROM questions WHERE course_id=? AND refused=1 AND ts>?", (co["id"], now - 7 * 86400)).fetchone()[0]
            co["quiz_count"] = c.execute("SELECT COUNT(*) FROM quiz_questions WHERE course_id=? AND active=1", (co["id"],)).fetchone()[0]
            co["failed"] = c.execute("SELECT COUNT(*) FROM videos v JOIN video_courses vc ON vc.video_id=v.id WHERE vc.course_id=? AND v.status='failed'", (co["id"],)).fetchone()[0]
        course_ids = [co["id"] for co in courses]
        placeholders = ",".join("?" for _ in course_ids)
        segment_count = c.execute(f"SELECT COUNT(DISTINCT s.id) FROM segments s JOIN video_courses vc ON vc.video_id=s.video_id WHERE vc.course_id IN ({placeholders})", course_ids).fetchone()[0] if course_ids else 0
        citation_counts = {}
        if course_ids:
            rows = c.execute(f"SELECT sources FROM questions WHERE refused=0 AND course_id IN ({placeholders})", course_ids).fetchall()
            for row in rows:
                try: sources = json.loads(row["sources"] or "[]")
                except (TypeError, json.JSONDecodeError): sources = []
                for source in sources if isinstance(sources, list) else []:
                    video_id = source.get("video_id") if isinstance(source, dict) else None
                    if isinstance(video_id, int): citation_counts[video_id] = citation_counts.get(video_id, 0) + 1
        popular_videos = []
        if citation_counts:
            marks = ",".join("?" for _ in citation_counts)
            video_rows = c.execute(f"SELECT id,title FROM videos WHERE id IN ({marks})", list(citation_counts)).fetchall()
            titles = {row["id"]: row["title"] for row in video_rows}
            popular_videos = [{"video_id": vid, "title": titles.get(vid, "已移除的影片"), "citations": count}
                              for vid, count in sorted(citation_counts.items(), key=lambda item: (-item[1], titles.get(item[0], "")))[:3]]
    return {"role": u["role"], "courses": courses,
            "overview": {"course_count": len(courses), "segment_count": segment_count, "popular_videos": popular_videos}}

# ---------- 學習飛輪：學生提問 → 選題 → 凍結證據 → 腳本 → 製作 → 審核 → 上架 ----------
class ShortGen(BaseModel): question: str
class ShortEdit(BaseModel): script: dict
class ShortReview(BaseModel): approve: bool; note: str = ""
class ShortRegenerate(BaseModel): feedback: str

def clean_script(s, n):
    """驗證腳本結構，且每段分鏡都必須引用有效的來源片段編號（1～n）。"""
    if not isinstance(s, dict): raise ValueError("腳本格式不正確")
    out = {k: str(s.get(k, "")).strip() for k in ("title", "hook", "cta")}
    if not all(out.values()): raise ValueError("標題、開場與結尾都不能空白")
    scenes = s.get("scenes")
    if not isinstance(scenes, list) or not 1 <= len(scenes) <= 6: raise ValueError("分鏡需要 1 到 6 段")
    out["scenes"] = []
    for sc in scenes:
        text = str(sc.get("narration", "")).strip() if isinstance(sc, dict) else ""
        cites = sc.get("cite") if isinstance(sc, dict) else None
        if not text or len(text) > 300: raise ValueError("每段旁白需有內容且不超過 300 字")
        if not isinstance(cites, list) or not cites or any(type(i) is not int or not 1 <= i <= n for i in cites):
            raise ValueError(f"每段分鏡都必須引用有效的來源片段（編號 1～{n}）")
        supplement = sc.get("ai_supplement", False)
        if type(supplement) is not bool: raise ValueError("AI 補充標記格式不正確")
        out["scenes"].append({"narration": text, "cite": sorted(set(cites)), "ai_supplement": supplement})
    return out

def make_script(question, ev, lang):
    """用凍結的證據產生腳本。Gemini 的輸出必須通過引用驗證，否則退回範本。"""
    if GEMINI:
        ctx = "\n".join(f"[{i+1}] ({h['title']} {int(h['start'])}s) {h['text']}" for i, h in enumerate(ev))
        prompt = (f"你是{LANGS[lang]}課的短影音編劇。請把課堂重點改寫成自然、好懂、能直接口播的教學腳本；不要照抄字幕或只把原文切段。\n"
                  f"可以超出字幕原句，新增相關的教學解釋、對比例句或練習，讓學生更容易理解。凡不是教材直接內容的補充，都要在 narration 開頭標示『AI補充：』並將 ai_supplement 設為 true，留給老師審核；教材改寫則設為 false。\n"
                  f"輸出 JSON：{{\"title\":\"\",\"hook\":\"\",\"scenes\":[{{\"narration\":\"\",\"cite\":[1],\"ai_supplement\":false}}],\"cta\":\"\"}}，scenes 3～4 段，cite 是支持該重點的教材片段編號。\n\n課堂內容：\n{ctx}\n\n學生問題：{question}")
        try: return request_script_json(prompt, len(ev)), "gemini"
        except HTTPException: raise
        except urllib.error.HTTPError as ex:
            detail = {401: "Gemini API 金鑰無效", 403: "Gemini API 金鑰沒有此模型的權限", 404: "找不到設定的 Gemini 回答模型", 429: "Gemini API 用量或頻率已達限制"}.get(ex.code, f"Gemini 腳本服務暫時回應 HTTP {ex.code}")
            raise HTTPException(502, detail + "；沒有建立腳本。請稍後重試。") from ex
        except (urllib.error.URLError, TimeoutError) as ex:
            raise HTTPException(502, "目前連不上 Gemini 腳本服務；沒有建立腳本，請檢查網路後重試。") from ex
        except Exception as ex:
            raise HTTPException(502, "Gemini 腳本回應無法使用；沒有建立腳本，請稍後重試。") from ex
    first = ev[0]
    tpl = {"title": f"一分鐘搞懂：{question}", "hook": f"很多同學都問過：{question}",
           "scenes": [{"narration": h["text"][:140], "cite": [i + 1]} for i, h in enumerate(ev)],
           "cta": f"完整講解請看《{first['title']}》{fmt_t(first['start'])} 開始的段落"}
    return clean_script(tpl, len(ev)), "template"

def regenerate_script(question, ev, lang, current, feedback):
    if not GEMINI: raise HTTPException(503, "依回饋重新生成需要設定 GEMINI_API_KEY；目前可手動編輯並保存新版本")
    ctx = "\n".join(f"[{i+1}] ({h['title']} {int(h['start'])}s) {h['text']}" for i, h in enumerate(ev))
    prompt = (f"你是{LANGS[lang]}課的短影音編劇。必須依教師回饋對原腳本做實質修改，不可只把原句拆段、換標點或原樣重排。用繁體中文，外語例句保留原文。\n"
              f"可重組教學順序、用自己的話解釋概念、補上教學說明；也可使用一般語言教學知識新增相關例句、對比例句或練習。凡不是教材直接內容的補充，都要在 narration 開頭標示『AI補充：』並將 ai_supplement 設為 true，讓老師上架前審核；教材改寫則設為 false。每段 cite 列出最相關的課堂參考片段。\n"
              f"若教師要求列出重點，請在旁白中實際列出重點，不要只重述來源句。輸出 JSON：{{\"title\":\"\",\"hook\":\"\",\"scenes\":[{{\"narration\":\"\",\"cite\":[1],\"ai_supplement\":false}}],\"cta\":\"\"}}。\n"
              f"原腳本：{json.dumps(current, ensure_ascii=False)}\n教師回饋：{feedback}\n課堂證據：\n{ctx}")
    try:
        return request_script_json(prompt, len(ev))
    except urllib.error.HTTPError as ex:
        messages = {400: "Gemini 拒絕了腳本格式設定", 401: "Gemini API 金鑰無效", 403: "Gemini API 金鑰沒有此模型的權限", 404: "找不到設定的 Gemini 模型", 429: "Gemini API 用量或頻率已達限制"}
        detail = messages.get(ex.code, f"Gemini API 暫時回應 HTTP {ex.code}")
        raise HTTPException(502, f"{detail}；沒有新增版本。可手動編輯，或稍後再試。") from ex
    except urllib.error.URLError as ex:
        raise HTTPException(502, "目前連不上 Gemini；沒有新增版本。請檢查網路，或手動編輯腳本。") from ex
    except (json.JSONDecodeError, ValueError, KeyError, IndexError, TypeError) as ex:
        raise HTTPException(502, "Gemini 回傳的腳本格式不完整或引用不正確，這次沒有新增版本。請重試，或用「編輯腳本」手動修改。") from ex
    except Exception as ex:
        raise HTTPException(502, "Gemini 目前無法完成重新生成，這次沒有新增版本。請稍後重試，或用「編輯腳本」手動修改。") from ex

def request_script_json(prompt, evidence_count):
    schema = {
        "type": "object",
        "properties": {
            "title": {"type": "string"}, "hook": {"type": "string"},
            "scenes": {"type": "array", "items": {"type": "object", "properties": {
                "narration": {"type": "string"}, "cite": {"type": "array", "items": {"type": "integer"}},
                "ai_supplement": {"type": "boolean"},
            }, "required": ["narration", "cite", "ai_supplement"]}},
            "cta": {"type": "string"},
        },
        "required": ["title", "hook", "scenes", "cta"],
    }
    response = gemini_post(f"models/{GEMINI_MODEL}:generateContent", {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "responseJsonSchema": schema},
    })
    raw = response["candidates"][0]["content"]["parts"][0]["text"].strip()
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.I).strip()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        # Be tolerant of a short explanation wrapped around an otherwise valid JSON object.
        start = raw.find("{"); depth = 0; quoted = False; escaped = False; end = -1
        for i in range(start, len(raw)) if start >= 0 else ():
            ch = raw[i]
            if quoted:
                if escaped: escaped = False
                elif ch == "\\": escaped = True
                elif ch == '"': quoted = False
            elif ch == '"': quoted = True
            elif ch == "{": depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0: end = i + 1; break
        if end < 0: raise
        data = json.loads(raw[start:end])
    return clean_script(data, evidence_count)

def fmt_t(sec): return f"{int(sec)//60}:{int(sec)%60:02d}"

def question_key(value):
    return unicodedata.normalize("NFKC", " ".join(str(value or "").split())).casefold()

def script_key(value):
    if isinstance(value, dict) and isinstance(value.get("scenes"), list):
        value = dict(value)
        value["scenes"] = [dict(scene, ai_supplement=scene.get("ai_supplement", False)) if isinstance(scene, dict) else scene for scene in value["scenes"]]
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))

def cluster_questions(items, top=5):
    """把相似的問題合併，依「問的學生人數、次數」排序。items: [(問題, user_id)]"""
    freq = {}
    for q, uid in items:
        f = freq.setdefault(q.strip(), [0, set()]); f[0] += 1; f[1].add(uid)
    qs = sorted(freq, key=lambda x: -freq[x][0])[:60]
    groups = []
    for q, v in zip(qs, embed(qs) if qs else []):
        for g in groups:
            if cosine(v, g["vec"]) >= CLUSTER: g["count"] += freq[q][0]; g["users"] |= freq[q][1]; break
        else: groups.append({"question": q, "vec": v, "count": freq[q][0], "users": set(freq[q][1])})
    groups.sort(key=lambda g: (-len(g["users"]), -g["count"]))
    return [{"question": g["question"], "count": g["count"], "students": len(g["users"])} for g in groups[:top]]

def short_of(u, sid, write=False):
    with db() as c: r = c.execute("SELECT * FROM shorts WHERE id=?", (sid,)).fetchone()
    if not r: raise HTTPException(404, "找不到短影音")
    access(u, r["course_id"], write)
    if u["role"] == "student" and r["status"] != "published": raise HTTPException(403, "這支短影音尚未上架")
    return dict(r)

def short_out(r):
    with db() as c: versions = [dict(v) for v in c.execute("SELECT id,version,feedback,ts FROM short_versions WHERE short_id=? ORDER BY version DESC", (r["id"],))]
    return {"id": r["id"], "question": r["question"], "script": json.loads(r["script"]), "evidence": json.loads(r["evidence"]), "status": r["status"],
            "has_video": bool(r["video"]), "note": r["note"], "generator": r["generator"], "versions": versions,
            "youtube_id": r["youtube_id"], "youtube_status": r["youtube_status"]}

def upload_short_youtube(short_id):
    with db() as c: sh = c.execute("SELECT id,course_id,question,script,video,youtube_id,creator FROM shorts WHERE id=?", (short_id,)).fetchone()
    if not sh or not sh["video"] or sh["youtube_id"] or not youtube_configured(): return
    with db() as c: c.execute("UPDATE shorts SET youtube_status='uploading',note='' WHERE id=?", (short_id,))
    try:
        title = json.loads(sh["script"]).get("title", "教學短影音")
        yid = youtube_upload(DATA / "uploads" / sh["video"], title, f"課程複習短片。主題：{sh['question']}\n影片由教師審核後供課程學生使用。", "unlisted")
        with db() as c: c.execute("UPDATE shorts SET youtube_id=?,youtube_status='uploaded',status='review',note='' WHERE id=?", (yid, short_id))
        log_event(sh["creator"], "youtube_short_uploaded", sh["course_id"], short_id)
        if sh["creator"]: notify([sh["creator"]], f"短影音「{title}」已上傳 YouTube，等待審核")
    except Exception as ex:
        with db() as c: c.execute("UPDATE shorts SET youtube_status='failed',status='review',note=? WHERE id=?", ("YouTube 上傳失敗：" + str(ex)[:400], short_id))

def save_short_version(short_id, script, creator, feedback=""):
    serialized = json.dumps(script, ensure_ascii=False)
    target = script_key(script)
    with db() as c:
        versions = c.execute("SELECT version,script FROM short_versions WHERE short_id=? ORDER BY version DESC", (short_id,)).fetchall()
        for row in versions:
            try:
                if script_key(json.loads(row["script"])) == target:
                    c.execute("UPDATE shorts SET script=? WHERE id=?", (serialized, short_id))
                    return row["version"]
            except (TypeError, ValueError, json.JSONDecodeError):
                continue
        version = c.execute("SELECT COALESCE(MAX(version),0)+1 FROM short_versions WHERE short_id=?", (short_id,)).fetchone()[0]
        c.execute("INSERT INTO short_versions(short_id,version,script,feedback,creator,ts) VALUES(?,?,?,?,?,?)", (short_id, version, serialized, feedback[:1000], creator, time.time()))
        c.execute("UPDATE shorts SET script=? WHERE id=?", (serialized, short_id))
    return version

@app.get("/api/courses/{cid}/flywheel")
def flywheel(cid: int, u=Depends(staff)):
    """自動選題：統計學生的熱門問題，以及被拒答的問題（＝課程沒講到的資料缺口）。"""
    access(u, cid, True)
    with db() as c:
        rows = c.execute("SELECT q.q, q.user_id, q.refused FROM questions q JOIN users u ON u.id=q.user_id WHERE q.course_id=? AND u.role='student' ORDER BY q.id DESC LIMIT 500", (cid,)).fetchall()
        done = {question_key(r[0]) for r in c.execute("SELECT question FROM shorts WHERE course_id=?", (cid,))}
        discarded = {r[0] for r in c.execute("SELECT question FROM discarded_topics WHERE course_id=?", (cid,))}
    topics = [t | {"has_short": question_key(t["question"]) in done} for t in cluster_questions([(r["q"], r["user_id"]) for r in rows if not r["refused"]]) if t["question"] not in discarded]
    return {"topics": topics, "gaps": cluster_questions([(r["q"], r["user_id"]) for r in rows if r["refused"]])}

@app.post("/api/courses/{cid}/flywheel/discard")
def discard_topic(cid: int, g: ShortGen, u=Depends(staff)):
    access(u, cid, True); q = g.question.strip()
    if not q or len(q) > 50: raise HTTPException(400, "題目需為 1～50 字")
    with db() as c: c.execute("INSERT OR IGNORE INTO discarded_topics(course_id,question,creator,ts) VALUES(?,?,?,?)", (cid, q, u["id"], time.time()))
    return {"ok": True}

@app.get("/api/courses/{cid}/shorts")
def list_shorts(cid: int, before: int = 0, limit: int = 100, u=Depends(current_user)):
    """學生端用游標分頁：before＝上一頁最後一筆的 id。"""
    access(u, cid)
    with db() as c:
        rows = c.execute("SELECT * FROM shorts WHERE course_id=?" + (" AND status='published'" if u["role"] == "student" else "") + (" AND id<?" if before else "") + " ORDER BY id DESC LIMIT ?", (cid, *([before] if before else []), max(1, min(limit, 100)))).fetchall()
    return [short_out(r) for r in rows]

@app.post("/api/courses/{cid}/shorts")
def gen_short(cid: int, g: ShortGen, u=Depends(staff)):
    course = access(u, cid, True); q = g.question.strip()
    if not q or len(q) > 50: raise HTTPException(400, "題目需為 1～50 字")
    with db() as c:
        old = c.execute("SELECT id,question FROM shorts WHERE course_id=? ORDER BY id DESC", (cid,)).fetchall()
    duplicate = next((r for r in old if question_key(r["question"]) == question_key(q)), None)
    if duplicate: return {"id": duplicate["id"], "existing": True}
    ev = [h for h in retrieve(cid, q, 3) if h["score"] >= MIN_SCORE]  # 凍結證據：之後影片異動也不影響這份腳本的來源
    if not ev: raise HTTPException(400, "找不到足夠的課程依據，無法產生腳本（這個主題可能需要先補充教材）")
    script, gen = make_script(q, ev, course["lang"])
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        old = c.execute("SELECT id,question FROM shorts WHERE course_id=? ORDER BY id DESC", (cid,)).fetchall()
        duplicate = next((r for r in old if question_key(r["question"]) == question_key(q)), None)
        if duplicate: return {"id": duplicate["id"], "existing": True}
        cur = c.execute("INSERT INTO shorts(course_id,question,script,evidence,status,generator,ts,creator) VALUES(?,?,?,?, 'draft', ?, ?, ?)", (cid, q, json.dumps(script, ensure_ascii=False), json.dumps(ev, ensure_ascii=False), gen, time.time(), u["id"]))
    save_short_version(cur.lastrowid, script, u["id"], "初版腳本")
    return {"id": cur.lastrowid}

@app.patch("/api/shorts/{sid}")
def edit_short(sid: int, r: ShortEdit, u=Depends(staff)):
    sh = short_of(u, sid, True)
    if sh["status"] == "published": raise HTTPException(400, "已上架的短影音不能修改腳本")
    try: script = clean_script(r.script, len(json.loads(sh["evidence"])))
    except ValueError as ex: raise HTTPException(400, str(ex))
    save_short_version(sid, script, u["id"], "教師手動編輯")
    return {"ok": True}

@app.post("/api/shorts/{sid}/regenerate")
def regenerate_short(sid: int, r: ShortRegenerate, u=Depends(staff)):
    sh = short_of(u, sid, True)
    if sh["status"] not in ("draft", "producing"): raise HTTPException(400, "只有尚未送審的腳本可依回饋重新生成")
    feedback = r.feedback.strip()
    if not feedback: raise HTTPException(400, "請先寫下修改回饋")
    script = regenerate_script(sh["question"], json.loads(sh["evidence"]), access(u, sh["course_id"])["lang"], json.loads(sh["script"]), feedback)
    if script_key(script) == script_key(json.loads(sh["script"])):
        raise HTTPException(502, "Gemini 這次產出的腳本沒有實際改變，也沒有新增版本。請把回饋寫得更具體，例如要求新增例句、補充解釋或列出重點。")
    version = save_short_version(sid, script, u["id"], feedback)
    with db() as c: c.execute("UPDATE shorts SET generator='gemini' WHERE id=?", (sid,))
    return {"ok": True, "version": version}

@app.get("/api/shorts/{sid}/versions")
def short_versions(sid: int, u=Depends(staff)):
    sh = short_of(u, sid, True)
    with db() as c: return [dict(r) | {"script": json.loads(r["script"])} for r in c.execute("SELECT * FROM short_versions WHERE short_id=? ORDER BY version DESC", (sid,))]

@app.post("/api/shorts/{sid}/versions/{version_id}/restore")
def restore_short_version(sid: int, version_id: int, u=Depends(staff)):
    sh = short_of(u, sid, True)
    if sh["status"] == "published": raise HTTPException(400, "已上架的短影音不能修改腳本")
    with db() as c: version = c.execute("SELECT script FROM short_versions WHERE id=? AND short_id=?", (version_id, sid)).fetchone()
    if not version: raise HTTPException(404, "找不到腳本版本")
    script = clean_script(json.loads(version["script"]), len(json.loads(sh["evidence"])))
    save_short_version(sid, script, u["id"], f"還原版本 {version_id}")
    return {"ok": True}

@app.delete("/api/shorts/{sid}/versions/{version_id}")
def delete_short_version(sid: int, version_id: int, u=Depends(staff)):
    sh = short_of(u, sid, True)
    if sh["status"] == "published": raise HTTPException(400, "已上架的短影音不能刪除腳本版本")
    current = script_key(json.loads(sh["script"]))
    with db() as c:
        versions = c.execute("SELECT id,version,script FROM short_versions WHERE short_id=? ORDER BY version DESC", (sid,)).fetchall()
        selected = next((v for v in versions if v["id"] == version_id), None)
        if not selected: raise HTTPException(404, "找不到腳本版本")
        if len(versions) <= 1: raise HTTPException(400, "至少要保留一個腳本版本")
        selected_script = script_key(json.loads(selected["script"]))
        if selected_script == current and sum(script_key(json.loads(v["script"])) == current for v in versions) <= 1:
            raise HTTPException(400, "這是目前使用中的唯一版本；先保存其他版本，再刪除它")
        c.execute("DELETE FROM short_versions WHERE id=? AND short_id=?", (version_id, sid))
    return {"ok": True}

@app.post("/api/shorts/{sid}/start")
def start_short(sid: int, u=Depends(staff)):
    if short_of(u, sid, True)["status"] != "draft": raise HTTPException(400, "只有腳本草稿可以開始製作")
    with db() as c: c.execute("UPDATE shorts SET status='producing', note='' WHERE id=?", (sid,))
    return {"ok": True}

@app.post("/api/shorts/{sid}/video")
async def upload_short(sid: int, bg: BackgroundTasks, file: UploadFile = File(...), consent: bool = Form(False), u=Depends(staff)):
    sh = short_of(u, sid, True)
    if not consent: raise HTTPException(400, "請確認成品已揭露使用 AI，並同意於本課程播放")
    if sh["status"] not in ("draft", "producing"): raise HTTPException(400, "目前的狀態不能上傳成品")
    ext = Path(file.filename or "").suffix.lower()
    if ext not in SHORT_EXT: raise HTTPException(400, "成品請上傳 mp4、webm、mov 或 m4v")
    name = f"short_{secrets.token_hex(6)}{ext}"; size = 0
    with open(DATA / "uploads" / name, "wb") as f:
        while part := await file.read(1 << 20):
            size += len(part)
            if size > 200 * 1024 * 1024: f.close(); (DATA / "uploads" / name).unlink(missing_ok=True); raise HTTPException(400, "短影音上限 200MB")
            f.write(part)
    if sh["video"]: (DATA / "uploads" / sh["video"]).unlink(missing_ok=True)
    state = "uploading" if youtube_configured() else "review"
    with db() as c: c.execute("UPDATE shorts SET video=?, status=?, youtube_id='',youtube_status=?,note='' WHERE id=?", (name, state, "uploading" if youtube_configured() else "local_only", sid))
    if youtube_configured(): bg.add_task(upload_short_youtube, sid)
    log_event(u["id"], "short_submitted", sh["course_id"], sid)
    return {"ok": True}

@app.post("/api/shorts/{sid}/youtube/retry")
def retry_short_youtube(sid: int, bg: BackgroundTasks, u=Depends(staff)):
    sh = short_of(u, sid, True)
    if not youtube_configured(): raise HTTPException(503, "尚未設定 YouTube OAuth 憑證")
    if not sh["video"] or sh["youtube_id"]: raise HTTPException(400, "這支短影音沒有可重新上傳的成品")
    if sh["status"] != "review": raise HTTPException(400, "短影音必須在待審核狀態才可重試上傳")
    with db() as c: c.execute("UPDATE shorts SET youtube_status='uploading',status='uploading',note='' WHERE id=?", (sid,))
    bg.add_task(upload_short_youtube, sid); return {"ok": True}

@app.post("/api/shorts/{sid}/review")
def review_short(sid: int, r: ShortReview, u=Depends(staff)):
    sh = short_of(u, sid, True)
    if sh["status"] != "review": raise HTTPException(400, "只有待審核的短影音可以審核")
    if youtube_configured() and sh["youtube_status"] != "uploaded": raise HTTPException(409, "YouTube 上傳尚未成功，請先重試上傳再審核")
    if r.approve:
        with db() as c:
            c.execute("UPDATE shorts SET status='published', note='' WHERE id=?", (sid,))
            sids = [x[0] for x in c.execute("SELECT user_id FROM enrollments WHERE course_id=? AND status='active'", (sh["course_id"],))]
        notify(sids, f"新短影音上架：{json.loads(sh['script'])['title']}")
        log_event(u["id"], "short_published", sh["course_id"], sid)
    else:
        if not r.note.strip(): raise HTTPException(400, "退回時請寫下需要修改的地方")
        if sh["youtube_id"]:
            if not youtube_configured(): raise HTTPException(503, "退回前需設定 YouTube OAuth，才能將短影音轉為私人")
            youtube_set_privacy(sh["youtube_id"], "private")
        with db() as c: c.execute("UPDATE shorts SET status='producing', note=? WHERE id=?", ("退回：" + r.note.strip(), sid))
        if sh["creator"]: notify([sh["creator"]], f"短影音「{json.loads(sh['script'])['title']}」被退回：{r.note.strip()}")
        log_event(u["id"], "short_rejected", sh["course_id"], sid)
    return {"ok": True}

@app.delete("/api/shorts/{sid}")
def delete_short(sid: int, u=Depends(staff)):
    sh = short_of(u, sid, True)
    if sh["youtube_id"]:
        if not youtube_configured(): raise HTTPException(503, "刪除此短影音前需設定 YouTube OAuth，才能將影片轉為私人")
        youtube_set_privacy(sh["youtube_id"], "private")
    if sh["video"]: (DATA / "uploads" / sh["video"]).unlink(missing_ok=True)
    with db() as c:
        c.execute("DELETE FROM short_versions WHERE short_id=?", (sid,))
        c.execute("DELETE FROM shorts WHERE id=?", (sid,))
    return {"ok": True}

@app.get("/media/short/{sid}")
def short_media(sid: int, u=Depends(current_user)):
    sh = short_of(u, sid)
    if not sh["video"]: raise HTTPException(404)
    if u["role"] == "student": log_event(u["id"], "short_view", sh["course_id"], sid)
    return FileResponse(DATA / "uploads" / sh["video"])

@app.post("/api/shorts/{sid}/view")
def log_short_view(sid: int, u=Depends(current_user)):
    sh = short_of(u, sid)
    if u["role"] == "student": log_event(u["id"], "short_view", sh["course_id"], sid)
    return {"ok": True}

# ---------- 影片測驗：教師建題庫，學生每次隨機作答五題 ----------
@app.get("/api/courses/{cid}/quiz")
def quiz_bank(cid: int, bg: BackgroundTasks, u=Depends(current_user)):
    access(u,cid)
    with db() as c:
        count=c.execute("SELECT COUNT(*) FROM quiz_questions WHERE course_id=? AND active=1",(cid,)).fetchone()[0]
        state=c.execute("SELECT video_id,status,error,updated_at FROM quiz_autofill WHERE course_id=?",(cid,)).fetchone()
        autofill=dict(state) if state else {"video_id":0,"status":"idle","error":"","updated_at":0}
        if count>=40: autofill["status"]="ready"
        elif autofill["status"]=="idle":
            source=c.execute("""SELECT v.id,c.owner FROM videos v JOIN video_courses vc ON vc.video_id=v.id
                JOIN courses c ON c.id=vc.course_id WHERE vc.course_id=? AND v.status='completed'
                AND v.source_subs NOT LIKE 'demo:%' ORDER BY v.id DESC LIMIT 1""",(cid,)).fetchone()
            if source:
                c.execute("BEGIN IMMEDIATE")
                current=c.execute("SELECT status FROM quiz_autofill WHERE course_id=?",(cid,)).fetchone()
                if not current or current[0]=="idle":
                    c.execute("INSERT INTO quiz_autofill(course_id,video_id,status,error,updated_at) VALUES(?,?,'queued','',?) ON CONFLICT(course_id) DO UPDATE SET video_id=excluded.video_id,status='queued',error='',updated_at=excluded.updated_at",(cid,source[0],time.time()))
                    bg.add_task(auto_fill_quiz_bank,cid,source[0],source[1] or u["id"])
                    autofill={"video_id":source[0],"status":"queued","error":"","updated_at":time.time()}
        if u["role"] == "teacher":
            rows=c.execute("""SELECT q.id,q.video_id,q.prompt,q.options,q.correct_index,q.explanation,q.active,q.ts,v.title AS video_title
                FROM quiz_questions q LEFT JOIN videos v ON v.id=q.video_id WHERE q.course_id=? AND q.active=1 ORDER BY q.id DESC""",(cid,)).fetchall()
            return {"count":count,"questions":[dict(r)|{"options":json.loads(r["options"])} for r in rows],"autofill":autofill}
    return {"count":count,"autofill":autofill}

@app.post("/api/courses/{cid}/quiz/questions")
def create_quiz_question(cid: int, r: QuizQuestionIn, u=Depends(teacher_only)):
    access(u,cid,True); prompt=r.prompt.strip(); explanation=r.explanation.strip(); options=[x.strip() for x in r.options]
    if not prompt or not explanation or len(prompt)>500 or len(explanation)>1500: raise HTTPException(400,"題目需在 500 字內，且必須填寫 1500 字內的詳解")
    if not 2<=len(options)<=6 or any(not x or len(x)>250 for x in options) or len(set(options))!=len(options): raise HTTPException(400,"請提供 2 到 6 個不重複的選項（每項 250 字內）")
    if not 0<=r.correct_index<len(options): raise HTTPException(400,"正確答案選項不正確")
    with db() as c:
        if c.execute("SELECT COUNT(*) FROM quiz_questions WHERE course_id=? AND active=1",(cid,)).fetchone()[0]>=40: raise HTTPException(400,"每門課題庫最多 40 題")
        if r.video_id is None: raise HTTPException(400,"請選擇這道題目的來源影片")
        if not c.execute("SELECT 1 FROM video_courses WHERE video_id=? AND course_id=?",(r.video_id,cid)).fetchone(): raise HTTPException(400,"題目來源影片不屬於這門課")
        cur=c.execute("INSERT INTO quiz_questions(course_id,video_id,prompt,options,correct_index,explanation,creator,ts) VALUES(?,?,?,?,?,?,?,?)",(cid,r.video_id,prompt,json.dumps(options,ensure_ascii=False),r.correct_index,explanation,u["id"],time.time()))
    return {"id":cur.lastrowid}

@app.post("/api/courses/{cid}/quiz/generate")
def generate_video_quiz(cid: int, r: QuizGenerateIn, u=Depends(teacher_only)):
    """Generate reviewable multiple-choice questions grounded in one indexed video transcript."""
    access(u, cid, True)
    if not GEMINI: raise HTTPException(503, "自動出題需要設定 GEMINI_API_KEY")
    if not 1 <= r.count <= 10: raise HTTPException(400, "每次可生成 1 到 10 題")
    with db() as c:
        video = c.execute("""SELECT v.id,v.title,v.source_subs,v.status,c.title AS course_title,c.lang FROM videos v
            JOIN video_courses vc ON vc.video_id=v.id JOIN courses c ON c.id=vc.course_id
            WHERE v.id=? AND vc.course_id=?""", (r.video_id, cid)).fetchone()
        if not video: raise HTTPException(400, "來源影片不屬於這門課")
        if video["source_subs"].startswith("demo:") or video["status"] != "completed":
            raise HTTPException(400, "請先匯入影片實際字幕並等待索引完成")
        segments = c.execute("SELECT start,end,text FROM segments WHERE video_id=? ORDER BY start", (r.video_id,)).fetchall()
        existing = c.execute("SELECT COUNT(*) FROM quiz_questions WHERE course_id=? AND active=1", (cid,)).fetchone()[0]
        existing_prompts = {question_key(row[0]) for row in c.execute("SELECT prompt FROM quiz_questions WHERE course_id=? AND active=1", (cid,))}
    if not segments: raise HTTPException(400, "這支影片尚無可用的逐字稿索引")
    count = min(r.count, 40-existing)
    if count <= 0: raise HTTPException(400, "本課題庫已達 40 題上限")
    # Bound prompt size while preserving coverage across the whole lesson.
    max_segments = 160
    if len(segments) > max_segments:
        indexes = sorted({round(i*(len(segments)-1)/(max_segments-1)) for i in range(max_segments)})
        segments = [segments[i] for i in indexes]
    evidence = "\n".join(f"[{i+1}] {int(s['start'])}–{int(s['end'])} 秒：{s['text']}" for i,s in enumerate(segments))
    schema = {"type":"object","properties":{"questions":{"type":"array","items":{"type":"object","properties":{
        "prompt":{"type":"string"},"options":{"type":"array","items":{"type":"string"}},
        "correct_index":{"type":"integer"},"explanation":{"type":"string"},"evidence_index":{"type":"integer"}},
        "required":["prompt","options","correct_index","explanation","evidence_index"]}}},"required":["questions"]}
    prompt = (f"你是{LANGS.get(video['lang'],'課程')}課程的命題老師。請以課程「{video['course_title']}」中的單元主題「{video['title']}」設計 {count} 道繁體中文單選題。"
              "考的是整個課程主題的知識、概念辨析與實際運用，不是考生是否記得影片逐字稿說過哪句話、影片講了什麼或出現在哪個時間。"
              "請把課程主題當作命題範圍；逐字稿用來辨識本課涵蓋的概念、程度與教學脈絡，不要把它當成只能改寫成題目的句子清單。"
              "優先設計新的生活／學習情境，要求學生判斷主題概念、選擇正確用法、修正錯誤或比較容易混淆的觀念；錯誤選項要反映常見迷思。"
              "每一道題都必須採用情境式句子填空：先給足以判斷的背景，再提供一個含空格的完整英文或日文例句，讓學生從四個選項選出最自然且正確的用法；不要出純定義題、影片記憶題或只有孤立句型的題目。題型格式參照『情境背景 + 句子 ____ + (A)(B)(C)(D)』，但不可照抄範例句。"
              "可以使用逐字稿沒有逐字出現的新例句或新情境，但考點必須屬於課程主題且符合正確的學科知識；不可出與主題無關的題目。詳解需說明考點與正解理由。"
              "每題給四個不同選項、一個正確答案、解釋概念與正解理由的詳解，以及支持該概念的逐字稿編號 evidence_index（從 1 起）。"
              "題目不可重複；不要使用『根據影片內容』、『影片提到什麼』或詢問影片時間點作為題幹。只輸出符合 JSON schema 的 JSON。\n"
              f"課程範圍：{video['course_title']}\n本單元主題：{video['title']}\n逐字稿知識依據：\n{evidence}")
    try:
        response = gemini_post(f"models/{GEMINI_MODEL}:generateContent", {
            "contents":[{"parts":[{"text":prompt}]}],
            "generationConfig":{"responseMimeType":"application/json","responseJsonSchema":schema,"temperature":0.2,"maxOutputTokens":4096}})
        raw = response["candidates"][0]["content"]["parts"][0]["text"].strip()
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.I).strip()
        generated = json.loads(raw).get("questions", [])
    except HTTPException: raise
    except urllib.error.HTTPError as ex:
        detail = {401:"Gemini API 金鑰無效",403:"Gemini API 金鑰沒有此模型的權限",404:"找不到設定的 Gemini 模型",429:"Gemini API 用量或頻率已達限制"}.get(ex.code, f"Gemini API 暫時回應 HTTP {ex.code}")
        raise HTTPException(502, detail+"；沒有新增題目。") from ex
    except Exception as ex:
        raise HTTPException(502, "Gemini 回傳格式無效或暫時無法連線；沒有新增題目，請稍後重試。") from ex
    rows=[]; seen=set(existing_prompts)
    for item in generated:
        if not isinstance(item, dict): continue
        prompt_text=str(item.get("prompt", "")).strip(); explanation=str(item.get("explanation", "")).strip()
        options=item.get("options"); correct=item.get("correct_index"); evidence_index=item.get("evidence_index")
        if (not prompt_text or len(prompt_text)>500 or not explanation or len(explanation)>1200 or
            not isinstance(options,list) or len(options)!=4 or any(not isinstance(x,str) or not x.strip() or len(x)>250 for x in options) or
            len({question_key(x) for x in options})!=4 or type(correct) is not int or not 0<=correct<4 or
            type(evidence_index) is not int or not 1<=evidence_index<=len(segments)):
            continue
        key=question_key(prompt_text)
        if key in seen: continue
        seen.add(key); source=segments[evidence_index-1]
        cited=f"\n影片依據 {int(source['start']//60)}:{int(source['start']%60):02d}：{source['text'][:240]}"
        rows.append((prompt_text,[x.strip() for x in options],correct,explanation+cited))
        if len(rows)>=count: break
    if not rows: raise HTTPException(502, "Gemini 沒有產生可驗證且不重複的影片題目；沒有新增題目，請稍後重試。")
    with db() as c:
        current=c.execute("SELECT COUNT(*) FROM quiz_questions WHERE course_id=? AND active=1",(cid,)).fetchone()[0]
        if current+len(rows)>40: raise HTTPException(409, "題庫已變動並接近 40 題上限，請重新整理後再試")
        ids=[]
        for prompt_text,options,correct,explanation in rows:
            cur=c.execute("INSERT INTO quiz_questions(course_id,video_id,prompt,options,correct_index,explanation,creator,ts) VALUES(?,?,?,?,?,?,?,?)",
                (cid,r.video_id,prompt_text,json.dumps(options,ensure_ascii=False),correct,explanation,u["id"],time.time()))
            ids.append(cur.lastrowid)
    return {"added":len(ids),"ids":ids,"count":current+len(ids),"requested":count}

def auto_fill_quiz_bank(cid: int, video_id: int, creator_id: int):
    """Fill a course question bank to 40 in Gemini batches after a transcript is indexed."""
    with db() as c:
        c.execute("BEGIN IMMEDIATE")
        count=c.execute("SELECT COUNT(*) FROM quiz_questions WHERE course_id=? AND active=1",(cid,)).fetchone()[0]
        state=c.execute("SELECT status FROM quiz_autofill WHERE course_id=?",(cid,)).fetchone()
        if count>=40:
            c.execute("INSERT INTO quiz_autofill(course_id,video_id,status,error,updated_at) VALUES(?,?,'ready','',?) ON CONFLICT(course_id) DO UPDATE SET status='ready',error='',updated_at=excluded.updated_at",(cid,video_id,time.time()))
            return {"count":count,"status":"ready"}
        if state and state["status"]=="generating": return {"count":count,"status":"generating"}
        c.execute("INSERT INTO quiz_autofill(course_id,video_id,status,error,updated_at) VALUES(?,?,'generating','',?) ON CONFLICT(course_id) DO UPDATE SET video_id=excluded.video_id,status='generating',error='',updated_at=excluded.updated_at",(cid,video_id,time.time()))
    if not GEMINI:
        error="自動補滿需要設定 GEMINI_API_KEY；可先手動出題。"
        with db() as c: c.execute("UPDATE quiz_autofill SET status='failed',error=?,updated_at=? WHERE course_id=?",(error,time.time(),cid))
        return {"count":count,"status":"failed","error":error}
    last_error=""
    # At most eight batches, so malformed/duplicate Gemini output cannot loop indefinitely.
    for _ in range(8):
        with db() as c: current=c.execute("SELECT COUNT(*) FROM quiz_questions WHERE course_id=? AND active=1",(cid,)).fetchone()[0]
        if current>=40:
            with db() as c: c.execute("UPDATE quiz_autofill SET status='ready',error='',updated_at=? WHERE course_id=?",(time.time(),cid))
            notify([creator_id],f"課程題庫已自動補滿 40 題（課程 #{cid}）。")
            return {"count":current,"status":"ready"}
        try:
            result=generate_video_quiz(cid,QuizGenerateIn(video_id=video_id,count=min(10,40-current)),{"id":creator_id,"role":"teacher"})
            if result["added"]<=0: last_error="Gemini 沒有新增有效題目。"; break
        except HTTPException as ex:
            last_error=ex.detail; break
        except Exception as ex:
            last_error=f"自動出題失敗（{type(ex).__name__}）。"; break
    with db() as c: current=c.execute("SELECT COUNT(*) FROM quiz_questions WHERE course_id=? AND active=1",(cid,)).fetchone()[0]
    status="partial" if current else "failed"
    error=f"題庫目前 {current}/40 題。{last_error or '本次自動補題批次已用完，請重試補滿。'}"
    with db() as c: c.execute("UPDATE quiz_autofill SET status=?,error=?,updated_at=? WHERE course_id=?",(status,error,time.time(),cid))
    notify([creator_id],f"課程 #{cid} 的題庫尚未補滿：{error}")
    return {"count":current,"status":status,"error":error}

@app.post("/api/courses/{cid}/quiz/autofill")
def start_quiz_autofill(cid: int, r: QuizAutofillIn, bg: BackgroundTasks, u=Depends(teacher_only)):
    access(u,cid,True)
    with db() as c:
        video=c.execute("SELECT v.status,v.source_subs FROM videos v JOIN video_courses vc ON vc.video_id=v.id WHERE v.id=? AND vc.course_id=?",(r.video_id,cid)).fetchone()
        if not video: raise HTTPException(400,"請選擇屬於這門課的來源影片")
        if video["status"]!="completed" or str(video["source_subs"] or "").startswith("demo:"):
            raise HTTPException(400,"來源影片必須先完成實際字幕索引")
        if c.execute("SELECT COUNT(*) FROM quiz_questions WHERE course_id=? AND active=1",(cid,)).fetchone()[0]>=40:
            return {"ok":True,"status":"ready","count":40}
    bg.add_task(auto_fill_quiz_bank,cid,r.video_id,u["id"])
    return {"ok":True,"status":"queued"}

@app.delete("/api/quiz/questions/{qid}")
def delete_quiz_question(qid: int,u=Depends(teacher_only)):
    with db() as c:
        row=c.execute("SELECT course_id FROM quiz_questions WHERE id=?",(qid,)).fetchone()
        if not row: raise HTTPException(404,"找不到題目")
        access(u,row["course_id"],True); c.execute("UPDATE quiz_questions SET active=0 WHERE id=?",(qid,))
    return {"ok":True}

@app.post("/api/courses/{cid}/quiz/attempts")
def start_quiz(cid: int,u=Depends(need("student"))):
    access(u,cid)
    with db() as c:
        rows=c.execute("SELECT q.id,q.prompt,q.options,q.video_id,v.title AS video_title FROM quiz_questions q LEFT JOIN videos v ON v.id=q.video_id WHERE q.course_id=? AND q.active=1",(cid,)).fetchall()
        if len(rows)<5: raise HTTPException(400,f"題庫目前只有 {len(rows)} 題，至少需要 5 題才能開始；請老師逐步補到 40 題。")
        prior=c.execute("SELECT question_ids FROM quiz_attempts WHERE user_id=? AND course_id=? ORDER BY id DESC LIMIT 1",(u["id"],cid)).fetchone()
        previous=set(json.loads(prior[0])) if prior else set(); pool=[r for r in rows if r["id"] not in previous]
        if len(pool)<5:
            if prior and len(rows)==5: raise HTTPException(400,"這門課目前只有 5 題，請老師先新增題目，才能重新抽出不同題目。")
            pool=list(rows)
        sampler=secrets.SystemRandom(); picked=sampler.sample(pool,5); ids=[r["id"] for r in picked]
        while prior and len(rows)>5 and set(ids)==previous:
            picked=sampler.sample(pool,5); ids=[r["id"] for r in picked]
        cur=c.execute("INSERT INTO quiz_attempts(user_id,course_id,question_ids,ts) VALUES(?,?,?,?)",(u["id"],cid,json.dumps(ids),time.time()))
        byid={r["id"]:r for r in rows}
        questions=[{"id":r["id"],"prompt":r["prompt"],"options":json.loads(r["options"]),"video_id":r["video_id"],"video_title":r["video_title"]} for r in picked]
    return {"attempt_id":cur.lastrowid,"questions":questions}

@app.post("/api/quiz/attempts/{aid}/submit")
def submit_quiz(aid:int,r:QuizSubmit,u=Depends(need("student"))):
    with db() as c:
        attempt=c.execute("SELECT * FROM quiz_attempts WHERE id=? AND user_id=?",(aid,u["id"])).fetchone()
        if not attempt: raise HTTPException(404,"找不到這次作答")
        if attempt["submitted"]: raise HTTPException(409,"這次作答已交卷")
        ids=json.loads(attempt["question_ids"]); answers={str(k):v for k,v in r.answers.items()}
        if any(k not in {str(i) for i in ids} or not isinstance(v,int) for k,v in answers.items()): raise HTTPException(400,"作答資料不正確")
        rows=c.execute(f"SELECT q.id,q.prompt,q.options,q.correct_index,q.explanation,q.video_id,v.title AS video_title FROM quiz_questions q LEFT JOIN videos v ON v.id=q.video_id WHERE q.id IN ({','.join('?' for _ in ids)})",ids).fetchall(); qmap={x["id"]:x for x in rows}
        if len(qmap)!=5: raise HTTPException(409,"題庫題目已變動，請重新開始")
        if any(not 0<=v<len(json.loads(qmap[int(k)]["options"])) for k,v in answers.items()): raise HTTPException(400,"選項編號不正確")
        score=sum(1 for qid in ids if answers.get(str(qid))==qmap[qid]["correct_index"])
        c.execute("UPDATE quiz_attempts SET answers=?,score=?,submitted=1 WHERE id=?",(json.dumps(answers),score,aid))
        solutions=[{"id":qid,"prompt":qmap[qid]["prompt"],"options":json.loads(qmap[qid]["options"]),"selected":answers.get(str(qid)),"correct_index":qmap[qid]["correct_index"],"explanation":qmap[qid]["explanation"],"video_id":qmap[qid]["video_id"],"video_title":qmap[qid]["video_title"]} for qid in ids]
    log_event(u["id"],"quiz_submit",attempt["course_id"],aid)
    return {"score":score,"total":5,"solutions":solutions}

# ---------- 教師管理後台 ----------
@app.get("/api/admin/stats")
def stats(u=Depends(management_only)):
    with db() as c:
        one = lambda sql, params=(): c.execute(sql, params).fetchone()[0]
        recent = [dict(r) for r in c.execute("SELECT q.q, q.refused, q.ts, u.name, c.title FROM questions q JOIN users u ON u.id=q.user_id LEFT JOIN courses c ON c.id=q.course_id ORDER BY q.id DESC LIMIT 8")]
        events = [dict(r) for r in c.execute("SELECT e.event,e.ts,u.name,c.title,e.resource_id FROM event_log e LEFT JOIN users u ON u.id=e.actor_id LEFT JOIN courses c ON c.id=e.course_id ORDER BY e.id DESC LIMIT 20")]
        event_counts = {name: one("SELECT COUNT(*) FROM event_log WHERE event=?", (name,)) for name in ("login", "video_open", "quiz_submit")}
        try: c.execute("SELECT 1").fetchone(); db_ok = True
        except Exception: db_ok = False
        return {"students": one("SELECT COUNT(*) FROM users WHERE role='student'"), "teachers": one("SELECT COUNT(*) FROM users WHERE role='teacher'"),
                "courses": one("SELECT COUNT(*) FROM courses"), "videos": one("SELECT COUNT(*) FROM videos WHERE status='completed'"),
                "questions": one("SELECT COUNT(*) FROM questions"), "refused": one("SELECT COUNT(*) FROM questions WHERE refused=1"),
                "open_reports": one("SELECT COUNT(*) FROM reports WHERE status IN ('待處理','處理中')"), "recent": recent,
                "mode": "Gemini" if GEMINI else "離線", "whisper": bool(__import__("importlib").util.find_spec("faster_whisper")),
                "events": events, "event_counts": event_counts,
                "services": {"database": db_ok, "gemini_configured": bool(GEMINI), "line_configured": line_configured(), "youtube_configured": youtube_configured(), "smtp_configured": smtp_configured(), "whisper_installed": bool(__import__("importlib").util.find_spec("faster_whisper"))}}

@app.get("/api/admin/users")
def users(u=Depends(management_only)):
    with db() as c: return [dict(r) for r in c.execute("SELECT id,name,email,role,active,daily_limit FROM users ORDER BY id")]

@app.patch("/api/admin/users/{uid}")
def edit_user(uid: int, r: UserEdit, u=Depends(management_only)):
    if uid == u["id"] and (r.active is False or (r.role and r.role != "teacher")): raise HTTPException(400, "不能停用或降級自己")
    if r.role and r.role not in ("student", "teacher"): raise HTTPException(400, "角色不正確")
    changes = r.dict(exclude_unset=True)
    if "daily_limit" in changes and changes["daily_limit"] is not None and not 0 <= changes["daily_limit"] <= 1000:
        raise HTTPException(400, "每日提問額度需介於 0 到 1000；留空可使用全站預設")
    with db() as c:
        for col, val in (("role", r.role), ("name", r.name), ("active", None if r.active is None else int(r.active))):
            if val is not None: c.execute(f"UPDATE users SET {col}=? WHERE id=?", (val, uid))
        if "daily_limit" in changes: c.execute("UPDATE users SET daily_limit=? WHERE id=? AND role='student'", (changes["daily_limit"], uid))
    return {"ok": True}

@app.get("/api/admin/courses")
def admin_courses(u=Depends(management_only)):
    with db() as c:
        return [dict(r) for r in c.execute("""SELECT c.id,c.title,c.status,c.owner AS owner_id,u.name AS owner_name,
            (SELECT COUNT(DISTINCT vc.video_id) FROM video_courses vc JOIN videos v ON v.id=vc.video_id WHERE vc.course_id=c.id AND v.status='completed') AS videos,
            (SELECT COUNT(DISTINCT s.id) FROM video_courses vc JOIN segments s ON s.video_id=vc.video_id WHERE vc.course_id=c.id) AS segments
            FROM courses c LEFT JOIN users u ON u.id=c.owner ORDER BY c.id DESC""")]

@app.patch("/api/admin/courses/{cid}/owner")
def reassign_course_owner(cid: int, r: CourseOwnerEdit, u=Depends(management_only)):
    with db() as c:
        if not c.execute("SELECT 1 FROM courses WHERE id=?", (cid,)).fetchone(): raise HTTPException(404, "找不到課程")
        if not c.execute("SELECT 1 FROM users WHERE id=? AND role='teacher' AND active=1", (r.owner_id,)).fetchone(): raise HTTPException(400, "請選擇啟用中的老師帳號")
        c.execute("UPDATE courses SET owner=? WHERE id=?", (r.owner_id, cid))
    return {"ok": True}

@app.get("/api/admin/videos")
def admin_videos(u=Depends(management_only)):
    with db() as c:
        return [dict(r) for r in c.execute("""SELECT v.id,v.title,v.status,v.error,v.youtube_status,v.youtube_error,v.youtube_id,
            c.title AS course_title,
            (SELECT group_concat(c2.title,'、') FROM video_courses vc2 JOIN courses c2 ON c2.id=vc2.course_id WHERE vc2.video_id=v.id) AS course_titles
            FROM videos v LEFT JOIN courses c ON c.id=v.course_id ORDER BY v.id DESC""")]

@app.post("/api/admin/announce")
def announce(r: Announce, u=Depends(management_only)):
    if not r.text.strip(): raise HTTPException(400, "請輸入公告內容")
    with db() as c: ids = [x[0] for x in c.execute("SELECT id FROM users WHERE role='student' AND active=1")]
    notify(ids, "【系統公告】" + r.text.strip()); return {"sent": len(ids)}

@app.get("/api/admin/reports")
def all_reports(u=Depends(management_only)):
    with db() as c: rows = [dict(r) for r in c.execute("SELECT r.*, u.name, u.email FROM reports r JOIN users u ON u.id=r.user_id ORDER BY r.id DESC")]
    return [r | {"n_images": len(json.loads(r.pop("images") or "[]"))} for r in rows]

@app.patch("/api/admin/reports/{rid}")
def edit_report(rid: int, r: ReportEdit, u=Depends(management_only)):
    if r.status not in ("待處理", "處理中", "已解決", "已關閉"): raise HTTPException(400, "狀態不正確")
    with db() as c: c.execute("UPDATE reports SET status=?, note=? WHERE id=?", (r.status, r.note, rid))
    return {"ok": True}

@app.get("/health")
def health(): return {"ok": True, "mode": "gemini" if GEMINI else "offline", "demo": DEMO, "public_demo": PUBLIC_DEMO, "registration_enabled": REGISTRATION_ENABLED}
@app.get("/admin", include_in_schema=False)
def admin_entry():
    return FileResponse(BASE / "static" / "index.html")

app.mount("/", StaticFiles(directory=BASE / "static", html=True), name="static")
