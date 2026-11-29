# -*- coding: utf-8 -*-
"""重建 chunks.vector（4096 维字符 n-gram 哈希向量）。

用途：bm25 / hash 检索与产品识别都依赖该向量；若数据库经过裁剪或从旧库导入，
需要运行本脚本补齐。CPU 上 2 万条片段约 1~2 分钟，不依赖 GPU、不下载模型。

用法：
    python rebuild_char_vectors.py            # 默认 database 由 RAG_DB 决定
    python rebuild_char_vectors.py path/to/sms.sqlite3
"""
import io
import os
import sqlite3
import sys
import time
from pathlib import Path

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", line_buffering=True)

ROOT = Path(__file__).resolve().parent
DB = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(
    os.getenv("RAG_DB", ROOT / "data" / "sms.sqlite3"))
os.environ.setdefault("RAG_DB", str(DB))

from app.core import VECTORIZER  # noqa: E402  与线上检索用同一个向量器

if not DB.is_file():
    raise SystemExit(f"找不到数据库：{DB}")


def main():
    con = sqlite3.connect(DB)
    rows = con.execute("SELECT id, text FROM chunks ORDER BY id").fetchall()
    total = len(rows)
    print(f"数据库 {DB}")
    print(f"片段 {total} 条，开始重建字符向量（4096 维）…")
    t0 = time.time()
    B = 1000
    done = 0
    for start in range(0, total, B):
        batch = rows[start:start + B]
        matrix = VECTORIZER.transform([r[1] for r in batch]).astype("float32").toarray()
        con.executemany("UPDATE chunks SET vector=? WHERE id=?",
                        [(vec.tobytes(), cid) for (cid, _), vec in zip(batch, matrix)])
        con.commit()
        done += len(batch)
        if done % 5000 == 0 or done == total:
            print(f"  {done}/{total}  {done/max(time.time()-t0,1e-6):.0f} 条/秒")

    empty = con.execute("SELECT count(*) FROM chunks WHERE length(vector)=0").fetchone()[0]
    dims = con.execute("SELECT length(vector) FROM chunks LIMIT 1").fetchone()
    con.close()
    print(f"完成：{total} 条，用时 {time.time()-t0:.0f} 秒")
    print(f"自检：空向量 {empty} 条；单条字节数 {dims[0] if dims else 0}（4096×4 = 16384）")
    if empty:
        raise SystemExit("仍有空向量，请检查数据库是否被写保护")
    print("✅ 字符向量已就绪，bm25 / hash / 产品识别可正常使用")


if __name__ == "__main__":
    main()
