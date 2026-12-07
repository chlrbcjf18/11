@echo off
chcp 65001 > nul
cd /d "%~dp0"
start "" http://localhost:8080
python -m memebot --mode paper --equity 126.90 --hours 3 --serve 8080 --state paper.state --log audit_paper.jsonl
pause
