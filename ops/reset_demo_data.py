"""Reset demo courses, demo account preferences, and conversation history.
Dry run by default. A backup should be made before --apply. .env and uploads untouched.
"""
from __future__ import annotations
import argparse, json, sys
from contextlib import closing
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import main
VIDEO_IDS = {'en1_現在完成式.srt': 'XGw2-p2WuJk', 'en2_介系詞in_on_at.srt': 'WCDmkymxfrY', 'en3_條件句.srt': 'HjzA0Z_ZyxE', 'ja1_て形變化.srt': 'sKS8vSVwRYw', 'ja2_は與が.srt': '-q6oIyxu34Y', 'ja3_助詞に・で・を.srt': 'hLCj_3K6kKo'}
LESSONS = [
 ("en1_現在完成式.srt", "英文文法：現在完成式", "en", "have/has + 過去分詞、for/since 與經驗"),
 ("en2_介系詞in_on_at.srt", "英文文法：時間介系詞 in・on・at", "en", "月份、日期、星期與精確時間"),
 ("en3_條件句.srt", "英文文法：條件句", "en", "條件與結果句型"),
 ("ja1_て形變化.srt", "日文入門：て形變化", "ja", "動詞て形的基本變化"),
 ("ja2_は與が.srt", "日文入門：は與が", "ja", "主題與主語的基本區別"),
 ("ja3_助詞に・で・を.srt", "日文入門：助詞 に・で・を", "ja", "常見助詞的基本用法"),
]
USERS = [("示範老師", "teacher@demo.com", "teacher"), ("示範學生", "student@demo.com", "student"), ("管理員", "admin@demo.com", "admin")]
TABLES = ("short_versions","shorts","segments","video_courses","watch","enrollments","faqs","batches","discarded_topics","videos","courses","questions","event_log","notifications","resets","login_fails","line_bind_codes")
def run(apply):
 for filename,title,*_ in LESSONS:
  if not (ROOT/"sample_data"/filename).is_file(): raise FileNotFoundError(filename)
  print(f"- {title} <- {filename}")
 if not apply:
  print("Dry run only; use --apply. .env and uploaded files are preserved."); return
 with closing(main.db()) as c:
  c.execute("BEGIN IMMEDIATE")
  try:
   for table in TABLES: c.execute(f'DELETE FROM "{table}"')
   for name,email,role in USERS:
    c.execute("INSERT INTO users(name,email,pw,role,active,avatar,daily_limit) VALUES(?,?,?,?,1,'',NULL) ON CONFLICT(email) DO UPDATE SET name=excluded.name,pw=excluded.pw,role=excluded.role,active=1,avatar='',daily_limit=NULL",(name,email,main.hash_pw("demo12345"),role))
   student=c.execute("SELECT id FROM users WHERE email='student@demo.com'").fetchone()[0]
   teacher=c.execute("SELECT id FROM users WHERE email='teacher@demo.com'").fetchone()[0]
   for filename,title,lang,descr in LESSONS:
    cid=c.execute("INSERT INTO courses(title,lang,descr,owner,status) VALUES(?,?,?,?,'published')",(title,lang,descr+"；附示範字幕（非影片逐字稿）。",teacher)).lastrowid
    vid=c.execute("INSERT INTO videos(course_id,title,file,youtube_id,status,error,source_subs) VALUES(?,?, '', ?, 'completed', '', ?)",(cid,title+"（推薦影片）",VIDEO_IDS[filename],"demo:"+filename)).lastrowid
    c.execute("UPDATE videos SET youtube_status='recommended' WHERE id=?",(vid,))
    c.execute("INSERT INTO video_courses(video_id,course_id) VALUES(?,?)",(vid,cid))
    cues=main.parse_subs((ROOT/"sample_data"/filename).read_text(encoding="utf-8"))
    parts=main.chunk(cues)
    c.executemany("INSERT INTO segments(video_id,start,end,text,vec,mode) VALUES(?,?,?,?,?,'local')",[(vid,s,e,t,json.dumps(main.local_embed(t))) for s,e,t in parts])
    c.execute("INSERT INTO enrollments(course_id,user_id,status) VALUES(?,?,'active')",(cid,student))
   c.execute("UPDATE line_accounts SET current_course_id=0, conversation=''")
   c.commit()
  except Exception: c.rollback(); raise
 print("Reset complete: 6 published courses, demo accounts restored, history cleared. .env/uploads untouched.")
if __name__=="__main__":
 p=argparse.ArgumentParser(description=__doc__); p.add_argument("--apply",action="store_true"); run(p.parse_args().apply)

