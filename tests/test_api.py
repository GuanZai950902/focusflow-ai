"""後端整合測試。執行：DATA_DIR=./data_test python seed.py 後，PYTHONPATH=. DATA_DIR=./data_test python tests/test_api.py
（每次需用全新的資料庫，因為測試會改密碼與鎖定帳號）"""
from fastapi.testclient import TestClient
from main import app
c = TestClient(app)
def lg(e,p="demo12345"): return c.post("/api/login",json={"email":e,"password":p})
def H(e): return {"Authorization":"Bearer "+lg(e).json()["token"]}
S,T = H("student@demo.com"),H("teacher@demo.com")
A = T  # 管理功能已併入教師角色
ok=lambda n,cond: print(("通過 " if cond else "失敗 ")+n)
# 授權
ok("學生只看到有修課的課", len(c.get("/api/courses",headers=S).json())==6)
r=c.post("/api/courses",json={"title":"草稿課","lang":"en"},headers=T); cid=r.json()["id"]
ok("新課程為草稿，學生看不到也進不去", len(c.get("/api/courses",headers=S).json())==6 and c.get(f"/api/courses/{cid}/videos",headers=S).status_code==403)
ok("學生不能管理名單", c.post(f"/api/courses/{cid}/enroll",json={"lines":"a@b.com"},headers=S).status_code==403)
# 修課名單匯入
r=c.post(f"/api/courses/{cid}/enroll",json={"lines":"student@demo.com\nnew1@x.com,12345678\nnew2@x.com\nbad-email\nteacher@demo.com"},headers=T).json()
ok(f"匯入: 加入{r['added']} 建立{r['created']} 略過{len(r['skipped'])}", r["added"]==2 and r["created"]==1 and len(r["skipped"])=="3" or (r["added"]==2 and r["created"]==1 and len(r["skipped"])==3))
ok("新學生用學號登入", lg("new1@x.com","12345678").status_code==200)
c.patch(f"/api/courses/{cid}",json={"status":"published","title":"改名課"},headers=T)
ok("發布後學生看得到", len(c.get("/api/courses",headers=S).json())==7)
srt="1\n00:00:00,000 --> 00:00:10,000\nThe past tense of go is went.\n\n2\n00:00:10,000 --> 00:00:20,000\nI have eaten sushi twice.\n"
r=c.post(f"/api/courses/{cid}/videos",data={"title":"V","youtube_url":"https://youtu.be/dQw4w9WgXcQ"},files={"subtitle":("a.srt",srt)},headers=T); vid=r.json()["id"]
ok("重複 YouTube 被擋", c.post(f"/api/courses/{cid}/videos",data={"title":"V2","youtube_url":"https://youtu.be/dQw4w9WgXcQ"},files={"subtitle":("a.srt",srt)},headers=T).status_code==400)
n=c.get("/api/notifications",headers=S).json(); ok("影片完成通知學生", any("處理完成" in i["text"] for i in n["items"]) and n["unread"]>=1)
c.post("/api/notifications/read",headers=S); ok("全部標為已讀", c.get("/api/notifications",headers=S).json()["unread"]==0)
# FAQ 與多輪
a=c.post(f"/api/courses/{cid}/ask",json={"question":"go 的過去式是什麼"},headers=S).json(); ok("第一次提問非快取", not a["cached"] and not a["refused"])
b=c.post(f"/api/courses/{cid}/ask",json={"question":"go 的過去式是什麼"},headers=S).json(); ok("相同問題命中 FAQ 快取", b["cached"])
f=c.post(f"/api/courses/{cid}/ask",json={"question":"那 eat 呢","conversation":a["conversation"]},headers=S).json(); ok("多輪追問帶上前文並答出", not f["refused"] and not f["cached"] and f["conversation"]==a["conversation"])
u_=c.post(f"/api/courses/{cid}/ask",json={"question":"量子力學是什麼","conversation":a["conversation"]},headers=S).json(); ok("同一對話裡的無關新問題仍拒答", u_["refused"])
c.delete(f"/api/courses/{cid}/faq",headers=T)
ok("清除 FAQ 後不再命中", not c.post(f"/api/courses/{cid}/ask",json={"question":"go 的過去式是什麼"},headers=T).json()["cached"])
# 進度
ok("觀看 50% 未完成", c.post(f"/api/videos/{vid}/watch",json={"pct":50},headers=S).json()["completed"]==False)
ok("觀看 85% 完成", c.post(f"/api/videos/{vid}/watch",json={"pct":85},headers=S).json()["completed"]==True)
ok("進度不會倒退", c.post(f"/api/videos/{vid}/watch",json={"pct":10},headers=S).json()["completed"]==True)
vs=c.get(f"/api/courses/{cid}/videos",headers=T).json(); ok("老師看到完成人數", vs[0]["done_count"]==1)
# 撤銷
c.post(f"/api/courses/{cid}/revoke/{c.get('/api/me',headers=S).json() and 2}",headers=T)
ok("撤銷後學生進不去", c.get(f"/api/courses/{cid}/videos",headers=S).status_code==403)
# 鎖定
for i in range(4): r=lg("student@demo.com","wrongpass")
ok("第4次失敗提示剩餘1次", "還可嘗試 1 次" in r.json()["detail"])
r=lg("student@demo.com","wrongpass"); ok("第5次失敗即鎖定", r.status_code==401 and "鎖定" in r.json()["detail"])
r=lg("student@demo.com"); ok("鎖定中連正確密碼也拒絕", r.status_code==429)
import main; main.db().execute("DELETE FROM login_fails").connection.commit()
# 角色整併後的管理入口
ok("獨立管理員示範帳號已移除", lg("admin@demo.com").status_code==401)
ok("教師可使用管理後台 API", c.get("/api/admin/stats",headers=T).status_code==200)
ok("學生不能使用管理後台 API", c.get("/api/admin/stats",headers=S).status_code==403)
s_=c.get("/api/admin/stats",headers=A).json(); ok(f"統計: 學生{s_['students']} 課程{s_['courses']} 提問{s_['questions']}", s_["questions"]>=4)
S=H("student@demo.com")
ok("公告發給學生", c.post("/api/admin/announce",json={"text":"系統維護"},headers=A).json()["sent"]>=2 and "系統公告" in c.get("/api/notifications",headers=S).json()["items"][0]["text"])
with main.db() as d: teacher_id=d.execute("SELECT id FROM users WHERE email='teacher@demo.com'").fetchone()[0]
ok("教師不能停用自己", c.patch(f"/api/admin/users/{teacher_id}",json={"active":False},headers=A).status_code==400)
# 問題回報
ok("學生可回報", c.post("/api/reports",data={"category":"影片","severity":"中","descr":"影片跳不到時間點"},headers=S).status_code==200)
ok("教師可提交問題回報", c.post("/api/reports",data={"category":"影片","severity":"低","descr":"教師回報測試"},headers=T).status_code==200)
rid=c.get("/api/admin/reports",headers=A).json()[0]["id"]; ok("教師更新回報狀態", c.patch(f"/api/admin/reports/{rid}",json={"status":"已解決","note":"已修"},headers=A).status_code==200)
# 個人資料
ok("改密碼需目前密碼", c.patch("/api/me",json={"password":"newpass123","current_password":"錯"},headers=S).status_code==400)
ok("改密碼成功", c.patch("/api/me",json={"password":"newpass123","current_password":"demo12345","name":"小明"},headers=S).status_code==200 and lg("student@demo.com","newpass123").status_code==200)
# 刪除
ok("刪影片", c.delete(f"/api/videos/{vid}",headers=T).status_code==200)
ok("刪課程", c.delete(f"/api/courses/{cid}",headers=T).status_code==200 and len(c.get("/api/courses",headers=T).json())==6)
other_teacher={"Authorization":"Bearer "+c.post("/api/register",json={"name":"t2","email":"t2@x.com","password":"password1","teacher_code":"teacher2026"}).json()["token"]}
ok("合併管理權限的教師可管理其他課程", c.patch("/api/courses/1",json={"title":"x"},headers=other_teacher).status_code==200)
