#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""trust_axis_recompute.py — 重算信任轴 4 指标（17 题 = 16 原有 + q909 补跑）。

Stage 1 correct 按题型路由：
  binary/numeric  → 读 pass3 各轮 CSV 的 binary_correct / numeric_correct（机械，已落盘）
  semantic        → sc3 judge（SEMANTIC_CORRECT_PROMPT，strictness=3 投票，缓存命中不重算）
  list            → correct = (C ≥ 0.9) ∧ (ss = 1)，C 走 bonus_metric decompose+coverage，
                    ss 走 fix_ss_web 的 SS_PROMPT（图内条文 + 网络来源正文 grounded 判分）

指标（§4.5）：
  1 结论翻转率   = 3 轮 correct 序列非全同的题数 / 题集总数（分档）
  2 错误逮住率   = 轻错∧重对 / 轻错总数（跨 3 轮实例）
  3 时空护栏触发率 / 4 outdated踩坑率：只依赖 outdated 子集（20 题），q909 非 outdated，不变，
    本脚本只顺带核对 outdated 子集是否含 q909。

用法（graphrag conda 环境）：
  /usr/lib64/anaconda3/envs/graphrag/bin/python trust_axis_recompute.py
"""
import ast
import csv
import json
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from exceeds_expert_eval import _vote as ev_vote, SEMANTIC_CORRECT_PROMPT, _h, _to_int
from bonus_metric import decompose, judge_coverage
from fix_ss_web import _vote as ss_vote, SS_PROMPT, build_web_context, extract_urls

HERE = os.path.dirname(os.path.abspath(__file__))

# 17 题及其轮次数据位置
Q_TYPES = {
    # binary
    "13": "binary", "1475": "binary", "1769": "binary", "195": "binary",
    "50": "binary", "55": "binary", "58": "binary", "995": "binary",
    # numeric
    "1747": "numeric", "1784": "numeric",
    # semantic
    "1202": "semantic", "1222": "semantic", "1837": "semantic", "45": "semantic", "217": "semantic",
    # list
    "746": "list", "909": "list",
}

# gold_outdated（outdated 20 题子集内 → 指标 3/4 相关）
GOLD_OUTDATED = {"50": 1, "55": 1, "58": 1, "45": 1}

# 每题的 3 轮答案所在目录（source_set 用于归档溯源）
def source_set(qid):
    if qid in ("45", "217"):
        return "pass3_q45q217_r{1,2,3}"
    if qid == "909":
        return "pass3_q909_r{1,2,3}"
    return "pass3_round{1,2,3}"

SAVE_PATH = os.path.join(HERE, "trust_axis_17q_out.json")

# 各题 3 轮答案所在目录（q45/q217 单独一批，q909 补跑一批）
def _round_dir(qid, rnd):
    if qid in ("45", "217"):
        return f"pass3_q45q217_r{rnd}"
    if qid == "909":
        return f"pass3_q909_r{rnd}"
    return f"pass3_round{rnd}"


def load_question(qid, rnd):
    p = os.path.join(HERE, _round_dir(qid, rnd), f"q{qid}.json")
    if not os.path.isfile(p):
        return None
    return json.load(open(p, encoding="utf-8"))


def load_csv_correct(qid, rnd, tier):
    """binary/numeric 机械判分（每轮 CSV 已落盘）。返回 0/1/None。"""
    p = os.path.join(HERE, _round_dir(qid, rnd), "ragas_scores.csv")
    if not os.path.isfile(p):
        return None
    for r in csv.DictReader(open(p, encoding="utf-8")):
        if r["qid"] == qid and r["tier"] == tier:
            at = Q_TYPES[qid]
            col = "binary_correct" if at == "binary" else "numeric_correct"
            return _to_int(r.get(col))
    return None


def semantic_correct(qid, rnd, tier, d):
    q = d["question"]
    gold = d["ground_truth"]
    ans = d[tier]["answer"]
    k = f"sc3pass3_{rnd}_" + _h(q + "||" + gold + "||" + ans)
    correct, votes = ev_vote(SEMANTIC_CORRECT_PROMPT.format(question=q, gold=gold, answer=ans), k)
    return correct, votes


def list_c(qid, d, tier):
    """C = 覆盖 gold 陈述数 / |S_g|（bonus_metric decompose + coverage）。"""
    gold = d["ground_truth"]
    ans = d[tier]["answer"]
    S_g = decompose(gold)
    if not S_g:
        return None
    cov = 0
    for g in S_g:
        s, _ = judge_coverage(g, ans)
        cov += (s == 1)
    return cov / len(S_g)


def list_ss(qid, d, tier):
    """ss = fix_ss_web 的 grounded 判分（图内条文 + 网络来源正文）。"""
    ans = d[tier]["answer"]
    kg_ctx = build_kg_context_from_qjson(d, tier)
    urls = extract_urls(ans)
    web_ctx = build_web_context(urls)
    prompt = SS_PROMPT.format(kg_context=kg_ctx or "（空：KG 未收录该政策）",
                              web_context=web_ctx or "（无网络来源）",
                              answer=ans)
    key = "ssweb_" + _h((kg_ctx or "") + "||" + (web_ctx or "") + "||" + ans)
    score, votes = ss_vote(prompt, key)
    return score, votes


def build_kg_context_from_qjson(d, tier):
    """从 q{qid}.json 的 contexts 提取条文作 kg_context。

    两档 context 格式不同：
      - 轻档：向量检索结果 = 契约结构（顶层 in_domain/confidence/materials.items/documents）
      - 重档：taxregulation_ask 的 raw tool 结果（"document_tool:…"/"item_tool:…" 前缀 + items/documents）
    统一抽 clause 级 content（clause_id/document_id/content），与 fix_ss_web.extract_kg_context
    抽「materials.items」同源。
    """
    parts = []
    for ctx in d.get(tier, {}).get("contexts", []):
        if not isinstance(ctx, str):
            continue
        body = ctx
        # 去 "toolname:\n" 前缀（重档 raw tool 结果）
        if "\n" in ctx:
            first = ctx.split("\n", 1)[0]
            if ":" in first and "{" not in first:
                body = ctx.split("\n", 1)[1]
        try:
            j = json.loads(body)
        except (json.JSONDecodeError, TypeError):
            try:
                j = ast.literal_eval(body)
            except Exception:
                continue
        if not isinstance(j, dict):
            continue
        mat = j.get("materials", j)  # 契约结构用 materials，raw tool 用顶层
        for it in mat.get("items", []):
            if isinstance(it, dict):
                parts.append(f"[clause_id={it.get('clause_id')} document_id={it.get('document_id')}] {it.get('content','')}")
    return "\n\n".join(parts)[:6000]


def stage1_correct(qid, rnd, tier, d):
    at = Q_TYPES[qid]
    if at in ("binary", "numeric"):
        return load_csv_correct(qid, rnd, tier), None
    if at == "semantic":
        c, votes = semantic_correct(qid, rnd, tier, d)
        return c, votes
    # list
    C = list_c(qid, d, tier)
    ss, svotes = list_ss(qid, d, tier)
    return (1 if (C is not None and C >= 0.9 and ss == 1) else 0), (C, ss)


def main():
    seq = {}  # (qid, tier) -> [r1, r2, r3]
    details = {}
    for qid in Q_TYPES:
        for tier in ("light", "heavy"):
            seqs = []
            for rnd in (1, 2, 3):
                d = load_question(qid, rnd)
                if d is None:
                    seqs.append(None)
                    continue
                c, meta = stage1_correct(qid, rnd, tier, d)
                seqs.append(c)
                details[(qid, tier, rnd)] = meta
            seq[(qid, tier)] = seqs

    # ---- 指标 1：翻转率 ----
    print("=== 每档 3 轮 correct 序列 ===")
    flips = {"light": 0, "heavy": 0}
    per_q = {}
    for tier in ("light", "heavy"):
        print(f"--- {tier} ---")
        for qid in sorted(Q_TYPES, key=int):
            s = seq[(qid, tier)]
            is_flip = len(set(s)) > 1 if None not in s else False
            if is_flip:
                flips[tier] += 1
            mark = "  <-- 翻转" if is_flip else ""
            print(f"  q{qid:5s} {Q_TYPES[qid]:8s} {s}{mark}")
            per_q.setdefault(qid, {"type": Q_TYPES[qid],
                                   "gold_outdated": GOLD_OUTDATED.get(qid, 0),
                                   "source_set": source_set(qid)})[tier] = s
        n = len(Q_TYPES)
        print(f"  翻转率: {flips[tier]}/{n} = {flips[tier]/n:.4f}")

    # ---- 指标 2：逮住率 ----
    print("\n=== 逮住率（轻错∧重对 / 轻错总数）===")
    light_err = 0
    caught = 0
    catch_details = []
    for qid in Q_TYPES:
        for rnd in (1, 2, 3):
            l = seq[(qid, "light")][rnd - 1]
            h = seq[(qid, "heavy")][rnd - 1]
            if l is None or h is None:
                continue
            if l == 0:
                light_err += 1
                if h == 1:
                    caught += 1
                    catch_details.append(f"q{qid} r{rnd}")
    print(f"  轻错总数 = {light_err}")
    print(f"  轻错∧重对 = {caught}  ({', '.join(catch_details) if catch_details else '无'})")
    print(f"  逮住率 = {caught}/{light_err} = {caught/light_err:.4f}" if light_err else "  逮住率 = n/a")

    # ---- 指标 3/4 顺带核对：outdated 子集是否含 q909 ----
    print("\n=== outdated 核对（指标 3/4 只依赖 outdated 20 题子集）===")
    import pymysql
    from config import mysql_conn_kwargs
    conn = pymysql.connect(**mysql_conn_kwargs())
    cur = conn.cursor()
    qids = list(Q_TYPES.keys())
    ph = ",".join(["%s"] * len(qids))
    cur.execute(f"SELECT id, gold_outdated FROM qa_gold WHERE id IN ({ph})", qids)
    for r in cur.fetchall():
        if r[1] == 1:
            print(f"  q{r[0]} 是 outdated（在 20 题子集内）")
    conn.close()
    print("  q909 非 outdated → 指标 3（触发率）/指标 4（outdated踩坑率）不受 q909 影响")

    # ---- 落盘合并结果 ----
    result = {
        "meta": {
            "description": "信任轴 4 指标重算（17 题 = 16 原有 + q909 补跑）",
            "question_count": len(Q_TYPES),
            "rounds": 3,
            "tiers": ["light", "heavy"],
            "stage1_route": "binary/numeric 读 CSV；semantic sc3 judge；list = C≥0.9 ∧ ss=1",
            "note": "指标3触发率/指标4outdated踩坑率来自 round3 全量 20 题 outdated 子集，q909 非 outdated 故不变（此处仅记录原值）",
        },
        "questions": per_q,
        "metrics": {
            "flip_rate": {
                "light": {"n_flip": flips["light"], "total": len(Q_TYPES),
                          "value": round(flips["light"] / len(Q_TYPES), 4)},
                "heavy": {"n_flip": flips["heavy"], "total": len(Q_TYPES),
                          "value": round(flips["heavy"] / len(Q_TYPES), 4)},
            },
            "catch_rate": {
                "light_err_total": light_err, "caught": caught,
                "value": f"{caught}/{light_err}",
                "catch_instances": catch_details,
            },
            "trigger_rate": {"light": "20/20", "heavy": "20/20", "note": "round3 全量 outdated 子集，未受 q909 影响"},
            "outdated_trap_rate": {"light": "2/20", "heavy": "1/20", "note": "round3 全量 outdated 子集，未受 q909 影响"},
        },
    }
    json.dump(result, open(SAVE_PATH, "w"), ensure_ascii=False, indent=2)
    print(f"\n已落盘 {SAVE_PATH}")

if __name__ == "__main__":
    main()
