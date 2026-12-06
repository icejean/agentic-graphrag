#!/bin/bash
# pass3_q909_run.sh — 对 round3 漏掉的错题 q909（list）补跑 3 轮 pass@3（轻/重两档）。
# 只跑答案 + 归档，判分（C+ss）另由 trust_axis_recompute.py 统一做。
set -u
HERE=/home/ubuntu/.openclaw/workspace/dataai-test/data/tax_documents
cd "$HERE" || exit 1
PY=/usr/lib64/anaconda3/envs/graphrag/bin/python
LOG=/tmp/pass3_q909.log
exec >> "$LOG" 2>&1
echo "=== pass3 q909 启动 $(date) ==="

for i in 1 2 3; do
    echo "=== pass3 q909 第 $i 轮 $(date) ==="
    $PY ragas_eval.py --qids 909
    mkdir -p "pass3_q909_r$i"
    cp ragas_eval_out/q909.json "pass3_q909_r$i/" 2>/dev/null
    cp ragas_eval_out/ragas_scores.csv "pass3_q909_r$i/" 2>/dev/null
    echo "第 $i 轮完成 $(date)"
done
echo "=== pass3 q909 全部完成 $(date) ==="
