"""建立六門可直接問答的示範課程與示範帳號：python seed.py"""
import json
from pathlib import Path
from main import db, hash_pw, init_db, parse_subs, chunk, local_embed, youtube_transcript_cues, cues_to_srt
ROOT = Path(__file__).resolve().parent
VIDEO_IDS = {'en1_現在完成式.srt': 'XGw2-p2WuJk', 'en2_介系詞in_on_at.srt': 'WCDmkymxfrY', 'en3_條件句.srt': 'RB8cDdvj5uc', 'ja1_て形變化.srt': 'sKS8vSVwRYw', 'ja2_は與が.srt': '-q6oIyxu34Y', 'ja3_助詞に・で・を.srt': 'hLCj_3K6kKo'}
LESSONS = [
 ("en1_現在完成式.srt", "英文文法：現在完成式", "en", "have/has + 過去分詞、for/since 與經驗"),
 ("en2_介系詞in_on_at.srt", "英文文法：時間介系詞 in・on・at", "en", "月份、日期、星期與精確時間"),
 ("en3_條件句.srt", "英文文法：條件句", "en", "條件與結果句型"),
 ("ja1_て形變化.srt", "日文入門：て形變化", "ja", "動詞て形的基本變化"),
 ("ja2_は與が.srt", "日文入門：は與が", "ja", "主題與主語的基本區別"),
 ("ja3_助詞に・で・を.srt", "日文入門：助詞 に・で・を", "ja", "常見助詞的基本用法"),
]
init_db()
with db() as c:
 needs_seed = not c.execute("SELECT 1 FROM courses LIMIT 1").fetchone()

# 六支預設影片先抓 YouTube 公開字幕，再用本機向量索引；不呼叫 Gemini。
# 若任何一支取不到字幕，先停止，避免建立不能依影片回答的示範教材。
captions = {}
if needs_seed:
 for filename,title,lang,descr in LESSONS:
  video_id = VIDEO_IDS[filename]
  try:
   cues,source = youtube_transcript_cues(video_id,lang)
   if not cues: raise RuntimeError("字幕內容為空")
   captions[filename] = cues_to_srt(cues)
   print(f"字幕就緒：{title}（{len(cues)} 句，{source}）")
  except Exception as ex:
   raise RuntimeError(f"預設影片「{title}」字幕取得失敗，尚未建立示範課程；請檢查影片字幕或更換影片。原因：{str(ex)[:160]}") from ex

with db() as c:
 for name,email,role in [("示範老師","teacher@demo.com","teacher"),("示範學生","student@demo.com","student")]:
  c.execute("INSERT OR IGNORE INTO users(name,email,pw,role) VALUES(?,?,?,?)",(name,email,hash_pw("demo12345"),role))
 if not c.execute("SELECT 1 FROM courses LIMIT 1").fetchone():
  teacher=c.execute("SELECT id FROM users WHERE email='teacher@demo.com'").fetchone()[0]
  student=c.execute("SELECT id FROM users WHERE email='student@demo.com'").fetchone()[0]
  for filename,title,lang,descr in LESSONS:
   subs=captions[filename]; cues=parse_subs(subs)
   cid=c.execute("INSERT INTO courses(title,lang,descr,owner,status) VALUES(?,?,?,?,'published')",(title,lang,descr+"；已預先建立影片實際字幕索引。",teacher)).lastrowid
   vid=c.execute("INSERT INTO videos(course_id,title,file,youtube_id,status,error,source_subs) VALUES(?,?, '', ?, 'completed', '', ?)",(cid,title+"（推薦影片）",VIDEO_IDS[filename],subs)).lastrowid
   c.execute("UPDATE videos SET youtube_status='recommended' WHERE id=?",(vid,))
   c.execute("INSERT INTO video_courses(video_id,course_id) VALUES(?,?)",(vid,cid))
   c.executemany("INSERT INTO segments(video_id,start,end,text,vec,mode) VALUES(?,?,?,?,?,'local')",[(vid,s,e,t,json.dumps(local_embed(t))) for s,e,t in chunk(cues)])
   c.execute("INSERT INTO enrollments(course_id,user_id,status) VALUES(?,?,'active')",(cid,student))
  # 新建立的六門課以本機向量檢索，Gemini 仍負責根據片段撰寫答案。
  c.execute("INSERT INTO app_config(key,value) VALUES('embedding_mode','local') ON CONFLICT(key) DO UPDATE SET value='local'")
print("完成六門示範課程。老師／學生密碼皆為 demo12345。")

# 新環境建立示範課程時，一併填入不依賴 Gemini 的情境式測驗題庫。
from populate_quiz_bank import populate as populate_manual_quiz_bank
populate_manual_quiz_bank()
