#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fix_ss.py — 修复 ss（synthesis_soundness）judge 误判，重判 grounded 性。

问题：ss judge 只看图内 context，把「靠【网络搜索】定案」的正确答案判成"编造"
（q1037 重档：结论"可以"来自总局热点问答，但图内条文都指向"不可以"→ 误判 ss=0）。

修复：rubric 明确「答案标注了来源（【知识图谱】/【网络搜索】/【附件原文】）= 有据」，
不因与图内 context 不一致就判编造。只判「既无来源标记、又不能从上下文推导」的真编造。

输入 synthesis_soundness.csv（含 retrieved_contexts + response），输出 synthesis_soundness_fixed.csv。
judge = deepseek-v4-pro，strictness=3 投票。

用法（graphrag conda 环境）：
  /usr/lib64/anaconda3/envs/graphrag/bin/python fix_ss.py --qids 1037   # 冒烟
  /usr/lib64/anaconda3/envs/graphrag/bin/python fix_ss.py              # 全量 40 行
"""
import argparse
import ast
import csv
import hashlib
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
SS_PATH = os.path.join(HERE, "synthesis_soundness.csv")
OUT_PATH = os.path.join(HERE, "synthesis_soundness_fixed.csv")
CACHE_PATH = os.path.join(HERE, "fix_ss_cache.json")

os.environ.pop("ALL_PROXY", None)
os.environ.pop("all_proxy", None)

DEEPSEEK_BASE_URL = "https://api.deepseek.com/v1"
JUDGE_MODEL = "deepseek-v4-pro"
STRICTNESS = 3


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


def _vote(prompt, cache_key, n=STRICTNESS):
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


def extract_context_text(rc_str):
    """从 retrieved_contexts（python-repr list of json str）抽可读条文内容。"""
    try:
        objs = ast.literal_eval(rc_str)
    except Exception:
        return rc_str[:4000]
    parts = []
    for o in objs:
        try:
            j = json.loads(o)
            for it in j.get("materials", {}).get("items", []):
                parts.append(f"[clause_id={it.get('clause_id')} document_id={it.get('document_id')}] "
                             f"{it.get('content', '')}")
        except Exception:
            parts.append(str(o)[:500])
    return "\n\n".join(parts)[:6000]


SS_PROMPT = """你是税收法规专家。判断候选答案是否存在【无依据的编造】。

【检索上下文】（图内法规条文）
{contexts}

【候选答案】
{answer}

判定标准：
- 有据 = 细节/结论满足以下任一：
  (a) 能由【检索上下文】里的条文直接陈述或合理推论（换表述、更具体、算例、追溯废止都算合理推论）；
  (b) 答案明确标注了来源（【知识图谱】+document_id/clause_id、【网络搜索】+URL、【附件原文】）。
- 编造 = 既不能由上下文推导、又没有标注任何来源的细节或结论。

特别注意：
- 答案标注了【网络搜索】的结论，即使图内上下文不支持，也不算编造（网络搜索是合法来源）。
- 判定时先看答案每条结论有没有带来源标记；带了就算有据，不要因它与图内上下文不一致就判编造。
- 只有既无来源标记、又不能从上下文推导的，才算编造。

只输出 JSON：{{"score": 0 或 1, "reason": "一句话"}}。1=无明显编造，0=存在明显编造。"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qids", default="", help="逗号分隔的 qid（冒烟用）")
    args = ap.parse_args()

    rows = list(csv.DictReader(open(SS_PATH)))
    if args.qids:
        qset = set(args.qids.split(","))
        rows = [r for r in rows if r["qid"] in qset]

    out_rows = []
    for i, r in enumerate(rows, 1):
        qid, tier = r["qid"], r["tier"]
        ctx = extract_context_text(r["retrieved_contexts"])
        prompt = SS_PROMPT.format(contexts=ctx or "（无检索上下文）", answer=r["response"])
        key = "ss2_" + _h(ctx + "||" + r["response"])
        score, votes = _vote(prompt, key)
        out_rows.append({"qid": qid, "tier": tier, "synthesis_soundness": score})
        old = r.get("synthesis_soundness")
        print(f"[{i}/{len(rows)}] q{qid} {tier}: 旧ss={old} → 新ss={score} (votes={votes})", flush=True)

    with open(OUT_PATH, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["qid", "tier", "synthesis_soundness"])
        w.writeheader()
        w.writerows(out_rows)
    print(f"\n已写 {OUT_PATH}")

    # 汇总翻转情况
    for tier in ("light", "heavy"):
        sub = [x for x in out_rows if x["tier"] == tier]
        n1 = sum(x["synthesis_soundness"] == 1 for x in sub)
        print(f"{tier}: {n1}/{len(sub)} = {n1/len(sub):.3f}")


if __name__ == "__main__":
    main()
