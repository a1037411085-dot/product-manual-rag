# -*- coding: utf-8 -*-
"""CHAM-QA 评测脚本：跑测试集、按报告口径判分、输出逐题实录。

用法：
    python eval_chamqa.py                        # 全部 179 题
    python eval_chamqa.py --limit 10             # 冒烟测试
    python eval_chamqa.py --set dev              # 用开发集（70 题）
    python eval_chamqa.py --retriever bm25       # 换检索器

判分口径（与报告一致）：
  1. 关键词按「、；;，,」拆分后逐项匹配（原实现只按「、」，是缺陷，已修）
  2. 单位归一化：L/升、ml/毫升、kg/公斤/千克、A/安、W/瓦、Hz/赫兹、℃/度
  3. 区间写法归一化：~ ～ — – 至 到 统一为 -
  4. 负例题要求 status == no_answer；转人工要求 status == handoff
"""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SPLIT = re.compile(r"[、；;，,]")
UNITS = [
    (re.compile(r"(\d+(?:\.\d+)?)\s*(?:升|公升|l)\b", re.I), "l"),
    (re.compile(r"(\d+(?:\.\d+)?)\s*(?:毫升|ml)\b", re.I), "ml"),
    (re.compile(r"(\d+(?:\.\d+)?)\s*(?:公斤|千克|kg)\b", re.I), "kg"),
    (re.compile(r"(\d+(?:\.\d+)?)\s*(?:安培|安|a)\b", re.I), "a"),
    (re.compile(r"(\d+(?:\.\d+)?)\s*(?:瓦特|瓦|w)\b", re.I), "w"),
    (re.compile(r"(\d+(?:\.\d+)?)\s*(?:赫兹|hz)\b", re.I), "hz"),
    (re.compile(r"(\d+(?:\.\d+)?)\s*(?:摄氏度|度|℃)"), r"\1c"),
]
RANGE = re.compile(r"\s*(?:~|～|—|–|至|到)\s*")


def norm(text):
    s = re.sub(r"\s+", "", str(text or "")).lower()
    for pattern, token in UNITS:
        s = pattern.sub(lambda m, t=token: m.group(1) + t if isinstance(t, str) else t, s)
    return RANGE.sub("-", s)


def judge(keyword, answer):
    terms = [t.strip() for t in SPLIT.split(str(keyword or "")) if t.strip()]
    haystack = norm(answer)
    return bool(terms) and all(norm(t) in haystack for t in terms)


def load_cases(path):
    from openpyxl import load_workbook
    ws = load_workbook(path)["题目"]
    cases = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row[0]:
            continue
        cases.append({"id": str(row[0]), "产品": str(row[1] or ""), "产品ID": str(row[2] or ""),
                      "题型": str(row[3] or ""), "问题": str(row[4] or ""),
                      "标准答案": str(row[5] or ""), "关键词": str(row[6] or "").strip(),
                      "证据": str(row[7] or "")})
    return cases


def main():
    parser = argparse.ArgumentParser(description="CHAM-QA 评测")
    parser.add_argument("--set", choices=["test", "dev"], default="test")
    parser.add_argument("--limit", type=int, default=0, help="只跑前 N 题（冒烟测试）")
    parser.add_argument("--retriever", default=os.getenv("RAG_RETRIEVER", "hybrid"))
    parser.add_argument("--output", default="reports/eval_chamqa")
    args = parser.parse_args()

    os.environ["RAG_RETRIEVER"] = args.retriever
    os.environ.setdefault("RAG_DB", str(ROOT / "data" / "sms.sqlite3"))

    xlsx = ROOT / "测试集" / ("CHAM-QA_v7.1_test179题.xlsx" if args.set == "test"
                              else "CHAM-QA_v7.1_dev70题.xlsx")
    if not xlsx.exists():
        raise SystemExit(f"找不到测试集：{xlsx}")

    from app import core, llm_config
    cases = load_cases(xlsx)
    if args.limit:
        cases = cases[:args.limit]
    print(f"题集：{xlsx.name}，共 {len(cases)} 题；检索器 {args.retriever}；阈值 "
          f"{os.getenv('RAG_MIN_SCORE', '未设置')}")

    rows = []
    t0 = time.time()
    for i, c in enumerate(cases, 1):
        keyword = c["关键词"]
        handoff = keyword == "__HANDOFF__" or c["题型"] == "转人工"
        try:
            answer = core.ask(c["问题"],
                              product_id=(None if handoff else c["产品ID"] or None),
                              version=(None if handoff else "1.0"))
        except Exception as error:
            answer = {"status": "error", "answer": f"{type(error).__name__}: {error}"}
        status = answer.get("status")
        text = str(answer.get("answer") or "")
        if handoff:
            ok = status == "handoff"
        elif keyword == "__REFUSE__" or c["题型"].startswith("负例"):
            ok = status == "no_answer"
        else:
            ok = status == "answered" and judge(keyword, text)
        rows.append({**c, "状态": status, "系统答案": text, "判对": ok,
                     "引用数": len(answer.get("sources") or [])})
        if i % 20 == 0:
            print(f"  {i}/{len(cases)}  {time.time()-t0:.0f}s")

    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=True)
    ok_n = sum(1 for r in rows if r["判对"])
    by_type = {}
    for r in rows:
        d = by_type.setdefault(r["题型"], [0, 0])
        d[1] += 1
        if r["判对"]:
            d[0] += 1
    summary = {"题集": xlsx.name, "检索器": args.retriever, "阈值": os.getenv("RAG_MIN_SCORE"),
               "题数": len(rows), "正确": ok_n, "正确率": round(ok_n / len(rows), 4),
               "分题型": {k: f"{v[0]}/{v[1]}" for k, v in by_type.items()},
               "耗时秒": round(time.time() - t0)}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "逐题结果.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")

    # 输出 Excel 实录
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        wb = Workbook()
        ws = wb.active
        ws.title = "评测结果"
        head = ["序号", "题目ID", "产品", "题型", "问题", "系统状态", "系统答案", "关键词", "标准答案", "判分"]
        ws.append(head)
        fill_ok = PatternFill("solid", fgColor="E8F0E4")
        fill_bad = PatternFill("solid", fgColor="FBEAE8")
        for i, r in enumerate(rows, 1):
            ws.append([i, r["id"], r["产品"], r["题型"], r["问题"], r["状态"], r["系统答案"],
                       r["关键词"], r["标准答案"], "正确" if r["判对"] else "错误"])
            for cell in ws[ws.max_row]:
                cell.fill = fill_ok if r["判对"] else fill_bad
                cell.alignment = Alignment(vertical="top", wrap_text=True)
        for c in range(1, len(head) + 1):
            ws.cell(row=1, column=c).font = Font(bold=True, color="FFFFFF")
            ws.cell(row=1, column=c).fill = PatternFill("solid", fgColor="1F3A5F")
        wb.save(out / "问答实录.xlsx")
    except Exception as error:
        print("Excel 输出跳过：", error)

    print("\n=== 结果 ===")
    print(f"  正确 {ok_n}/{len(rows)} = {ok_n/len(rows)*100:.1f}%")
    for t, v in sorted(by_type.items(), key=lambda kv: -kv[1][1]):
        print(f"    {t:<14}{v[0]}/{v[1]}")
    print(f"  用时 {time.time()-t0:.0f}s，输出目录 {out}")


if __name__ == "__main__":
    main()
