#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""subset_eval.py — 4 道 semantic/list 题（q746/q1202/q1222/q1837）的补判。

复用 exceeds_expert_eval 的 judge：semantic_correct（semantic）、C+ss（list）、溯源、踩坑、反向踩坑。
依赖 bonus_metric_out.json（这 4 题的 C/R）+ synthesis_soundness_web.csv（这 4 题的 ss）。
"""
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from exceeds_expert_eval import (
    _vote, _neo, extract_doc_ids, lookup_effect_level, build_cited_meta,
    build_reverse_cited_meta, TRAP_PROMPT, REVERSE_TRAP_PROMPT, SEMANTIC_CORRECT_PROMPT,
    traceability, _h,
)

QIDS = ["746", "1202", "1222", "1837"]
HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    bonus = json.load(open(os.path.join(HERE, "bonus_metric_out.json")))
    ss = {f"{r['qid']}:{r['tier']}": int(float(r["synthesis_soundness"]))
          for r in csv.DictReader(open(os.path.join(HERE, "synthesis_soundness_web.csv")))}

    rows = []
    for qid in QIDS:
        d = json.load(open(os.path.join(HERE, "ragas_eval_out", f"q{qid}.json")))
        for tier in ("light", "heavy"):
            rows.append({"qid": qid, "tier": tier, "answer_type": d["answer_type"],
                         "question": d["question"], "gold": d["ground_truth"],
                         "answer": d[tier]["answer"]})

    all_ids = set()
    for r in rows:
        all_ids |= extract_doc_ids(r["answer"])
    neo, drv = _neo()
    try:
        eff_map = lookup_effect_level(drv, neo, all_ids)
    finally:
        drv.close()

    print(f"{'qid':>5} {'tier':>5} {'type':>8} {'correct':>7} {'C':>5} {'R':>5} {'ss':>3} {'溯源':>4} {'踩坑':>4} {'反踩坑':>5}")
    for r in rows:
        qid, tier, atype = r["qid"], r["tier"], r["answer_type"]
        question, gold, answer = r["question"], r["gold"], r["answer"]
        C = bonus[qid][tier]["C"]
        R = bonus[qid][tier]["R"]
        s = ss.get(f"{qid}:{tier}", 1)
        if atype == "semantic":
            k = "sc3_" + _h(question + "||" + gold + "||" + answer)
            correct, _ = _vote(SEMANTIC_CORRECT_PROMPT.format(question=question, gold=gold, answer=answer), k)
        else:  # list
            correct = 1 if (C >= 0.9 and s == 1) else 0
        tr = traceability(gold, answer)
        cited_meta = build_cited_meta(extract_doc_ids(answer), eff_map)
        trap, _ = _vote(TRAP_PROMPT.format(cited_meta=cited_meta, question=question, answer=answer),
                        "tp3_" + _h(cited_meta + "||" + question + "||" + answer))
        rcited = build_reverse_cited_meta(extract_doc_ids(answer), eff_map)
        rtrap, _ = _vote(REVERSE_TRAP_PROMPT.format(cited_meta=rcited, gold=gold, question=question, answer=answer),
                         "rtp3_" + _h(rcited + "||" + question + "||" + gold + "||" + answer))
        print(f"{qid:>5} {tier:>5} {atype:>8} {str(correct):>7} {C:>5.2f} {R:>5.1f} {s:>3} {tr:>4} {str(trap):>4} {str(rtrap):>5}", flush=True)


if __name__ == "__main__":
    main()
