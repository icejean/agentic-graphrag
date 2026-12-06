#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""audit_q1222_sc3.py — 对 q1222 三道 semantic 轮次重判 sc3，坐实 judge 方差。

背景：q1222 重档 r2 原判「对」(1)、本轮重算判「错」(0)，两者都是 3/3 一致票。
为判断到底是真方向性错还是 judge 抖动，这里用 N=7 票、独立缓存前缀（sc3audit_）
重判 6 个 (round × tier) 组合，看票型是否收敛。

用法（graphrag conda 环境）：
  /usr/lib64/anaconda3/envs/graphrag/bin/python audit_q1222_sc3.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from exceeds_expert_eval import _vote, SEMANTIC_CORRECT_PROMPT, _h

N = 7  # 多取几票，看收敛


def main():
    print(f"=== q1222 重判 sc3（N={N} 票，独立缓存前缀 sc3audit_）===\n")
    for rnd in (1, 2, 3):
        d = json.load(open(f"pass3_round{rnd}/q1222.json", encoding="utf-8"))
        q = d["question"]
        gold = d["ground_truth"]
        for tier in ("light", "heavy"):
            ans = d[tier]["answer"]
            prompt = SEMANTIC_CORRECT_PROMPT.format(question=q, gold=gold, answer=ans)
            key = f"sc3audit_{rnd}_{tier}_" + _h(q + "||" + gold + "||" + ans)
            correct, votes = _vote(prompt, key, n=N)
            n1 = votes.count(1)
            print(f"q1222 r{rnd} {tier:6s}: 1票={n1}/{len(votes)}  多数={correct}  票型={votes}", flush=True)
    print("\n=== 完成 ===", flush=True)


if __name__ == "__main__":
    main()
