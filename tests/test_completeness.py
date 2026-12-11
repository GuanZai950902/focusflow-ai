"""批次上傳、影片掛載、頭像、忘記密碼、回報截圖、每月配額、儀表板、短影音分頁。需全新資料庫。"""
import json, time
from fastapi.testclient import TestClient
import main
from main import app, db
c = TestClient(app)
def ok(n, cond): print(("通過 " if cond else "失敗 ") + n)
def lg(e, p="demo12345"): return c.post("/api/login", json={"email": e, "password": p})
def H(e, p="demo12345"): return {"Authorization": "Bearer " + lg(e, p).json()["token"]}
S, T = H("student@demo.com"), H("teacher@demo.com")
A = T  # 管理功能已併入教師角色
srt = lambda t: f"1\n00:00:00,000 --> 00:00:10,000\n{t}\n\n2\n00:00:10,000 --> 00:00:20,000\n接著我們看第二句重點\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 100; JPG = b"\xff\xd8\xff" + b"0" * 100; WEBP = b"RIFF\x00\x00\x00\x00WEBP" + b"0" * 50
# ---- 批次上傳 ----
cid = c.post("/api/courses", json={"title": "批次課", "lang": "en"}, headers=T).json()["id"]
files = [("files", (f"lesson{i}.mp4", b"video", "video/mp4")) for i in (1, 2, 3)]
subs = [("subtitles", ("lesson1.srt", srt("The word apple means 蘋果 in Chinese"))), ("subtitles", ("lesson2.srt", srt("The word banana means 香蕉 in Chinese")))]
r = c.post(f"/api/courses/{cid}/batches", files=files + subs, headers=T).json()
b = c.get(f"/api/courses/{cid}/batches", headers=T).json()[0]
ok("批次：字幕依檔名對應，2 支成功、1 支因無字幕失敗", b["completed"] == 2 and b["failed"] == 1 and len(b["videos"]) == 3)
ok("批次：單支失敗不影響其他支", len(r["items"]) == 3 and all(i["ok"] for i in r["items"]))
ok("批次：超過 10 支被擋", c.post(f"/api/courses/{cid}/batches", files=[("files", (f"{i}.mp4", b"v", "video/mp4")) for i in range(11)], headers=T).status_code == 400)
ok("批次：學生不能上傳", c.post(f"/api/courses/{cid}/batches", files=files, headers=S).status_code == 403)
failed = [v for v in b["videos"] if v["status"] == "failed"][0]
ok("批次：失敗項目可重試（仍失敗但不影響其他）", c.post(f"/api/videos/{failed['id']}/retry", headers=T).status_code == 200 and c.get(f"/api/courses/{cid}/batches", headers=T).json()[0]["completed"] == 2)
# ---- 影片掛載 ----
cid2 = c.post("/api/courses", json={"title": "掛載課", "lang": "en"}, headers=T).json()["id"]
c.patch(f"/api/courses/{cid2}", json={"status": "published"}, headers=T); c.patch(f"/api/courses/{cid}", json={"status": "published"}, headers=T)
c.post(f"/api/courses/{cid2}/enroll", json={"lines": "student@demo.com"}, headers=T)
vid = [v for v in b["videos"] if v["title"] == "lesson1"][0]["id"]
ok("掛載前，掛載課問不到內容", c.post(f"/api/courses/{cid2}/ask", json={"question": "apple 是什麼意思"}, headers=S).json()["refused"])
ok("掛載到另一門課", c.post(f"/api/videos/{vid}/mount", json={"course_id": cid2}, headers=T).status_code == 200)
vs = c.get(f"/api/courses/{cid2}/videos", headers=S).json(); ok("掛載課的影片列表標示為掛載", len(vs) == 1 and vs[0]["mounted"])
a = c.post(f"/api/courses/{cid2}/ask", json={"question": "apple 是什麼意思"}, headers=S).json(); ok("掛載後可在掛載課檢索", not a["refused"] and a["sources"][0]["video_id"] == vid)
other = {"Authorization": "Bearer " + c.post("/api/register", json={"name": "t2", "email": "t2@x.com", "password": "password1", "teacher_code": "teacher2026"}).json()["token"]}
cid_o = c.post("/api/courses", json={"title": "別人的課", "lang": "ja"}, headers=other).json()["id"]
ok("合併管理權限的教師可掛載到其他課程", c.post(f"/api/videos/{vid}/mount", json={"course_id": cid_o}, headers=T).status_code == 200)
ok("其他教師也可使用合併後的管理後台", c.get("/api/admin/stats", headers=other).status_code == 200)
ok("主課程不能解除掛載", c.delete(f"/api/videos/{vid}/mount/{cid}", headers=T).status_code == 400)
ok("掛載課的學生有權讀取該影片檔", c.get(f"/media/{vid}", headers=S).status_code == 200)
ok("解除掛載", c.delete(f"/api/videos/{vid}/mount/{cid2}", headers=T).status_code == 200)
ok("解除掛載不刪影片本身", any(v["id"] == vid for v in c.get(f"/api/courses/{cid}/videos", headers=T).json()))
c.post(f"/api/videos/{vid}/mount", json={"course_id": cid2}, headers=T)
ok("刪除主課程時，仍掛載在別處的影片移交而非刪除", c.delete(f"/api/courses/{cid}", headers=T).status_code == 200 and any(v["id"] == vid and not v["mounted"] for v in c.get(f"/api/courses/{cid2}/videos", headers=T).json()))
c.post(f"/api/courses/{cid2}/ask", json={"question": "apple 是什麼意思"}, headers=T)
ok("刪除影片清除課程 FAQ 快取", c.delete(f"/api/videos/{vid}", headers=T).status_code == 200 and not c.post(f"/api/courses/{cid2}/ask", json={"question": "apple 是什麼意思"}, headers=T).json().get("cached"))
# ---- 頭像 ----
up = lambda name, data, h=S: c.post("/api/me/avatar", files={"file": (name, data)}, headers=h)
ok("頭像：PNG 可上傳", up("a.png", PNG).status_code == 200 and c.get("/api/me", headers=S).json()["avatar"])
ok("頭像：JPEG、WebP 可上傳", up("a.jpg", JPG).status_code == 200 and up("a.webp", WEBP).status_code == 200)
ok("頭像：超過 1 MiB 被擋", up("a.png", b"\x89PNG" + b"0" * (1 << 20)).status_code == 400)
ok("頭像：副檔名是 png 但內容不是圖片被擋", up("a.png", b"<script>alert(1)</script>").status_code == 400)
ok("頭像：GIF 被擋", up("a.gif", b"GIF89a" + b"0" * 50).status_code == 400)
ok("頭像：本人可讀", c.get("/api/me/avatar", headers=S).status_code == 200)
ok("頭像：沒上傳的人讀不到別人的", c.get("/api/me/avatar", headers=T).status_code == 404)
ok("頭像：未登入不能讀", c.get("/api/me/avatar").status_code == 401)
ok("頭像：可刪除", c.delete("/api/me/avatar", headers=S).status_code == 200 and c.get("/api/me/avatar", headers=S).status_code == 404)
# ---- 忘記密碼 ----
sent = []; main.send_mail = lambda to, subj, body: sent.append((to, body))
r1 = c.post("/api/forgot", json={"email": "student@demo.com"}).json(); r2 = c.post("/api/forgot", json={"email": "nobody@x.com"}).json()
ok("忘記密碼：存在與不存在的帳號回應相同（防探測）", r1 == r2 and len(sent) == 1 and sent[0][0] == "student@demo.com")
code = sent[0][1].split("驗證碼是 ")[1][:6]; ok("驗證碼是 6 位數字", code.isdigit() and len(code) == 6)
c.post("/api/forgot", json={"email": "student@demo.com"}); ok("60 秒內重複申請不再寄信", len(sent) == 1)
ok("驗證碼錯誤提示剩餘次數", "還可嘗試 4 次" in c.post("/api/reset", json={"email": "student@demo.com", "code": "000000", "password": "newpass999"}).json()["detail"])
for _ in range(3): c.post("/api/reset", json={"email": "student@demo.com", "code": "000000", "password": "newpass999"})
ok("第 5 次錯誤後失效", "已失效" in c.post("/api/reset", json={"email": "student@demo.com", "code": "000000", "password": "newpass999"}).json()["detail"])
ok("失效後正確驗證碼也不能用", c.post("/api/reset", json={"email": "student@demo.com", "code": code, "password": "newpass999"}).status_code == 400)
with db() as d: d.execute("UPDATE resets SET ts=0"); d.execute("DELETE FROM resets")
c.post("/api/forgot", json={"email": "student@demo.com"}); code = sent[-1][1].split("驗證碼是 ")[1][:6]
with db() as d: d.execute("UPDATE resets SET exp=?", (time.time() - 1,))
ok("驗證碼過期被拒", c.post("/api/reset", json={"email": "student@demo.com", "code": code, "password": "newpass999"}).status_code == 400)
with db() as d: d.execute("DELETE FROM resets")
c.post("/api/forgot", json={"email": "student@demo.com"}); code = sent[-1][1].split("驗證碼是 ")[1][:6]
ok("新密碼太短被拒", c.post("/api/reset", json={"email": "student@demo.com", "code": code, "password": "short"}).status_code == 400)
ok("正確驗證碼重設成功並可用新密碼登入", c.post("/api/reset", json={"email": "student@demo.com", "code": code, "password": "newpass999"}).status_code == 200 and lg("student@demo.com", "newpass999").status_code == 200)
ok("驗證碼只能用一次", c.post("/api/reset", json={"email": "student@demo.com", "code": code, "password": "another999"}).status_code == 400)
S = H("student@demo.com", "newpass999")
# ---- 問題回報截圖 ----
img = lambda n, d: ("images", (n, d))
rp = lambda files, h=S: c.post("/api/reports", data={"category": "影片", "severity": "中", "descr": "測試"}, files=files, headers=h)
ok("回報：附 3 張截圖", rp([img("1.png", PNG), img("2.jpg", JPG), img("3.webp", WEBP)]).status_code == 200)
ok("回報：第 4 張被擋", rp([img(f"{i}.png", PNG) for i in range(4)]).status_code == 400)
ok("回報：非圖片被擋", rp([img("x.png", b"not an image")]).status_code == 400)
ok("回報：單張超過 10 MiB 被擋", rp([img("big.png", b"\x89PNG" + b"0" * (10 << 20))]).status_code == 400)
rows = c.get("/api/admin/reports", headers=A).json(); rid = [x for x in rows if x["n_images"] == 3][0]["id"]
ok("教師管理後台看得到截圖數並能讀取", c.get(f"/api/reports/{rid}/image/0", headers=A).status_code == 200)
ok("回報者本人可讀自己的截圖", c.get(f"/api/reports/{rid}/image/2", headers=S).status_code == 200)
other_student = c.post("/api/register", json={"name":"另一位學生","email":"other-student@demo.com","password":"password123"}).json()
OTHER = {"Authorization":"Bearer "+other_student["token"]}
ok("其他學生讀不到別人的截圖", c.get(f"/api/reports/{rid}/image/0", headers=OTHER).status_code == 404 and c.get(f"/api/reports/{rid}/image/9", headers=A).status_code == 404)
# ---- 每月配額 ----
main.USER_MONTHLY = 1
n_before = c.get("/api/admin/stats", headers=A).json()["questions"]; main.USER_MONTHLY = n_before + 100; main.SITE_MONTHLY = n_before
r = c.post("/api/courses/2/ask", json={"question": "て形怎麼變化"}, headers=T); ok("全站每月配額用完被擋", r.status_code == 429 and "全站" in r.json()["detail"])
main.SITE_MONTHLY = 3000; main.USER_MONTHLY = 0
r = c.post("/api/courses/2/ask", json={"question": "て形怎麼變化"}, headers=T); ok("個人每月配額訊息明確", r.status_code == 429 and "本月" in r.json()["detail"])
main.USER_MONTHLY = 100
# ---- 儀表板 ----
d = c.get("/api/dashboard", headers=S).json(); ok("學生儀表板：課程進度、今日剩餘、通知", d["role"] == "student" and all("done" in x for x in d["courses"]) and "remaining_today" in d and "unread" in d)
dt = c.get("/api/dashboard", headers=T).json(); ok("老師儀表板：近 7 天提問、拒答、題庫與處理失敗", dt["role"] == "teacher" and all(k in dt["courses"][0] for k in ("q7", "refused7", "quiz_count", "failed")))
# ---- 短影音分頁 ----
with db() as d:
    for i in range(4): d.execute("INSERT INTO shorts(course_id,question,script,evidence,status,generator,ts,creator) VALUES(1,?,?,?,'published','template',?,1)", (f"q{i}", json.dumps({"title": f"t{i}", "hook": "h", "scenes": [{"narration": "n", "cite": [1]}], "cta": "c"}), json.dumps([{"video_id": 1, "title": "x", "start": 0, "end": 1, "text": "t", "youtube_id": "", "has_file": False}]), time.time()))
S2 = H("student@demo.com", "newpass999"); p1 = c.get("/api/courses/1/shorts?limit=2", headers=S2).json()
p2 = c.get(f"/api/courses/1/shorts?limit=2&before={p1[-1]['id']}", headers=S2).json(); p3 = c.get(f"/api/courses/1/shorts?limit=2&before={p2[-1]['id']}", headers=S2).json()
ok("舊短影音 API 游標分頁：2＋2 筆且不重複", [len(p1), len(p2), len(p3)] == [2, 2, 0] and len({x["id"] for x in p1 + p2 + p3}) == 4)
