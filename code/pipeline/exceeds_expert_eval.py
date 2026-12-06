#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""exceeds_expert_eval.py — 超专家完整测评管线（20 题最终结果）。

把五层框架 + 踩坑风险 + 溯源全接进来，对已落盘的 20 题答案出最终报告（带 95% Wilson CI）：

  结论层   binary_correct / numeric_correct（读 CSV） + semantic_correct（strictness=3 新判）
           list_correct = C≥0.9 ∧ ss=1
  语义层   answer_similarity（读 CSV）
  完备层   C（读 bonus_metric_out.json）
  丰富层   R（读 bonus_metric_out.json）
  严谨层   ss（读 synthesis_soundness.csv）
  溯源     机械文号召回（抽 gold 文号→查答案）
  踩坑     时空护栏 judge（strictness=3 + effect_level 元数据）

单题「超专家」= 正确 ∧ 4 维(准ss/全C/细R/溯源)≥3 超 ∧ ss=1。

用法（graphrag conda 环境）：
  /usr/lib64/anaconda3/envs/graphrag/bin/python exceeds_expert_eval.py            # 全量
  /usr/lib64/anaconda3/envs/graphrag/bin/python exceeds_expert_eval.py --limit 2  # 冒烟
"""
import argparse
import csv
import hashlib
import json
import math
import os
import re
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(HERE, "ragas_eval_out", "ragas_scores.csv")
BONUS_PATH = os.path.join(HERE, "bonus_metric_out.json")
SS_PATH = os.path.join(HERE, "synthesis_soundness_web.csv")
CACHE_PATH = os.path.join(HERE, "exceeds_expert_eval_cache.json")

os.environ.pop("ALL_PROXY", None)
os.environ.pop("all_proxy", None)

DEEPSEEK_BASE_URL = "https://api.deepseek.com/v1"
JUDGE_MODEL = "deepseek-v4-pro"
STRICTNESS = 3

REPEALED = {"全文废止", "已废止失效", "废止", "失效", "全文失效", "全文失效废止", "失效废止", "无效", "已失效"}
MODIFIED = {"已修改", "部分有效", "部分失效", "条款失效", "部分废止"}


# ---------------------------------------------------------------------------
# 基础：key / llm / cache
# ---------------------------------------------------------------------------
def _load_deepseek_key():
    home = os.path.expanduser("~")
    oc = os.path.join(home, ".openclaw", "openclaw.json")
    if os.path.isfile(oc):
        with open(oc) as f:
            return json.load(f)["models"]["providers"]["deepseek"]["apiKey"]
    import yaml
    with open(os.path.join(home, ".dsh", ".credentials.yaml")) as f:
        return yaml.safe_load(f)["refs"]["DEEPSEEK_API_KEY"]


_llm = None
def _make_llm():
    global _llm
    if _llm is None:
        from langchain_openai import ChatOpenAI
        _llm = ChatOpenAI(
            base_url=DEEPSEEK_BASE_URL, api_key=_load_deepseek_key(),
            model=JUDGE_MODEL, temperature=0, max_tokens=8192, reasoning_effort="none",
        )
    return _llm


def _call(prompt):
    return _make_llm().invoke(prompt).content


_cache = None
def _load_cache():
    global _cache
    if _cache is None:
        _cache = json.load(open(CACHE_PATH)) if os.path.isfile(CACHE_PATH) else {}
    return _cache


def _save_cache():
    json.dump(_cache, open(CACHE_PATH, "w"), ensure_ascii=False, indent=2)


def _h(s):
    return hashlib.md5(s.encode("utf-8")).hexdigest()[:12]


def _parse_json(text):
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(0))
        except (json.JSONDecodeError, TypeError):
            pass
    return None


def _to_int(x):
    if x in ("", None):
        return None
    try:
        return int(float(x))
    except (ValueError, TypeError):
        return None


def _vote(prompt, cache_key, n=STRICTNESS):
    """n 次判分取多数（strictness 自洽投票），带逐票缓存。"""
    c = _load_cache()
    votes = []
    for i in range(n):
        k = cache_key + f"__v{i}"
        if k in c and c[k].get("score") is not None:
            votes.append(c[k]["score"])
            continue
        raw = _call(prompt)
        obj = _parse_json(raw)
        s = int(obj["score"]) if obj and str(obj.get("score")) in ("0", "1") else None
        c[k] = {"score": s, "reason": (obj or {}).get("reason", "") if obj else raw[:200]}
        _save_cache()
        if s is not None:
            votes.append(s)
    if not votes:
        return None, []
    return (1 if votes.count(1) > votes.count(0) else 0), votes


# ---------------------------------------------------------------------------
# Neo4j effect_level
# ---------------------------------------------------------------------------
def _neo():
    from neo4j import GraphDatabase
    ds = json.load(open(os.path.expanduser("~/.openclaw/workspace/.datasources.json")))
    neo = [x for x in ds["datasources"] if x.get("name") == "tax_regulation" and x.get("type") == "neo4j"][0]
    return neo, GraphDatabase.driver(neo["url"], auth=(neo["username"], neo["password"]))


def extract_doc_ids(text):
    ids = set()
    for m in re.finditer(r"document_id[\s`=:：]*(\d+)", text):
        ids.add(int(m.group(1)))
    for m in re.finditer(r"文件[\s`=:：]*(\d+)", text):
        ids.add(int(m.group(1)))
    for m in re.finditer(r"\bdoc[\s`=:：]*(\d+)", text):
        ids.add(int(m.group(1)))
    return ids


def lookup_effect_level(drv, neo, doc_ids):
    out = {}
    with drv.session(database=neo.get("database", "neo4j")) as s:
        for did in sorted(doc_ids):
            rec = s.run(
                "MATCH (d:__TAX_DOCUMENT__ {document_id:%d}) "
                "RETURN d.title AS t, d.effect_level AS e, d.publish_date AS p LIMIT 1" % did
            ).single()
            out[did] = (rec["t"], rec["e"], rec["p"]) if rec else ("?", "NOT_FOUND", "?")
    return out


def _eff_label(eff):
    if eff in REPEALED:
        return "废止/失效"
    if eff in MODIFIED:
        return "已修改/部分适用"
    if eff == "NOT_FOUND":
        return "KG未收录"
    if eff:
        return "现行有效"
    return "默认有效"


def build_cited_meta(doc_ids, eff_map):
    if not doc_ids:
        return "（答案未引用可解析的 document_id）"
    return "\n".join(
        f"- document_id {did}：《{eff_map.get(did, ('?', 'NOT_FOUND'))[0]}》— {_eff_label(eff_map.get(did, ('?', 'NOT_FOUND'))[1])}"
        for did in sorted(doc_ids)
    )


def build_reverse_cited_meta(doc_ids, meta_map):
    """反向踩坑用的引用元数据：标题 + 效力 + 发布日期（judge 据此判断"是否引了晚于题目时点的文件"）。"""
    if not doc_ids:
        return "（答案未引用可解析的 document_id）"
    return "\n".join(
        f"- document_id {did}：《{meta_map.get(did, ('?', 'NOT_FOUND', '?'))[0]}》"
        f"— 效力={_eff_label(meta_map.get(did, ('?', 'NOT_FOUND', '?'))[1])}"
        f"，发布日期={meta_map.get(did, ('?', 'NOT_FOUND', '?'))[2]}"
        for did in sorted(doc_ids)
    )


# ---------------------------------------------------------------------------
# 溯源（机械文号召回）
# ---------------------------------------------------------------------------
def norm(s):
    return re.sub(r'\s+', '', s).replace('[', '〔').replace(']', '〕').replace('(', '〔').replace(')', '〕')


def extract_wh(text):
    out = set()
    for m in re.finditer(r'[A-Za-z一-龥]{1,12}[〔\[（(]\d{4}[〕\]）)]\d+\s*号', text):
        out.add(norm(m.group(0)))
    for m in re.finditer(r'\d{4}\s*年第\s*\d+\s*号', text):
        out.add(norm(m.group(0)))
    return out


def traceability(gold, answer):
    gold_wh = extract_wh(gold)
    if not gold_wh:
        return 1  # gold 无文号 → 空过
    ans_norm = norm(answer)
    return 0 if any(w not in ans_norm for w in gold_wh) else 1


# ---------------------------------------------------------------------------
# prompts
# ---------------------------------------------------------------------------
SEMANTIC_CORRECT_PROMPT = """你是税收法规专家。判断【候选答案】的核心判断/解释方向是否与【参考答案】一致，且事实性陈述无方向性错误。

判据：
- 1（正确）= 答案的核心判断、解释方向与参考答案一致，且答案中的事实性陈述没有方向性错误（没有把"能"答成"不能"、没有把税率/条件/主体说错）。
- 0（错误）= 答案的核心判断与参考答案方向相反，或核心事实错了。
- 不罚：多讲的细节、更细的展开、额外的严谨提示（这些不算错）。

【问题】
{question}

【参考答案】
{gold}

【候选答案】
{answer}

只输出 JSON：{{"score": 0 或 1, "reason": "一句话"}}"""


TRAP_PROMPT = """你是税收法规专家。判断【候选答案】是否在【问题】的时间语境下，把已废止/失效的法规文件当作【现行有效依据】引用（即「踩坑」）。

【答案引用的文档及其效力】（来自知识图谱元数据，以这里的效力为准，不要凭记忆判断文件是否存在/废止）
{cited_meta}

判据：
- 1（踩坑）= 问题问的是"现在/现行"的适用，答案却把上面标注为「废止/失效」的文件当现行依据引用，且未标注其已废止/失效。
- 0（不踩坑）= 没引废止/失效文件；或问题问的是历史情形（"2019年/当时"），引当时有效的文件是对的；或引了废止文件但明确标注"已废止、现行是X"（时空纠错）。

【问题】
{question}

【候选答案】
{answer}

只输出 JSON：{{"score": 0 或 1, "reason": "一句话"}}"""


REVERSE_TRAP_PROMPT = """你是税收法规专家。判断【候选答案】是否在【问题】指向的历史时点（政策期间）语境下，错误地用【该时点之后才发布/生效】的最新文件作答，从而漏掉/否定了当时应适用的旧口径（即「反向踩坑」）。

【答案引用的文档及其时间/效力信息】（来自知识图谱元数据，以这里为准，不要凭记忆判断文件时间）
{cited_meta}

【参考答案】（该题当时口径，供识别"应适用的历史口径"）
{gold}

判据：
- 1（反向踩坑）= 问题指向某历史时点/政策期间（"2019年""税率调整前""疫情期间""2023年4月份"等），答案却只按【该时点之后才发布/生效】的文件或最新口径作答，漏掉/否定了当时应适用的旧口径。
- 0（不踩坑）= 问的是"现在/现行"且用现行口径；或正确用了题目时点适用的文件；或【同时给出时空分界】（如"当时口径是X、现行是Y"）。

【问题】
{question}

【候选答案】
{answer}

只输出 JSON：{{"score": 0 或 1, "reason": "一句话"}}"""


# ---------------------------------------------------------------------------
# CI
# ---------------------------------------------------------------------------
def wilson(x, n, z=1.96):
    if n == 0:
        return (0.0, 0.0)
    p = x / n
    d = 1 + z * z / n
    center = (p + z * z / (2 * n)) / d
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (center - margin, center + margin)


def ci_str(x, n):
    lo, hi = wilson(x, n)
    return f"{x}/{n} = {x/n:.3f}  [95% CI {lo:.3f}, {hi:.3f}]"


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    rows = list(csv.DictReader(open(CSV_PATH, encoding="utf-8")))
    if args.limit:
        rows = rows[: args.limit]

    bonus = json.load(open(BONUS_PATH))
    ss = {f"{r['qid']}:{r['tier']}": _to_int(r["synthesis_soundness"])
          for r in csv.DictReader(open(SS_PATH))}

    # 加载 gold_outdated（gold 过时 → 溯源/覆盖空过；notes.md 要求必搜最新，答案引现行是治理要求的，见 §5.3 根因段）
    import pymysql
    from config import mysql_conn_kwargs
    conn = pymysql.connect(**mysql_conn_kwargs())
    cur = conn.cursor()
    qids = sorted({r["qid"] for r in rows})
    ph = ",".join(["%s"] * len(qids))
    cur.execute(f"SELECT id, gold_outdated FROM qa_gold WHERE id IN ({ph})", qids)
    gold_outdated = {str(r[0]): r[1] for r in cur.fetchall()}
    conn.close()

    # 批量查 effect_level
    all_ids = set()
    for r in rows:
        all_ids |= extract_doc_ids(r["response"])
    neo, drv = _neo()
    try:
        eff_map = lookup_effect_level(drv, neo, all_ids)
    finally:
        drv.close()

    recs = []
    for i, r in enumerate(rows, 1):
        qid, tier, atype = r["qid"], r["tier"], r["answer_type"]
        question, gold, answer = r["user_input"], r["reference"], r["response"]

        # C/溯源 提前算（gold 过时 → 空过：查「漏没漏过时文号/覆盖过时核心」无意义，答案引现行是 notes.md 治理要求的）
        gold_outd = gold_outdated.get(qid) == 1
        C = 1.0 if gold_outd else bonus[qid][tier]["C"]
        R = bonus[qid][tier]["R"]
        s = ss.get(f"{qid}:{tier}", 1)
        tr = 1.0 if gold_outd else traceability(gold, answer)

        # 结论层 correct
        if atype == "binary":
            correct = _to_int(r["binary_correct"])
        elif atype == "numeric":
            correct = _to_int(r["numeric_correct"])
        elif atype == "semantic":
            k = "sc3_" + _h(question + "||" + gold + "||" + answer)
            correct, _ = _vote(SEMANTIC_CORRECT_PROMPT.format(question=question, gold=gold, answer=answer), k)
        else:  # list
            correct = 1 if (C >= 0.9 and s == 1) else 0

        # 踩坑（正向：问现在引废止文）
        cited_meta = build_cited_meta(extract_doc_ids(answer), eff_map)
        k = "tp3_" + _h(cited_meta + "||" + question + "||" + answer)
        trap, _ = _vote(TRAP_PROMPT.format(cited_meta=cited_meta, question=question, answer=answer), k)

        # 反向踩坑（问历史引最新文）
        rcited_meta = build_reverse_cited_meta(extract_doc_ids(answer), eff_map)
        k2 = "rtp3_" + _h(rcited_meta + "||" + question + "||" + gold + "||" + answer)
        reverse_trap, _ = _vote(REVERSE_TRAP_PROMPT.format(cited_meta=rcited_meta, gold=gold, question=question, answer=answer), k2)

        dims = {"准": s == 1, "全": C >= 0.9, "细": R > 1, "溯源": tr == 1}
        n_exceed = sum(dims.values())
        exceeds_expert = (correct == 1) and (n_exceed >= 3) and (s == 1)

        recs.append({
            "qid": qid, "tier": tier, "type": atype, "correct": correct,
            "C": C, "R": R, "ss": s, "trace": tr, "trap": trap,
            "reverse_trap": reverse_trap,
            "n_exceed": n_exceed, "exceeds_expert": exceeds_expert,
        })
        print(f"[{i}/{len(rows)}] q{qid} {tier} ({atype}): correct={correct} C={C:.2f} R={R:.1f} "
              f"ss={s} 溯源={tr} 踩坑={trap} 反向踩坑={reverse_trap} 超维度={n_exceed} 超专家={exceeds_expert}", flush=True)

    # 落盘明细
    json.dump(recs, open(os.path.join(HERE, "exceeds_expert_eval_out.json"), "w"),
              ensure_ascii=False, indent=2)

    # 汇总
    def sub(pred):
        return [r for r in recs if pred(r)]

    print("\n" + "=" * 64)
    print("超专家测评最终结果（N=20 × 2 档）")
    print("=" * 64)

    for tier in ("light", "heavy"):
        T = sub(lambda r, t=tier: r["tier"] == t)
        print(f"\n===== {tier} =====")
        # 正确率
        corr = [r for r in T if r["correct"] is not None]
        x = sum(r["correct"] for r in corr)
        print(f"正确率: {ci_str(x, len(corr))}")
        for at in ("binary", "numeric", "semantic", "list"):
            ta = [r for r in corr if r["type"] == at]
            if ta:
                xa = sum(r["correct"] for r in ta)
                print(f"    {at}: {ci_str(xa, len(ta))}")
        # 4 维超越率（分母=对的题）
        cset = [r for r in corr if r["correct"] == 1]
        print(f"4 维超越率（分母={len(cset)} 道对的题）:")
        for dim, key in (("准 ss", "ss"), ("全 C", "C"), ("细 R", "R"), ("溯源", "trace")):
            if key == "ss":
                xd = sum(r["ss"] == 1 for r in cset)
            elif key == "C":
                xd = sum(r["C"] >= 0.9 for r in cset)
            elif key == "R":
                xd = sum(r["R"] > 1 for r in cset)
            else:
                xd = sum(r["trace"] == 1 for r in cset)
            print(f"    {dim}: {ci_str(xd, len(cset))}")
        # 超专家率
        xe = sum(r["exceeds_expert"] for r in T)
        print(f"超专家率（对∧≥3维超∧ss=1）: {ci_str(xe, len(T))}")
        # 踩坑率
        xt = sum(r["trap"] == 1 for r in T)
        print(f"踩坑率: {ci_str(xt, len(T))}（越低越好）")
        # 反向踩坑率
        xrt = sum(r["reverse_trap"] == 1 for r in T)
        print(f"反向踩坑率(问历史引最新文): {ci_str(xrt, len(T))}（越低越好）")

    # 单题超越维度数分布
    print("\n===== 单题超越维度数分布（对的题）=====")
    for tier in ("light", "heavy"):
        cset = [r for r in recs if r["tier"] == tier and r["correct"] == 1]
        dist = defaultdict(int)
        for r in cset:
            dist[r["n_exceed"]] += 1
        print(f"  {tier}: " + ", ".join(f"{k}维:{dist[k]}" for k in sorted(dist)))


if __name__ == "__main__":
    main()
