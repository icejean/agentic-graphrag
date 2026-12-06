#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pass3_judge_3semantic.py — 对 14 题并集里的 3 道 semantic(q1202/q1222/q1837)读已归档的 3 轮答案判 sc3_。"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from exceeds_expert_eval import _vote, SEMANTIC_CORRECT_PROMPT, _h

for q in ("1202", "1222", "1837"):
    for rnd in (1, 2, 3):
        d = json.load(open(f"pass3_round{rnd}/q{q}.json", encoding="utf-8"))
        question = d["question"]
        gold = d["ground_truth"]
        for tier in ("light", "heavy"):
            ans = d[tier]["answer"]
            k = f"sc3pass3_{rnd}_" + _h(question + "||" + gold + "||" + ans)
            correct, votes = _vote(
                SEMANTIC_CORRECT_PROMPT.format(question=question, gold=gold, answer=ans), k)
            print(f"q{q} round{rnd} {tier}: correct={correct} votes={votes}", flush=True)

print("\n=== 3 道 semantic 3 轮判分完成 ===", flush=True)
