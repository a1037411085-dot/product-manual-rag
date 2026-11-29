# -*- coding: utf-8 -*-
"""从 语料/ 目录导入说明书，重建一个可用数据库。

用途：随包数据库丢失或需要重建时使用。默认写入 data/sms.sqlite3。
用法：
    python import_corpus.py                    # 导入 语料/*.txt
    python import_corpus.py --db path/to.db    # 指定目标数据库
"""
import argparse
import json
from pathlib import Path

from app import core

ROOT = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description="导入 语料/ 下的说明书文本")
    parser.add_argument("--db", default=str(ROOT / "data" / "sms.sqlite3"))
    parser.add_argument("--corpus", default=str(ROOT / "语料"))
    args = parser.parse_args()

    import os
    os.environ["RAG_DB"] = args.db
    core.DB_PATH = Path(args.db)
    core.init_db()

    manifest = json.loads((Path(args.corpus) / "manifest.json").read_text(encoding="utf-8"))
    seen = set()
    for item in manifest:
        pid = item["产品ID"]
        if pid not in seen:
            core.add_product(pid, item["产品"], [item["产品"]])
            seen.add(pid)
        text = (Path(args.corpus) / item["文件"]).read_text(encoding="utf-8")
        result = core.add_document(pid, item["版本"], item["类别"], item["标题"],
                                   item["来源"], text.encode("utf-8"))
        print(f"{item['文件']} -> {result}")
    with core.connect() as db:
        docs = db.execute("SELECT count(*) FROM documents").fetchone()[0]
        chunks = db.execute("SELECT count(*) FROM chunks").fetchone()[0]
    print(f"导入完成：{docs} 份文档，{chunks} 个片段")
    print("下一步：python rebuild_char_vectors.py（字符向量）")
    print("        python reindex.py（语义向量，需 torch）")


if __name__ == "__main__":
    main()
