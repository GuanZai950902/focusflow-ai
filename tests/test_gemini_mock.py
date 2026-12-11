"""Gemini request-shape/error behavior with a mocked transport; no network or API usage."""
import urllib.error

import main
from fastapi import HTTPException


main.GEMINI = "mock-key"
main.MODE = "gemini"
main.EMBED_MODE = "gemini_qa_v2"
seen = []


def fake_gemini_post(path, body):
    seen.append((path, body))
    if path.endswith("batchEmbedContents"):
        return {"embeddings": [{"values": [1.0, 0.0]} for _ in body["requests"]]}
    return {"candidates": [{"content": {"parts": [{"text": "have/has 後面接過去分詞。[1]"}]}}]}


main.gemini_post = fake_gemini_post
assert main.embed(["課堂片段"], main.EMBED_MODE, "RETRIEVAL_DOCUMENT") == [[1.0, 0.0]]
assert seen[-1][1]["requests"][0]["taskType"] == "RETRIEVAL_DOCUMENT"
assert main.embed(["學生口語問題"], main.EMBED_MODE, "QUESTION_ANSWERING") == [[1.0, 0.0]]
assert seen[-1][1]["requests"][0]["taskType"] == "QUESTION_ANSWERING"
answer = main.generate("have 和 has 後面那個動詞怎麼變？", [{"title": "現在完成式", "start": 0, "text": "have 或 has 加上過去分詞"}], "en", [])
assert answer.endswith("[1]") and "不要求他照抄教材用詞" in seen[-1][1]["contents"][0]["parts"][0]["text"]


def fail_transport(path, body):
    raise urllib.error.URLError("mock offline")


main.gemini_post = fail_transport
try:
    main.generate("問題", [{"title": "課程", "start": 0, "text": "依據"}], "en", [])
except HTTPException as exc:
    assert exc.status_code == 502 and "連不上 Gemini" in exc.detail
else:
    raise AssertionError("Gemini network failure must be visible, not silently returned as a raw transcript")

try:
    main.make_script("問題", [{"title": "課程", "start": 0, "text": "依據"}], "en")
except HTTPException as exc:
    assert exc.status_code == 502 and "沒有建立腳本" in exc.detail
else:
    raise AssertionError("Gemini script failures must not silently fall back to a template")

def quota_transport(path, body):
    raise urllib.error.HTTPError("https://mock.invalid", 429, "quota exceeded", {}, None)

main.gemini_post = quota_transport
local_vectors = main.embed(["影片字幕片段"], "gemini_qa_v2", "RETRIEVAL_DOCUMENT")
main.store_segments(987654, [(0.0, 2.0, "這段測試字幕在 Gemini 向量額度不足後仍成功建立本機索引。")])
with main.db() as connection:
    saved_mode = connection.execute("SELECT value FROM app_config WHERE key='embedding_mode'").fetchone()[0]
    indexed_mode = connection.execute("SELECT mode FROM segments WHERE video_id=987654").fetchone()[0]
main.EMBED_MODE="gemini_qa_v2"; main.EMBED_FALLBACK=False; main.restore_embedding_preference()
main.gemini_post = lambda path, body: {"candidates":[{"content":{"parts":[{"text":"根據教材回答。[1]"}]}}]}
local_index_answer = main.generate("問題", [{"title":"課程","start":0,"text":"本機索引的來源片段"}], "en", [])
assert local_vectors == [main.local_embed("影片字幕片段")] and saved_mode == "local" and indexed_mode == "local" and main.EMBED_MODE == "local" and "[1]" in local_index_answer

print("Gemini mocked checks: passed=6, failed=0; quota fallback is local and generation remains Gemini-mocked")
