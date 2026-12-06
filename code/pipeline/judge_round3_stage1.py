#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""judge_round3_stage1.py — round3 全量 Stage 1 正确率（binary/numeric 从 CSV 读、semantic 走 sc3_、list 暂标 pending）。

用法：graphrag conda 环境。
"""
import csv
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from exceeds_expert_eval import _vote, SEMANTIC_CORRECT_PROMPT, _h

HERE = os.path.dirname(os.path.abspath(__file__))
CSV = os.path.join(HERE, "ragas_eval_out", "ragas_scores.csv")


def _to_correct(v):
    if v in ("1", "1.0", "1.00"):
        return 1
    if v in ("0", "0.0", "0.00"):
        return 0
    return None


def main():
    rows = list(csv.DictReader(open(CSV, encoding="utf-8")))
    byq = defaultdict(dict)
    for r in rows:
        byq[r["qid"]][r["tier"]] = r

    recs = []
    for q in sorted(byq, key=int):
        for tier in ("light", "heavy"):
            r = byq[q].get(tier)
            if not r:
                continue
            at = r["answer_type"]
            question = r["user_input"]
            gold = r["reference"]
            answer = r["response"]
            if at == "binary":
                correct = _to_correct(r.get("binary_correct"))
            elif at == "numeric":
                correct = _to_correct(r.get("numeric_correct"))
            elif at == "semantic":
                k = "sc3_" + _h(question + "||" + gold + "||" + answer)
                correct, votes = _vote(
                    SEMANTIC_CORRECT_PROMPT.format(question=question, gold=gold, answer=answer), k)
                print(f"q{q} {tier} semantic: correct={correct} votes={votes}", flush=True)
            else:  # list
                correct = None
            recs.append((q, tier, at, correct))

    print("\n=== 分题型 correct（list 除外，binary+numeric+semantic）===")
    for tier in ("light", "heavy"):
        n = 0
        c = 0
        wrong = []
        for q, t, at, corr in recs:
            if t == tier and corr is not None:
                n += 1
                c += corr
                if corr == 0:
                    wrong.append(q)
        print(f"{tier}: {c}/{n} = {c / max(n, 1):.4f}  错题={sorted(set(wrong))}")

    list_qs = sorted({q for q, t, at, c in recs if at == "list"})
    print(f"\nlist 待 C+ss 判分: {list_qs}")


if __name__ == "__main__":
    main()
