"""LINE webhook and scope checks with a mocked LINE API; never sends real LINE messages."""
import base64
import hashlib
import hmac
import json

import main
from fastapi.testclient import TestClient
from main import app, db

c = TestClient(app)
def login(email, admin=False):
    response = c.post("/api/login", json={"email": email, "password": "demo12345", "admin": admin})
    return {"Authorization": "Bearer " + response.json()["token"]}

S = login("student@demo.com")
T = login("teacher@demo.com")
main.LINE = {"secret": "line-secret-for-test", "token": "line-token-for-test", "basic_id": ""}
sent = []
main.line_api = lambda path, payload: sent.append((path, payload))
assert main.line_configured()
code = c.post("/api/line/code", headers=S).json()["code"]


def webhook(event, signature_override=None):
    body = json.dumps({"events": [event]}, ensure_ascii=False, separators=(",", ":")).encode()
    signature = base64.b64encode(hmac.new(main.LINE["secret"].encode(), body, hashlib.sha256).digest()).decode()
    return c.post("/api/line/webhook", content=body, headers={"x-line-signature": signature_override or signature})


def event(event_id, text=None, postback=None):
    data = {"type": "message", "webhookEventId": event_id, "replyToken": "reply-" + event_id, "source": {"userId": "U-test"}}
    if postback is not None:
        data.update({"type": "postback", "postback": {"data": postback}})
    else:
        data["message"] = {"type": "text", "text": text or ""}
    return data


assert webhook(event("bind-1", code)).status_code == 200
with db() as connection:
    account = connection.execute("SELECT user_id FROM line_accounts WHERE line_user_id='U-test'").fetchone()
    student_id = connection.execute("SELECT id FROM users WHERE email='student@demo.com'").fetchone()[0]
assert account and account["user_id"] == student_id

no_video_id = c.post("/api/courses", json={"title": "LINE 無影片測試課", "lang": "en"}, headers=T).json()["id"]
assert c.patch(f"/api/courses/{no_video_id}", json={"status": "published"}, headers=T).status_code == 200
assert c.post(f"/api/courses/{no_video_id}/enroll", json={"lines": "student@demo.com"}, headers=T).status_code == 200

assert webhook(event("switch-1", "切換課程")).status_code == 200
quick = sent[-1][1]["messages"][0]["quickReply"]["items"]
assert len(quick) <= 4 and any(item["action"]["data"] == f"course_id={no_video_id}" for item in quick)

assert webhook(event("choose-empty", postback=f"course_id={no_video_id}")).status_code == 200
assert "尚未加入影片" in sent[-1][1]["messages"][0]["text"]
with db() as connection:
    assert connection.execute("SELECT current_course_id FROM line_accounts WHERE line_user_id='U-test'").fetchone()[0] == 0

english_id = next(x["id"] for x in c.get("/api/courses", headers=T).json() if x["lang"] == "en")
assert webhook(event("choose-ready", postback=f"course_id={english_id}")).status_code == 200
assert f"目前課程已切換為" in sent[-1][1]["messages"][0]["text"]
assert webhook(event("ask-1", "現在完成式的結構是什麼")).status_code == 200
assert "have 或 has" in sent[-1][1]["messages"][0]["text"] and "[1]" in sent[-1][1]["messages"][0]["text"]
with db() as connection:
    line_thread = connection.execute("SELECT user_id,current_course_id,conversation FROM line_accounts WHERE line_user_id='U-test'").fetchone()
    stored_line_turn = connection.execute("SELECT q,answer FROM questions WHERE user_id=? AND course_id=? AND conv=? ORDER BY id DESC LIMIT 1",
        (line_thread["user_id"], line_thread["current_course_id"], line_thread["conversation"])).fetchone()
assert stored_line_turn and stored_line_turn["q"] == "現在完成式的結構是什麼"
assert not any(path.startswith("/api/line/quiz") for path, payload in sent)

sent_before_duplicate = len(sent)
assert webhook(event("ask-1", "現在完成式的結構是什麼")).status_code == 200
assert len(sent) == sent_before_duplicate

assert webhook(event("bad-signature", "切換課程"), signature_override="invalid").status_code == 401
assert c.post(f"/api/courses/{english_id}/revoke/{student_id}", headers=T).status_code == 200
with db() as connection:
    row = connection.execute("SELECT current_course_id,conversation FROM line_accounts WHERE line_user_id='U-test'").fetchone()
assert row["current_course_id"] == 0 and row["conversation"] == ""

print("LINE mocked checks: passed=10, failed=0; webhook replies were mocked, no LINE API was called")
