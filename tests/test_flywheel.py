"""Roles, teacher conversation replies, and video quiz flow (isolated DB only)."""
import json
import time

from fastapi.testclient import TestClient

import main
from main import app, db

c = TestClient(app)
def ok(name, condition): print(("通過 " if condition else "失敗 ") + name)
def token(email, password="demo12345"):
    r = c.post("/api/login", json={"email": email, "password": password})
    return {"Authorization": "Bearer " + r.json()["token"]} if r.status_code == 200 else {}

S, T = token("student@demo.com"), token("teacher@demo.com")
ok("學生與教師一鍵登入存在", c.post("/api/demo-login/student").status_code == 200 and c.post("/api/demo-login/teacher").status_code == 200)
ok("獨立管理員一鍵登入已移除", c.post("/api/demo-login/admin").status_code == 404)

# Existing administrator records must be migrated, preserving the account.
with db() as d:
    d.execute("INSERT INTO users(name,email,pw,role) VALUES(?,?,?,'admin')", ("舊管理員", "legacy-admin@demo.com", main.hash_pw("demo12345")))
main.init_db()
legacy = token("legacy-admin@demo.com")
with db() as d:
    migrated = d.execute("SELECT role FROM users WHERE email='legacy-admin@demo.com'").fetchone()[0]
    admins = d.execute("SELECT COUNT(*) FROM users WHERE role='admin'").fetchone()[0]
ok("舊管理員帳號保留並轉為教師", migrated == "teacher" and bool(legacy))
ok("資料庫中已無管理員角色", admins == 0)
ok("轉換後帳號可使用教師管理後台", c.get("/api/admin/stats", headers=legacy).status_code == 200)
ok("學生不可使用教師管理後台", c.get("/api/admin/stats", headers=S).status_code == 403)

# Teacher inbox: student question and AI answer are visible, teacher reply is stored,
# and the student's conversation endpoint returns the teacher message.
with db() as d:
    student_id = d.execute("SELECT id FROM users WHERE email='student@demo.com'").fetchone()[0]
    d.execute("INSERT INTO questions(user_id,course_id,q,answer,refused,ts,conv,sources) VALUES(?,?,?,?,?,?,?,?)",
              (student_id, 2, "測試對話問題", "根據課程片段的測試回答", 0, time.time(), "teacher-chat-test", "[]"))
inbox = c.get("/api/courses/2/teacher-conversations", headers=T)
ok("教師收到本課程學生對話", inbox.status_code == 200 and any(x["conv"] == "teacher-chat-test" for x in inbox.json()))
thread = c.get(f"/api/courses/2/teacher-conversations/{student_id}/teacher-chat-test", headers=T)
ok("教師可查看學生問題與 AI 回答", thread.status_code == 200 and any(x["kind"] == "ai_answer" for x in thread.json()))
reply = c.post(f"/api/courses/2/teacher-conversations/{student_id}/teacher-chat-test/reply", json={"text":"老師的測試回覆"}, headers=T)
student_thread = c.get("/api/courses/2/conversations/teacher-chat-test", headers=S)
ok("教師回覆會保存並出現在學生對話", reply.status_code == 200 and any(x.get("kind") == "teacher_reply" and x.get("text") == "老師的測試回覆" for x in student_thread.json()))
ok("教師回覆會建立站內通知", any("老師已回覆" in x["text"] for x in c.get("/api/notifications", headers=S).json()["items"]))

# Empty-transcript courses must still persist a student's greeting/question so it
# appears both in recent conversation history and in the teacher's inbox.
empty_course = c.post("/api/courses", headers=T, json={"title":"無字幕對話保存測試","lang":"en"}).json()["id"]
assert c.patch(f"/api/courses/{empty_course}", headers=T, json={"status":"published"}).status_code == 200
assert c.post(f"/api/courses/{empty_course}/enroll", headers=T, json={"lines":"student@demo.com"}).status_code == 200
greeting = c.post(f"/api/courses/{empty_course}/ask", headers=S, json={"question":"嗨"})
conv = greeting.json().get("conversation", "")
ok("尚無字幕時打招呼仍有回覆並建立對話識別碼", greeting.status_code == 200 and "嗨" in greeting.json()["answer"] and bool(conv))
recent = c.get(f"/api/courses/{empty_course}/conversations", headers=S).json()
teacher_rows = c.get(f"/api/courses/{empty_course}/teacher-conversations", headers=T).json()
student_thread = c.get(f"/api/courses/{empty_course}/conversations/{conv}", headers=S)
teacher_thread = c.get(f"/api/courses/{empty_course}/teacher-conversations/{student_id}/{conv}", headers=T)
ok("無字幕的嗨會出現在學生歷史與教師對話收件匣", bool(recent) and recent[0]["conv"] == conv and any(x["conv"] == conv for x in teacher_rows))
ok("雙方都能載入嗨與 AI 提示內容", student_thread.status_code == 200 and teacher_thread.status_code == 200 and any(x.get("kind")=="student_question" and x.get("text")=="嗨" for x in teacher_thread.json()))

# Teacher-created bank: 10 source-linked questions, five random questions per attempt,
# distinct next set, answer review, and soft deletion during an active attempt.
videos = c.get("/api/courses/2/videos", headers=T).json()
video_id = videos[0]["id"]
with db() as d:
    d.execute("UPDATE videos SET youtube_id='YTTEST00001' WHERE id=?", (video_id,))
main.youtube_transcript_cues = lambda yid, lang: ([(0.0, 2.0, "A mocked YouTube transcript cue for offline verification.")], "youtube-transcript-api")
imported = c.post(f"/api/videos/{video_id}/youtube-transcript", headers=T)
with db() as d:
    indexed = d.execute("SELECT status,source_subs FROM videos WHERE id=?", (video_id,)).fetchone()
    indexed_count = d.execute("SELECT COUNT(*) FROM segments WHERE video_id=?", (video_id,)).fetchone()[0]
ok("字幕 API 來源可排入匯入並完成逐字稿索引", imported.status_code == 200 and imported.json().get("status") == "queued" and indexed["status"] == "completed" and "mocked YouTube transcript cue" in indexed["source_subs"] and indexed_count > 0)
with db() as d: d.execute("UPDATE videos SET status='failed',error='mock index interruption' WHERE id=?", (video_id,))
main.youtube_transcript_cues = lambda yid, lang: (_ for _ in ()).throw(AssertionError("retry should reuse stored transcript"))
main.download_youtube_audio = lambda yid, temp_dir: (_ for _ in ()).throw(AssertionError("retry should not redownload audio"))
reindexed = c.post(f"/api/videos/{video_id}/retry", headers=T)
with db() as d: reindexed_video = d.execute("SELECT status,source_subs FROM videos WHERE id=?", (video_id,)).fetchone()
ok("索引失敗重試會重用已保存逐字稿、不重抓影片", reindexed.status_code == 200 and reindexed.json().get("retry") == "reindex_existing_transcript" and reindexed_video["status"] == "completed" and "mocked YouTube transcript cue" in reindexed_video["source_subs"])
fallback_video_id = video_id
main.youtube_transcript_cues = lambda yid, lang: (_ for _ in ()).throw(main.YouTubeCaptionsUnavailable("mock no captions"))
main.download_youtube_audio = lambda yid, temp_dir: __import__("pathlib").Path(temp_dir) / "mock-audio.webm"
main.transcribe = lambda path: [(4.0, 6.0, "A mocked local Whisper transcript fallback.")]
fallback = c.post(f"/api/videos/{fallback_video_id}/youtube-transcript", headers=T)
with db() as d:
    fallback_video = d.execute("SELECT status,source_subs FROM videos WHERE id=?", (fallback_video_id,)).fetchone()
    fallback_segments = d.execute("SELECT COUNT(*) FROM segments WHERE video_id=?", (fallback_video_id,)).fetchone()[0]
ok("沒有字幕時會走本機 Whisper 轉錄與索引", fallback.status_code == 200 and fallback_video["status"] == "completed" and "mocked local Whisper transcript fallback" in fallback_video["source_subs"] and fallback_segments > 0)
created = []
# Exercise Gemini-backed generation with a mocked response. No network/API call.
old_gemini = main.GEMINI
main.GEMINI = "test-key-never-used"
main.gemini_post = lambda path, body: {"candidates":[{"content":{"parts":[{"text":json.dumps({"questions":[{
    "prompt":"影片支持的自動測試題？","options":["選項甲","選項乙","選項丙","選項丁"],"correct_index":0,
    "explanation":"逐字稿中的重點支持此答案。","evidence_index":1}]},ensure_ascii=False)}]}}]}
generated = c.post("/api/courses/2/quiz/generate", headers=T, json={"video_id":video_id,"count":5})
ok("Gemini 模擬輸出依影片片段生成題目並寫入題庫", generated.status_code == 200 and generated.json().get("added") == 1 and generated.json().get("count") == 1)
generated_question_id = generated.json()["ids"][0] if generated.status_code == 200 else None
with db() as d:
    generated_row = d.execute("SELECT explanation,video_id FROM quiz_questions WHERE id=?", (generated_question_id,)).fetchone()
ok("自動題保留來源影片時間與字幕證據", generated_row and generated_row["video_id"] == video_id and "影片依據" in generated_row["explanation"])
duplicate = c.post("/api/courses/2/quiz/generate", headers=T, json={"video_id":video_id,"count":1})
ok("重複題或無效產生結果不會默默擴增題庫", duplicate.status_code == 502 and c.get("/api/courses/2/quiz", headers=T).json()["count"] == 1)
main.GEMINI = old_gemini
created.append(generated_question_id)
for i in range(39):
    r = c.post("/api/courses/2/quiz/questions", headers=T, json={
        "video_id": video_id, "prompt": f"測驗題目 {i+1}",
        "options": [f"選項 {j}" for j in range(4)], "correct_index": i % 4,
        "explanation": f"依影片內容說明第 {i+1} 題。"
    })
    created.append(r.json()["id"] if r.status_code == 200 else None)
bank = c.get("/api/courses/2/quiz", headers=T)
over_limit = c.post("/api/courses/2/quiz/questions", headers=T, json={"video_id":video_id,"prompt":"第 41 題","options":["A","B"],"correct_index":0,"explanation":"超過上限不應建立"})
ok("教師可建立影片來源題庫且每課上限 40 題", bank.status_code == 200 and bank.json()["count"] == 40 and all(created) and over_limit.status_code == 400)
ok("學生只能看到題數，不會先看到正解", c.get("/api/courses/2/quiz", headers=S).json()["count"] == 40)

def start(): return c.post("/api/courses/2/quiz/attempts", headers=S)
def answer_attempt(attempt):
    questions = attempt.json()["questions"]
    answers = {str(q["id"]): (0 if created.index(q["id"]) == 0 else (created.index(q["id"])-1) % 4) for q in questions}
    return questions, answers

one = start(); one_q, one_answers = answer_attempt(one)
two = start(); two_q, _ = answer_attempt(two)
ok("每次測驗隨機 5 題且重抽不重複上一組", one.status_code == 200 and len(one_q) == 5 and len({q["id"] for q in one_q}) == 5 and not ({q["id"] for q in one_q} & {q["id"] for q in two_q}))
submitted = c.post(f"/api/quiz/attempts/{one.json()['attempt_id']}/submit", headers=S, json={"answers": one_answers})
ok("交卷顯示正解與詳解", submitted.status_code == 200 and submitted.json()["score"] == 5 and all(x["explanation"] and x["correct_index"] == one_answers[str(x["id"])] for x in submitted.json()["solutions"]))

three = start(); three_q, three_answers = answer_attempt(three)
deleted_id = three_q[0]["id"]
deleted = c.delete(f"/api/quiz/questions/{deleted_id}", headers=T)
still_submits = c.post(f"/api/quiz/attempts/{three.json()['attempt_id']}/submit", headers=S, json={"answers":three_answers})
after_delete = c.get("/api/courses/2/quiz", headers=T).json()
ok(f"停用題目後進行中的作答仍可交卷（刪題 {deleted.status_code}，交卷 {still_submits.status_code}: {still_submits.text[:120]}）", deleted.status_code == 200 and still_submits.status_code == 200)
ok("停用題目不再進入後續題庫", after_delete["count"] == 39 and all(q["id"] != deleted_id for q in after_delete["questions"]))

# Questions tied to a mounted video become inactive when that mount is removed.
mounted = c.post(f"/api/videos/{video_id}/mount", headers=T, json={"course_id":1})
q = c.post("/api/courses/1/quiz/questions", headers=T, json={"video_id":video_id,"prompt":"掛載影片題","options":["A","B"],"correct_index":0,"explanation":"影片依據"})
unmounted = c.delete(f"/api/videos/{video_id}/mount/1", headers=T)
remaining = c.get("/api/courses/1/quiz", headers=T).json()
ok("解除影片掛載會停用以該影片為來源的題目", mounted.status_code == 200 and q.status_code == 200 and unmounted.status_code == 200 and remaining["count"] == 0)

print("教師聊天室、管理員角色整併與影片測驗流程完成離線整合檢查。")
