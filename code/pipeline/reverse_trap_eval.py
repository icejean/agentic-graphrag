#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""reverse_trap_eval.py — 反向踩坑 judge（问历史引最新文）在 20 题 outdated 上的验证。

读 ragas_eval_out/q{gid}.json（轻/重两档答案）+ MySQL 钉时间后的题面 + Neo4j 元数据
（效力 effect_level + 发布日期 publish_date），跑 REVERSE_TRAP_PROMPT（strictness=3 投票）。

验证目标：
  - q58 轻档应判 1（用 2026 最新口径答 2023 题）、重档应判 0（时空分界）；
  - q1169 钉成 2020 年后，两档若仍按现行法答「不再预征」则可能判 1（引 2021 年后文件），
    属预期内（钉时间后须重跑两档才对得上）。
  - 其余历史题两档应基本判 0。

用法（graphrag conda 环境）：
  /usr/lib64/anaconda3/envs/graphrag/bin/python reverse_trap_eval.py            # 全 20 题
  /usr/lib64/anaconda3/envs/graphrag/bin/python reverse_trap_eval.py --qids 58,1169
"""
import argparse
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config
from exceeds_expert_eval import (
    _vote, _neo, extract_doc_ids, lookup_effect_level, build_reverse_cited_meta,
    REVERSE_TRAP_PROMPT, _h, ci_str,
)
import pymysql

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "ragas_eval_out")

OUTDATED20 = [36, 48, 55, 58, 95, 96, 98, 102, 180, 290, 472, 981, 1028, 1091, 1169, 1247, 1248, 1518, 1520, 1535]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qids", type=str, default=None, help="逗号分隔，默认全 20 outdated")
    args = ap.parse_args()

    qids = [int(x) for x in args.qids.split(",")] if args.qids else OUTDATED20

    conn = pymysql.connect(**config.mysql_conn_kwargs())
    cur = conn.cursor()
    ph = ",".join(["%s"] * len(qids))
    cur.execute(f"SELECT id, question, answer FROM qa_gold WHERE id IN ({ph})", qids)
    goldmap = {r[0]: (r[1], r[2]) for r in cur.fetchall()}
    conn.close()

    # 两档答案 + 批量查 Neo4j 元数据
    answers = []  # (qid, tier, answer)
    for qid in qids:
        d = json.load(open(os.path.join(OUT, f"q{qid}.json"), encoding="utf-8"))
        answers.append((qid, "light", d["light"]["answer"]))
        answers.append((qid, "heavy", d["heavy"]["answer"]))

    all_ids = set()
    for _, _, ans in answers:
        all_ids |= extract_doc_ids(ans)
    neo, drv = _neo()
    try:
        meta = lookup_effect_level(drv, neo, all_ids)
    finally:
        drv.close()

    recs = []
    for qid, tier, ans in answers:
        question, gold = goldmap[qid]
        cited = build_reverse_cited_meta(extract_doc_ids(ans), meta)
        k = "rtp3_" + _h(cited + "||" + question + "||" + gold + "||" + ans)
        score, votes = _vote(REVERSE_TRAP_PROMPT.format(
            cited_meta=cited, gold=gold, question=question, answer=ans), k)
        recs.append((qid, tier, score))
        print(f"q{qid:>4} {tier:5s}: 反向踩坑={score}  votes={votes}", flush=True)

    print("\n" + "=" * 60)
    for tier in ("light", "heavy"):
        sub = [r for r in recs if r[1] == tier]
        x = sum(1 for r in sub if r[2] == 1)
        print(f"{tier:5s} 反向踩坑率: {ci_str(x, len(sub))}（越低越好）")

    print("\n=== 判 1（反向踩坑）的题 ===")
    for qid, tier, s in recs:
        if s == 1:
            print(f"  q{qid} {tier}")


if __name__ == "__main__":
    main()
