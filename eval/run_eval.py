"""檢索品質評測：python eval/run_eval.py   （會用暫存資料庫，不影響你的資料）
指標：該答的題目 → 首位來源是否正確（Top-1）、前幾名來源是否包含正確片段（Top-N）、是否被誤拒答；
      不該答的題目 → 是否正確拒答。結果寫入 eval/RESULTS.md。
想比較兩種模式：先 `set GEMINI_API_KEY=你的金鑰` 再跑一次，把兩份結果並列。"""
import json, os, subprocess, sys, tempfile, time
from pathlib import Path
ROOT = Path(__file__).parent.parent
os.environ["DATA_DIR"] = tempfile.mkdtemp(); os.environ["USER_MONTHLY"] = os.environ["SITE_MONTHLY"] = "100000"
subprocess.run([sys.executable, str(ROOT / "seed.py")], env=os.environ, check=True, capture_output=True)
sys.path.insert(0, str(ROOT))
import main
from fastapi.testclient import TestClient
c = TestClient(main.app)
H = {"Authorization": "Bearer " + c.post("/api/login", json={"email": "admin@demo.com", "password": "demo12345", "admin": True}).json()["token"]}
cid = {r["lang"]: r["id"] for r in c.get("/api/courses", headers=H).json()}
Q = json.load(open(Path(__file__).parent / "questions.json", encoding="utf-8"))
rows, pos, neg = [], [], []
for q in Q:
    r = c.post(f"/api/courses/{cid[q['course']]}/ask", json={"question": q["q"]}, headers=H).json()
    if q.get("expect_refuse"):
        good = r["refused"]; neg.append(good); rows.append((q["q"], "應拒答", "拒答" if r["refused"] else "誤答：" + r["sources"][0]["title"], good, "")); continue
    hit = lambda s: q["expect_video"] in s["title"] and q["expect_contains"] in s["text"]
    top1 = bool(r["sources"]) and hit(r["sources"][0]); anyn = any(hit(s) for s in r["sources"])
    pos.append((top1, anyn, r["refused"])); sc = f"{r['sources'][0]['score']}" if r["sources"] else "-"
    rows.append((q["q"], f"{q['expect_video']}／{q['expect_contains']}", "誤拒答" if r["refused"] else (r["sources"][0]["title"] + f"（{r['sources'][0]['start']:.0f}s）"), top1, f"相似度 {sc}"))
n = len(pos); t1 = sum(p[0] for p in pos); tn = sum(p[1] for p in pos); fr = sum(p[2] for p in pos); nr = sum(neg)
mode = "Gemini" if main.GEMINI else "離線（n-gram 向量，未使用 Gemini）"
md = [f"# 檢索品質評測結果", f"", f"- 模式：{mode}　門檻：{main.MIN_SCORE}　日期：{time.strftime('%Y-%m-%d')}",
      f"- 資料：6 支教學字幕（英文 3、日文 3），共 {len(Q)} 題（該答 {n}、不該答 {len(neg)}）", "",
      f"| 指標 | 結果 |", f"|---|---|", f"| 首位來源正確（Top-1） | {t1}/{n}（{t1/n:.0%}） |", f"| 前幾名來源含正確片段 | {tn}/{n}（{tn/n:.0%}） |",
      f"| 該答卻被拒答 | {fr}/{n} |", f"| 不該答的題目正確拒答 | {nr}/{len(neg)}（{nr/len(neg):.0%}） |", "",
      "| 問題 | 預期 | 實際 | 結果 | 備註 |", "|---|---|---|---|---|"] + [f"| {a} | {b} | {d} | {'✓' if g else '✗'} | {e} |" for a, b, d, g, e in rows]
(Path(__file__).parent / "RESULTS.md").write_text("\n".join(md) + "\n", encoding="utf-8")
print("\n".join(md))
