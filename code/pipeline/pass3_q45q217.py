#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pass3_q45q217.py — 对 round3 新暴露的语义错题 q45/q217 跑 3 轮 pass@3 + sc3_ 判分。"""
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from exceeds_expert_eval import _vote, SEMANTIC_CORRECT_PROMPT, _h

HERE = os.path.dirname(os.path.abspath(__file__))
PY = "/usr/lib64/anaconda3/envs/graphrag/bin/python"

results = []

for rnd in (1, 2, 3):
    print(f"=== round {rnd}: 跑 dsh ===", flush=True)
    subprocess.run([PY, "ragas_eval.py", "--qids", "45,217"], cwd=HERE, check=True)
    os.makedirs(f"pass3_q45q217_r{rnd}", exist_ok=True)
    for q in ("45", "217"):
        subprocess.run(["cp", f"ragas_eval_out/q{q}.json", f"pass3_q45q217_r{rnd}/"], check=True)
    for q in ("45", "217"):
        d = json.load(open(f"ragas_eval_out/q{q}.json", encoding="utf-8"))
        question = d["question"]
        gold = d["ground_truth"]
        for tier in ("light", "heavy"):
            ans = d[tier]["answer"]
            k = f"sc3pass3_{rnd}_" + _h(question + "||" + gold + "||" + ans)
            correct, votes = _vote(
                SEMANTIC_CORRECT_PROMPT.format(question=question, gold=gold, answer=ans), k)
            results.append((rnd, q, tier, correct))
            print(f"round{rnd} q{q} {tier}: correct={correct} votes={votes}", flush=True)

print("\n=== 3 轮 correct ===", flush=True)
for q in ("45", "217"):
    for tier in ("light", "heavy"):
        seq = [c for r, qq, t, c in results if qq == q and t == tier]
        print(f"q{q} {tier}: {seq}", flush=True)
