#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sample_100.py — 从可用 gold（gold_qualified=1）分层抽 100 题：20 outdated + 80 正常，各自分层。

分层维度（Jean 12-02 定）：
  - outdated 20：按 answer_type 比例（binary 9 / semantic 9 / numeric 1 / list 1）——
    时空护栏专项，聚焦踩坑高发的 binary/semantic（numeric/list 池本就只有 7/3）。
  - 正常 80：按 region × answer_type 分层，地方（广东/深圳）超采保「地域差异/时空护栏」信号，
    source 在 cell 内自然按池分布。

用法（graphrag conda 环境）：
  /usr/lib64/anaconda3/envs/graphrag/bin/python sample_100.py [--seed 42] [--out sample100.json]
输出：stdout 分配表 + 逐题清单 + sample100.json（qids + 分层标签 + 题目，供 ragas_eval --qids 复用）
"""
import argparse
import json
import random
import sys

import pymysql

sys.path.insert(0, '.')
import config

# (region, answer_type, count) —— 正常题 80，地方超采
NORMAL_ALLOC = [
    ("全国",   "binary",   34),
    ("全国",   "semantic", 20),
    ("全国",   "numeric",   6),
    ("全国",   "list",      4),
    ("广东省", "binary",    3),
    ("广东省", "semantic",  4),
    ("广东省", "numeric",   1),
    ("深圳市", "binary",    2),
    ("深圳市", "semantic",  6),
]

# (answer_type, count) —— outdated 20
OUTDATED_ALLOC = [
    ("binary",   9),
    ("semantic", 9),
    ("numeric",  1),
    ("list",     1),
]


def _cell_qids(cur, outdated, region, atype):
    """返回该 cell 的可用 qid 列表（outdated=0/1 决定 gold_outdated 条件），按 id 排序保证确定。"""
    cond = "gold_outdated=1" if outdated else "IFNULL(gold_outdated,0)=0"
    sql = (
        "SELECT id, source, IFNULL(region,''), IFNULL(answer_type,'') FROM qa_gold "
        f"WHERE gold_qualified=1 AND {cond} AND IFNULL(region,'')=%s "
        "AND IFNULL(answer_type,'')=%s ORDER BY id"
    )
    cur.execute(sql, (region, atype))
    return cur.fetchall()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--seed', type=int, default=42)
    ap.add_argument('--out', default='sample100.json')
    args = ap.parse_args()

    conn = pymysql.connect(**config.mysql_conn_kwargs())
    cur = conn.cursor()

    rng = random.Random(args.seed)
    picks = []  # [(qid, source, region, atype, outdated)]

    # outdated 20（region 全部为 全国，按题型抽，region 传 全国）
    for atype, n in OUTDATED_ALLOC:
        pool = _cell_qids(cur, outdated=True, region="全国", atype=atype)
        chosen = rng.sample(pool, n) if len(pool) >= n else list(pool)
        for qid, src, rg, at in chosen:
            picks.append((qid, src, rg, at, 1))

    # 正常 80
    for region, atype, n in NORMAL_ALLOC:
        pool = _cell_qids(cur, outdated=False, region=region, atype=atype)
        if len(pool) < n:
            print(f"  ⚠ 缺量 ({region},{atype}) 需 {n} 只有 {len(pool)}")
            chosen = list(pool)
        else:
            chosen = rng.sample(pool, n)
        for qid, src, rg, at in chosen:
            picks.append((qid, src, rg, at, 0))

    # 汇总
    from collections import Counter
    n_out = sum(1 for p in picks if p[4])
    print(f"=== 分层抽样结果（seed={args.seed}，共 {len(picks)} 题：{n_out} outdated + {len(picks)-n_out} 正常）===")
    print(f"\n正常题 answer_type 分布: {dict(Counter(p[3] for p in picks if not p[4]))}")
    print(f"正常题 region 分布:     {dict(Counter(p[2] for p in picks if not p[4]))}")
    print(f"正常题 source 分布:     {dict(Counter(p[1] for p in picks if not p[4]))}")
    print(f"outdated 分布:          {dict(Counter(p[3] for p in picks if p[4]))}")

    print(f"\n{'id':>5} {'out':>3} {'region':>4} {'type':>9} {'source':>10}  题目")
    for qid, src, rg, at, od in picks:
        cur.execute("SELECT question FROM qa_gold WHERE id=%s", (qid,))
        q = cur.fetchone()[0]
        print(f"{qid:>5} {'是' if od else '':>3} {rg:>4} {at:>9} {src:>10}  {q[:44]}")

    # 落盘
    out = []
    for qid, src, rg, at, od in picks:
        cur.execute("SELECT question, answer FROM qa_gold WHERE id=%s", (qid,))
        q, a = cur.fetchone()
        out.append({"id": qid, "source": src, "region": rg, "answer_type": at,
                    "gold_outdated": od, "question": q, "gold_answer": a})
    conn.close()
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"\n样本已落盘 {args.out}")
    print("qids:", ",".join(str(p[0]) for p in picks))


if __name__ == '__main__':
    main()
