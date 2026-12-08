@echo off
chcp 65001 > nul
cd /d "%~dp0"
start "" http://localhost:8080
python -m memebot --mode paper --equity 126.90 --until 23:59 --serve 8080 --carry cloud_seed.json --state paper2.state --log audit_paper2.jsonl
pause
