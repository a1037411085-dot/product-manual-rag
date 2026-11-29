# 产品说明书智能问答系统（混合检索版）

RAI-604 人工智能期末大作业 · 方向 5：RAG 知识库问答系统

基于检索增强生成（RAG）的产品说明书问答系统。检索采用 **BM25 + bge 中文语义向量（RRF 融合）+ cross-encoder 重排**，生成为 GLM-4-Flash。

| 指标 | 数值 |
|---|---|
| 测试集正确率（179 题） | **56.4%**（101/179） |
| 检索 Hit@5 | 68.0%（开发集）/ 60.8%（测试集） |
| 拒答准确率 | 32/36 |
| 忠实度 / 相关性（人工 0–2） | 0.625 / 0.613 |
| 端到端延迟 P50 | 约 2.5 s |

---

## 一、包内已包含什么

**数据库已随包提供，无需重建即可运行。**

```
data/sms.sqlite3        约 472 MB
  ├── 15 个产品、22,686 个片段
  ├── chunks.vector      4096 维字符向量（bm25 / hash 检索与产品识别依赖）
  └── semantic_vectors   bge-base-zh 语义向量（768 维，22,686 条）
```

若数据库缺失或损坏，按第五节重建。

## 二、快速开始（三步）

### 1. 安装依赖

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

`requirements.txt` 含 11 项：fastapi、pydantic、uvicorn、python-multipart、numpy、scikit-learn、pypdf、openpyxl、**torch、sentence-transformers、faiss-cpu**。

> 后三项用于语义检索与重排。**缺失时 semantic 模式会 503，hybrid 会静默退化为纯 BM25**（接口仍返回 200）。启动后请用下面的状态接口确认。

### 2. 配置模型

把下面的内容写入 `data/sms.llm.json`，填入自己的 API Key（**不要提交到仓库**）：

```json
{"provider_id": "custom", "model": "glm-4-flash",
 "base_url": "https://open.bigmodel.cn/api/paas/v4",
 "answer_mode": "llm", "keys": {"custom": "你的API Key"}}
```

### 3. 启动

**Windows 一键启动：** 双击 `start.bat`（已设好 `RAG_DB`、`RAG_RETRIEVER=hybrid`、阈值 0.10、模型与镜像）。

**手动命令行：**

```powershell
$env:RAG_DB="$PWD\data\sms.sqlite3"
$env:RAG_RETRIEVER="hybrid"
$env:RAG_MIN_SCORE="0.10"
$env:EMBEDDING_PROVIDER="local"
$env:EMBEDDING_MODEL="BAAI/bge-base-zh-v1.5"
$env:RAG_RERANK="1"
$env:HF_ENDPOINT="https://hf-mirror.com"      # 国内下载模型用
.\.venv\Scripts\python.exe run_server.py
```

浏览器打开终端提示的地址（通常 http://127.0.0.1:8000/）。

首次运行会下载两个模型（bge-base 约 400 MB、bge-reranker-base 约 600 MB）。已缓存时可设 `HF_HUB_OFFLINE=1` 离线运行。

### 4. 启动后自检

```powershell
curl http://127.0.0.1:8000/api/rag/status
```

期望返回：

```json
{"retriever":"hybrid","chunks":22686,"indexed_chunks":22686,
 "llm_configured":true,"bm25":{"built":true}}
```

- `llm_configured` 为 `false` → `data/sms.llm.json` 没配好
- `indexed_chunks` 为 0 或远小于 22686 → 语义向量缺失，hybrid 会退化为纯 BM25

## 三、检索模式

| 模式 | 依赖 | 说明 |
|---|---|---|
| `hybrid`（推荐） | 字符向量 + 语义向量 + 重排模型 | Hit@5 68%（开发集） |
| `bm25` | 字符向量 + FTS5 索引 | Hit@5 50% |
| `hash` | 字符向量 | 代码默认值，最轻量 |
| `semantic` | 语义向量 | 仅语义检索，Hit@5 50% |

> 四种模式都依赖 `chunks.vector`（字符向量）。该列若为空，bm25 / hash 与产品识别会抛
> `shapes (4096,) and (0,) not aligned` 异常——按第五节第一条修复。

## 四、项目结构

```
├── app/
│   ├── core.py              检索与生成主流程（hybrid_retrieve、reranker、证据门控）
│   ├── bm25.py              BM25 候选（SQLite FTS5）
│   ├── semantic.py          语义检索（FAISS）
│   ├── query.py             查询理解（术语映射、指代改写、型号抽取、转人工识别）
│   ├── cleaning.py          清洗与按行分块
│   ├── main.py              FastAPI 服务
│   └── static/              前端页面
├── prompts/answer.txt       系统提示词 v2.1（10 条规则）
├── 语料/                    15 份说明书原文 + manifest.json + 统计.json
├── 测试集/                  CHAM-QA v7.1（249 / 179 / 70 题 + 冻结清单）
├── 评估结果/                逐题结果、失败归因、改进实验总表、问答实录、图表
├── docs/                    期末报告、改动说明、结论证据表、失败分析
├── data/                    数据库与模型配置
├── start.bat                一键启动
├── import_corpus.py         从 语料/ 导入重建数据库
├── rebuild_char_vectors.py  重建字符向量（秒级，无需模型）
├── reindex.py               重建语义向量（需 torch）
└── requirements.txt
```

## 五、重建与修复

### 情形 1：bm25 / hash 报 `shapes (4096,) and (0,) not aligned`

字符向量为空。执行：

```powershell
.\.venv\Scripts\python.exe rebuild_char_vectors.py
```

该脚本不下载模型、CPU 约 5 秒，完成后自检空向量数。

### 情形 2：语义检索不可用 / `indexed_chunks` 为 0

```powershell
.\.venv\Scripts\python.exe reindex.py        # 重建 bge 语义向量，CPU 约 20 分钟
```

注意：`reindex.py` **只重建语义向量，不重建字符向量**，两者是不同的向量。

### 情形 3：数据库整体丢失

```powershell
.\.venv\Scripts\python.exe import_corpus.py          # 从 语料/ 导入 15 份说明书
.\.venv\Scripts\python.exe rebuild_char_vectors.py   # 字符向量（秒级）
.\.venv\Scripts\python.exe reindex.py                # 语义向量（需 torch）
```

`seed.py` 导入的是演示数据（依赖 `data/demo_knowledge.json`），**不用于本项目的 15 份产品语料**。

## 六、复现评估

**本报告 56.4% 用的评测脚本是 `eval_chamqa.py`**（关键词分隔符 + 单位 + 区间归一化）：

```powershell
.\\.venv\\Scripts\\python.exe eval_chamqa.py            # 测试集 179 题，约 8 分钟
.\\.venv\\Scripts\\python.exe eval_chamqa.py --limit 5  # 冒烟测试
.\\.venv\\Scripts\\python.exe eval_chamqa.py --set dev  # 开发集 70 题
```

输出：`reports/eval_chamqa/summary.json`、`逐题结果.json`、`问答实录.xlsx`（含每题问题、状态、答案、判分）。

`benchmark.py` 是仓库原有的基线对照脚本（仅支持 hash / bm25 / semantic，不含 hybrid），
依赖 `data/eval_extended.json`（已随包提供），可用于复现早期基线数字。

主要对照：

| 版本 | 检索 | 正确率（179 题） |
|---|---|---|
| v1 | 字符 hash，阈值 0.16 | 37.4% |
| v2 | BM25，阈值 0.10 | 44.1% |
| v3 | BM25 + bge（RRF） | 51.4% |
| v4 | v3 + cross-encoder 重排 | 55.9% |
| **v5** | v4 + BM25 候选直取 | **56.4%** |

检索方式对照（开发集 50 题）：

| 检索方式 | Hit@1 | Hit@3 | Hit@5 |
|---|---|---|---|
| 随机基线 | 0.7% | 0.7% | 0.7% |
| 字符 n-gram | 22.0% | 36.0% | 46.0% |
| BM25 | 22.0% | 38.0% | 50.0% |
| 语义（MiniLM） | 6.0% | 12.0% | 24.0% |
| 语义（bge-base） | 32.0% | 44.0% | 50.0% |
| 混合（RRF） | 28.0% | 54.0% | 56.0% |
| **混合 + 重排** | **32.0%** | **56.0%** | **68.0%** |

## 七、已知局限

1. **判分口径**：正确率按关键词匹配统计，衡量字面吻合度，对改写型答案存在系统性惩罚——更强的生成模型（glm-4.6）在此口径下得分反而更低。
2. **样本量**：179 题的 95% 置信区间宽度约 14 个百分点。
3. **题集缺陷**：4 道负例题（11%）经核查实为可答问题；未修改题集，剔除后正确率 57.1%。
4. **算力成本**：语义索引 CPU 约 20 分钟；建议 GPU 或分发预建索引。
5. **产品分布不均**：最多 55 题、最少 1 题。

## 八、变更记录

- **2026-11-29 修复**（对应仓库 issue #1）：
  1. 恢复被裁剪的 `chunks.vector`（字符向量），修复 bm25 / hash 与产品识别报错；
  2. `requirements.txt` 补 `torch`、`sentence-transformers`、`faiss-cpu`；
  3. 重写 README，明确数据库随包提供、体积与重建流程；
  4. 新增 `rebuild_char_vectors.py`，修正《数据库说明》中"reindex 重建字符向量"的错误表述；
  5. `core.py` 增加数据库默认路径回退（`rag.sqlite3` 不存在时用 `sms.sqlite3`），新增 `start.bat`。

## 九、学术诚信

语料为公开渠道获取的产品说明书，仅用于教学研究。模型 API Key 不随包分发。外部方法与数据已在报告第二章标注引用。

## 十、许可

仅用于 RAI-604 课程作业，未经许可不得用于商业用途。
