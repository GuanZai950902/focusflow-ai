"""Re-embed real transcript segments for Gemini question-answer retrieval; skips demo captions.

Dry-run is the default. Applying sends one Gemini embedding batch per 50 segments.
Back up DATA_DIR before using --apply.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import main


def main_cli() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="write updated vectors (uses Gemini API quota)")
    args = parser.parse_args()

    if not main.GEMINI:
        parser.error("請先在本機 .env 設定 GEMINI_API_KEY")

    with main.db() as connection:
        rows = connection.execute(
            "SELECT s.id,s.text FROM segments s JOIN videos v ON v.id=s.video_id WHERE s.mode!=? AND v.source_subs NOT LIKE 'demo:%' ORDER BY s.id",
            (main.EMBED_MODE,),
        ).fetchall()
    total = len(rows)
    print(f"待更新片段：{total}；目標向量格式：{main.EMBED_MODE}")
    if not total:
        print("所有索引都已是目前格式。")
        return 0
    if not args.apply:
        print(f"預估最多 {((total + 49) // 50)} 次 Gemini Embeddings 批次呼叫。")
        print("先備份資料，再加上 --apply 才會呼叫 API 並寫入新向量。")
        return 0

    for offset in range(0, total, 50):
        batch = rows[offset:offset + 50]
        vectors = main.embed([row["text"] for row in batch], main.EMBED_MODE, "RETRIEVAL_DOCUMENT")
        with main.db() as connection:
            connection.executemany(
                "UPDATE segments SET vec=?,mode=? WHERE id=?",
                [(json.dumps(vector), main.EMBED_MODE, row["id"]) for row, vector in zip(batch, vectors)],
            )
        print(f"已更新 {min(offset + len(batch), total)}/{total}")

    with main.db() as connection:
        connection.execute("DELETE FROM faqs WHERE mode!=?", (main.EMBED_MODE,))
    print("完成。舊 FAQ 快取已清除，新問題會建立新版快取。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main_cli())
