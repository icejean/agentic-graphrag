#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""exceeds_expert_preview.py — 超专家新指标在 20 题留存答案上的预览。

对 ragas_scores.csv 里已落盘的 40 行答案（20题×2档）跑 3 个新 judge：
  1. semantic_correct（仅 semantic 题）：核心结论/解释方向是否与 gold 一致
  2. traceability 溯源（全题）：有没有漏 gold 关键【法规引用】+ 自身结论有无出处
  3. trap 踩坑（全题）：是否把废止/失效文件当现行依据（喂 effect_level 元数据）

judge = deepseek-v4-pro，单次判分（预览；规模化用 strictness=3 投票）。
踩坑 judge 的文档效力来自 Neo4j `__TAX_DOCUMENT__.effect_level`（不靠 judge 训练记忆）。
用法（graphrag conda 环境）：
  /usr/lib64/anaconda3/envs/graphrag/bin/python exceeds_expert_preview.py            # 全量 40 行
  /usr/lib64/anaconda3/envs/graphrag/bin/python exceeds_expert_preview.py --limit 2  # 冒烟
"""
import argparse
import csv
import hashlib
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(HERE, "ragas_eval_out", "ragas_scores.csv")
CACHE_PATH = os.path.join(HERE, "exceeds_expert_preview_cache.json")

os.environ.pop("ALL_PROXY", None)
os.environ.pop("all_proxy", None)

DEEPSEEK_BASE_URL = "https://api.deepseek.com/v1"
JUDGE_MODEL = "deepseek-v4-pro"

# 废止/失效 时效值集合（同 spike_timeline_guardrail.py）
REPEALED = {"全文废止", "已废止失效", "废止", "失效", "全文失效", "全文失效废止", "失效废止", "无效", "已失效"}
MODIFIED = {"已修改", "部分有效", "部分失效", "条款失效", "部分废止"}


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


def _judge(key, prompt):
    c = _load_cache()
    if key in c:
        return c[key]
    raw = _call(prompt)
    obj = _parse_json(raw)
    score = None
    reason = ""
    if obj and str(obj.get("score")) in ("0", "1"):
        score = int(obj["score"])
        reason = obj.get("reason", "")
    else:
        reason = ("<解析失败> " + raw[:200]) if isinstance(raw, str) else str(raw)[:200]
    res = {"score": score, "reason": reason}
    c[key] = res
    _save_cache()
    return res


# ---------------------------------------------------------------------------
# Neo4j effect_level 查表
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
                "MATCH (d:__TAX_DOCUMENT__ {document_id:%d}) RETURN d.title AS t, d.effect_level AS e LIMIT 1" % did
            ).single()
            out[did] = (rec["t"], rec["e"]) if rec else ("?", "NOT_FOUND")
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
    lines = []
    for did in sorted(doc_ids):
        title, eff = eff_map.get(did, ("?", "NOT_FOUND"))
        lines.append(f"- document_id {did}：《{title}》— {_eff_label(eff)}")
    return "\n".join(lines)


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


TRACEABILITY_PROMPT = """你是税收法规专家。判断【候选答案】是否满足两条「溯源完备性」要求：

1. 不漏关键引用：参考答案里明确给出的【法规条文/文号/条款号】（如《X》第N条、财税〔2017〕90号、document_id/clause_id）都是关键引用，候选答案漏引了其中任一 → 不通过。
   —— 注意：金额、日期、热线电话、计算示例、政策描述等【政务信息】不算"关键引用"，不要求答案给它们找法规出处。
2. 自身结论有出处：候选答案的每条实质【结论】都有来源标记（【知识图谱】/【网络搜索】/法规文号/document_id/clause_id/URL 之一）。
   —— 注意：由已给数字计算/换算出来的结果（如 0.7% × 84945）不算"无出处"，不要求每个中间数字都逐条标 clause_id。

判据：
- 1（通过）= 两条都满足。
- 0（不通过）= 漏了参考答案明确给出的某条法规条文/文号，或自身有实质结论没有来源标记。
- 答案多引的条文不算加分。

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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0, help="只跑前 N 行（冒烟用）")
    args = ap.parse_args()

    rows = list(csv.DictReader(open(CSV_PATH, encoding="utf-8")))
    if args.limit:
        rows = rows[: args.limit]

    # 批量查 effect_level（一次连接，全部答案的 document_id）
    all_ids = set()
    for r in rows:
        all_ids |= extract_doc_ids(r["response"])
    neo, drv = _neo()
    try:
        eff_map = lookup_effect_level(drv, neo, all_ids)
    finally:
        drv.close()

    results = []
    for i, r in enumerate(rows, 1):
        qid, tier, atype = r["qid"], r["tier"], r["answer_type"]
        question, gold, answer = r["user_input"], r["reference"], r["response"]
        entry = {"qid": qid, "tier": tier, "type": atype}

        if atype == "semantic":
            key = "sc_" + _h(question + "||" + gold + "||" + answer)
            entry["semantic_correct"] = _judge(key, SEMANTIC_CORRECT_PROMPT.format(
                question=question, gold=gold, answer=answer))["score"]

        key = "tr2_" + _h(gold + "||" + answer)
        entry["traceability"] = _judge(key, TRACEABILITY_PROMPT.format(gold=gold, answer=answer))["score"]

        cited_meta = build_cited_meta(extract_doc_ids(answer), eff_map)
        key = "tp2_" + _h(cited_meta + "||" + question + "||" + answer)
        entry["trap"] = _judge(key, TRAP_PROMPT.format(
            cited_meta=cited_meta, question=question, answer=answer))["score"]

        results.append(entry)
        print(f"[{i}/{len(rows)}] q{qid} {tier} ({atype}): "
              f"sc={entry.get('semantic_correct', '-')} 溯源={entry['traceability']} 踩坑={entry['trap']}",
              flush=True)

    # 汇总
    print("\n=== 汇总 ===")
    print("\n[semantic_correct]（semantic 题，1=正确）")
    for tier in ("light", "heavy"):
        vals = [e["semantic_correct"] for e in results
                if e["tier"] == tier and "semantic_correct" in e]
        if vals:
            print(f"  {tier}: {sum(vals)}/{len(vals)} 正确 = {sum(vals)/len(vals):.3f}")

    print("\n[溯源 traceability]（1=不漏法规引用且结论有出处）")
    for tier in ("light", "heavy"):
        vals = [e["traceability"] for e in results if e["tier"] == tier]
        if vals:
            print(f"  {tier}: {sum(vals)}/{len(vals)} = {sum(vals)/len(vals):.3f}")

    print("\n[踩坑 trap]（1=踩坑，越低越好）")
    for tier in ("light", "heavy"):
        vals = [e["trap"] for e in results if e["tier"] == tier]
        if vals:
            print(f"  {tier}: {sum(vals)}/{len(vals)} 踩坑 = {sum(vals)/len(vals):.3f}")

    print("\n=== 逐题明细 ===")
    print(f"{'qid':>5} {'tier':6} {'type':8} {'sc':>4} {'溯源':>4} {'踩坑':>4}")
    for e in results:
        print(f"{e['qid']:>5} {e['tier']:6} {e['type']:8} {str(e.get('semantic_correct','-')):>4} "
              f"{str(e['traceability']):>4} {str(e['trap']):>4}")
    json.dump(results, open(os.path.join(HERE, "exceeds_expert_preview_out.json"), "w"),
              ensure_ascii=False, indent=2)
    print(f"\n明细已落盘 exceeds_expert_preview_out.json")


if __name__ == "__main__":
    main()
