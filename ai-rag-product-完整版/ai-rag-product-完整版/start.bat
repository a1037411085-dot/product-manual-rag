@echo off
chcp 65001 >nul
cd /d %~dp0
if not exist data\sms.sqlite3 (echo [!] 未找到 data\sms.sqlite3，请先阅读 README 第三节重建数据库 & pause & exit /b 1)
set RAG_DB=%~dp0data\sms.sqlite3
set RAG_RETRIEVER=hybrid
set RAG_MIN_SCORE=0.10
set EMBEDDING_PROVIDER=local
set EMBEDDING_MODEL=BAAI/bge-base-zh-v1.5
set RAG_RERANK=1
set RAG_RERANK_MODEL=BAAI/bge-reranker-base
set HF_ENDPOINT=https://hf-mirror.com
set PY=%~dp0.venv\Scripts\python.exe
if not exist "%PY%" set PY=python
echo 使用解释器: %PY%
echo 检索模式: %RAG_RETRIEVER%  阈值: %RAG_MIN_SCORE%
"%PY%" run_server.py
pause
