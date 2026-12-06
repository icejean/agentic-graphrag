#!/bin/bash
# pass3_orchestrator.sh — 等 round3 全量跑完后，自动：归档 round3 → 编译历次错题并集 → 起 pass@3(3轮)
set -u
HERE=/home/ubuntu/.openclaw/workspace/dataai-test/data/tax_documents
cd "$HERE" || exit 1
LOG=/tmp/pass3_orchestrator.log
exec >> "$LOG" 2>&1
echo "=== pass3_orchestrator 启动 $(date) ==="

# 1. 等 round3 完成：轮询 ragas_eval.py 进程；退出后再等判分批次落盘
while pgrep -f "ragas_eval.py --qids" > /dev/null; do
    sleep 60
done
# 等 ragas_scores.csv 变成 100 题结果（行数 > 100 才算全量跑完，之前只有 q2045/q2046 的 4 行）
for _ in $(seq 1 60); do
    ROWS=$(python3 -c "import csv;print(sum(1 for _ in csv.reader(open('$HERE/ragas_eval_out/ragas_scores.csv'))))" 2>/dev/null || echo 0)
    [ "$ROWS" -gt 100 ] && break
    sleep 30
done
echo "round3 完成，ragas_scores.csv 行数=$ROWS，$(date)"

# 2. 归档 round3 结果
mkdir -p round3
cp ragas_eval_out/q*.json round3/ 2>/dev/null
cp ragas_eval_out/ragas_scores.csv round3/ 2>/dev/null
echo "round3 已归档：$(ls round3/q*.json 2>/dev/null | wc -l) 个 q*.json"

# 3. 算硬正确率 + 识别 round3 错题（binary/numeric 有 corr 字段）
/usr/lib64/anaconda3/envs/graphrag/bin/python - "$HERE" <<'PY'
import csv, json, sys
from collections import defaultdict
HERE = sys.argv[1]
rows = list(csv.DictReader(open(f'{HERE}/ragas_eval_out/ragas_scores.csv')))
byq = defaultdict(dict)
for r in rows:
    byq[r['qid']][r['tier']] = r
def corr(r):
    at = r.get('answer_type','')
    if at == 'binary': return r.get('binary_correct')
    if at == 'numeric': return r.get('numeric_correct')
    return None
def is1(c): return c in ('1','1.0','1.00')
def is0(c): return c in ('0','0.0','0.00')
wrong = set()
res = {'light':[0,0], 'heavy':[0,0]}
for q, tiers in byq.items():
    for tier in ('light','heavy'):
        r = tiers.get(tier)
        if not r: continue
        c = corr(r)
        if c is None: continue  # semantic/list 不进这里
        if is1(c): res[tier][0]+=1; res[tier][1]+=1
        elif is0(c): res[tier][1]+=1; wrong.add(int(q))
for t in ('light','heavy'):
    a,b = res[t]
    print(f'硬正确率(binary+numeric) {t}: {a}/{b} = {a/max(b,1):.4f}')
print('round3 错题(binary/numeric):', sorted(wrong))
json.dump(sorted(wrong), open('/tmp/round3_wrong.json','w'))
PY

# 4. 编译历次错题并集（round1 根因10题 + 已fix钉题面 + round3 错题）
UNION=$(/usr/lib64/anaconda3/envs/graphrag/bin/python - <<'PY'
import json
r3 = set(json.load(open('/tmp/round3_wrong.json')))
hard = {58,55,746,1769,1222,13,1837,195,995,1202,  # round1 §5.6 根因 10 题
        1784,50,1475,1747}                          # 已 fix 钉题面（去重后新增）
u = sorted(r3 | hard)
print(','.join(str(x) for x in u))
PY
)
echo "历次错题并集（$(echo "$UNION" | tr ',' '\n' | wc -l) 题）：$UNION"

# 5. pass@3：3 轮，每轮归档
for i in 1 2 3; do
    echo "=== pass@3 第 $i 轮 $(date) ==="
    /usr/lib64/anaconda3/envs/graphrag/bin/python ragas_eval.py --qids "$UNION"
    mkdir -p pass3_round$i
    cp ragas_eval_out/q*.json pass3_round$i/ 2>/dev/null
    cp ragas_eval_out/ragas_scores.csv pass3_round$i/ 2>/dev/null
    echo "第 $i 轮完成 $(date)"
done
echo "=== pass@3 全部完成 $(date) ==="
