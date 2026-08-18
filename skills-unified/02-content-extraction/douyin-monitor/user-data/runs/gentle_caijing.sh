#!/bin/bash
# 财经补提：Groq whisper-large-v3-turbo（免费）替代阿里云百炼
cd "$(dirname "$0")/../.."
touch user-data/runs/gentle_caijing.log
echo "---- restart $(date '+%F %T') backend=groq ----" >> user-data/runs/gentle_caijing.log
n=0
while read -r vid; do
  [ -z "$vid" ] && continue
  n=$((n+1))
  f="user-data/extracted/$vid/transcript.txt"
  if [ -f "$f" ] && [ "$(wc -c < "$f")" -gt 200 ]; then echo "skip $vid" >> user-data/runs/gentle_caijing.log; continue; fi
  python3 scripts/transcribe_alt.py --video "$vid" --backend groq >> user-data/runs/gentle_caijing.log 2>&1
  if [ -f "$f" ] && [ "$(wc -c < "$f")" -gt 200 ]; then
    echo "ok $vid $(wc -c < "$f")" >> user-data/runs/gentle_caijing.log
  else
    echo "FAIL $vid" >> user-data/runs/gentle_caijing.log
  fi
  sleep 5
done < user-data/runs/retry_caijing_ids.txt
echo "GENTLE_CAIJING_DONE $n" >> user-data/runs/gentle_caijing.log
