#!/bin/bash
# 모의매매를 종료 시각(KST)까지 돌린다. 작업 1회는 최대 약 5시간 40분이며, 남으면 다음 작업을 이어서 띄운다.
set -u
BRANCH=ccr-e15dae99-2t8pjq
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
now=$(date +%s)
if [ -n "${UNTIL_INPUT:-}" ]; then   # 화면에서 시각을 넣어 시작한 경우: 다음에 오는 그 시각
  end_ts=$(date -d "$UNTIL_INPUT" +%s)
  [ "$end_ts" -le "$now" ] && end_ts=$(( end_ts + 86400 ))
  date -d "@$end_ts" '+%F %H:%M' > runs/until
  git add runs/until
fi
END=$(cat runs/until)
end_ts=$(date -d "$END" +%s)
if [ "$now" -ge "$end_ts" ]; then echo "already past $END"; exit 0; fi
job_deadline=$(( now + 340 * 60 ))

save() {  # $1 = 1이면 체크포인트도 함께 저장
  python tools/status_md.py runs/part1_cloud.jsonl runs/log.jsonl > runs/STATUS.md 2>/dev/null
  git add runs/log.jsonl runs/STATUS.md 2>/dev/null
  [ "${1:-0}" = 1 ] && git add -f runs/bot.state 2>/dev/null
  git diff --cached --quiet && return 0
  git commit -q -m "paper-run: log $(date '+%m-%d %H:%M')"
  for i in 1 2 3; do
    git pull -q --rebase origin "$BRANCH" && git push -q origin "HEAD:$BRANCH" && return 0
    sleep 5
  done
  echo "push failed"
}

PYTHONUNBUFFERED=1 python -m memebot --mode paper --equity 126.90 --until "$(date -d "$END" +%H:%M)" \
  --carry cloud_seed.json --state runs/bot.state --log runs/log.jsonl --quiet &
BOT=$!
last=$(date +%s)
sleep 60; save 0
while kill -0 $BOT 2>/dev/null; do
  sleep 20
  now=$(date +%s)
  if [ "$now" -ge "$job_deadline" ]; then kill $BOT; wait $BOT 2>/dev/null; break; fi
  if [ $(( now - last )) -ge 600 ]; then save 0; last=$now; fi
done
save 1
if [ "$(date +%s)" -lt $(( end_ts - 300 )) ]; then
  gh workflow run paper-run.yml --ref "$BRANCH" || echo "dispatch failed: needs manual trigger"
fi
