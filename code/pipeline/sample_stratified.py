#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sample_stratified.py — 从可用 gold（gold_qualified=1）分层抽 20 题，供轻/重两档「超 gold」测评。

分层维度（Jean 11-26 定）：source × answer_type × region，保地方性覆盖 + outdated(时空护栏专项)。

分配设计（20 题）：
  - region 保地方性：全国 12 / 广东省 4 / 深圳市 4（深圳市/广东省 相对人口 4.4% 大幅超采，
    因时空护栏 + 语义检索歧义差异化正落在地方性题上；全国 60% 承载「普遍超 gold」主claim）。
  - answer_type 全覆盖：binary 9 / semantic 8 / numeric 2 / list 1（四类分别路由不同指标）。
  - source 全覆盖：fgk 3 / guangdong 9 / shenzhen 8（深圳源多，因深圳市 region 只深圳源有）。
  - outdated：抽后统计，>=2 为佳（时空护栏试金石；不足则在同 cell 内重选 seed）。

用法（graphrag conda 环境）：
  /usr/lib64/anaconda3/envs/graphrag/bin/python sample_stratified.py [--seed 42]
输出：
  - stdout：分配表 + 逐题清单 + outdated 计数
  - stratified_sample20.json：样本元数据（qids + 分层标签 + 题目，供 ragas_eval --qids 复用）
"""
import argparse
import json
import random
import sys

import pymysql

sys.path.insert(0, '.')
import config

# (region, answer_type, source, count)
ALLOCATION = [
    ("全国",   "binary",   "fgk",       2),
    ("全国",   "binary",   "guangdong", 3),
    ("全国",   "binary",   "shenzhen",  1),
    ("全国",   "semantic", "fgk",       1),
    ("全国",   "semantic", "guangdong", 2),
    ("全国",   "semantic", "shenzhen",  1),
    ("全国",   "numeric",  "guangdong", 1),
    ("全国",   "list",     "guangdong", 1),
    ("广东省", "binary",   "guangdong", 1),
    ("广东省", "binary",   "shenzhen",  1),
    ("广东省", "semantic", "guangdong", 1),
    ("广东省", "numeric",  "shenzhen",  1),
    ("深圳市", "binary",   "shenzhen",  1),
    ("深圳市", "semantic", "shenzhen",  3),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--seed', type=int, default=42)
    ap.add_argument('--out', default='stratified_sample20.json')
    args = ap.parse_args()

    conn = pymysql.connect(**config.mysql_conn_kwargs())
    cur = conn.cursor()

    # 每 cell 拉取可用 qid（含 outdated 标记），按 id 排序保证确定性
    cell_ids = {}
    for region, atype, src, _n in ALLOCATION:
        key = (region, atype, src)
        cur.execute(
            "SELECT id, gold_outdated FROM qa_gold "
            "WHERE gold_qualified=1 AND source=%s AND IFNULL(region,'')=%s "
            "AND IFNULL(answer_type,'')=%s ORDER BY id",
            (src, region, atype),
        )
        cell_ids[key] = cur.fetchall()  # [(id, gold_outdated), ...]
    conn.close()

    rng = random.Random(args.seed)
    picks = []  # [(id, region, atype, src, outdated)]
    for region, atype, src, n in ALLOCATION:
        key = (region, atype, src)
        pool = cell_ids.get(key, [])
        if len(pool) < n:
            print(f"  ⚠ 缺量 {key} 需 {n} 只有 {len(pool)}，只取 {len(pool)}")
            chosen = list(pool)
        else:
            chosen = rng.sample(pool, n)
        for qid, od in chosen:
            picks.append((qid, region, atype, src, int(od or 0)))

    # 汇总
    n_outdated = sum(1 for p in picks if p[4])
    print(f"=== 分层抽样结果（seed={args.seed}，共 {len(picks)} 题）===")
    print(f"outdated(时空护栏专项): {n_outdated} 题")
    print(f"\n{'id':>5} {'region':>5} {'type':>9} {'source':>10} {'outdated':>8}")
    for qid, region, atype, src, od in picks:
        print(f"{qid:>5} {region:>5} {atype:>9} {src:>10} {od:>8}")

    # 落盘：含题目（供人工抽查 + ragas_eval --qids 复用）
    conn = pymysql.connect(**config.mysql_conn_kwargs())
    cur = conn.cursor()
    out = []
    for qid, region, atype, src, od in picks:
        cur.execute("SELECT question, answer FROM qa_gold WHERE id=%s", (qid,))
        q, a = cur.fetchone()
        out.append({
            "id": qid, "source": src, "region": region, "answer_type": atype,
            "gold_outdated": od, "question": q, "gold_answer": a,
        })
    conn.close()
    with open(args.out, 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    print(f"\n样本已落盘 {args.out}")
    print("qids:", ",".join(str(p[0]) for p in picks))


if __name__ == '__main__':
    main()
