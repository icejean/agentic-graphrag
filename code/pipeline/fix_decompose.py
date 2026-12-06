#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""fix_decompose.py — 修复 gold decompose 过度切分，重算 C/R。

问题：decompose(gold) 把 gold 里的举例（A/B/C 公司带金额）、并列列举（国税函3号列 8 个福利费
项目）、背景说明都拆成"必覆盖"原子陈述，导致答案正确回答题目却 C 很低（q659=0.27、q642=0.71）。

修复：gold 只拆【核心结论/规则】（直接回答题目所问），忽略举例/并列列举/背景/免责声明。
答案的 decompose（S_a）不动，复用 bonus_metric_out.json 里的 n_Sa_dedup。

输出：bonus_metric_out_fixed.json（新 S_g、coverage、C、R）。

用法（graphrag conda 环境）：
  /usr/lib64/anaconda3/envs/graphrag/bin/python fix_decompose.py --qids 659,642   # 冒烟
  /usr/lib64/anaconda3/envs/graphrag/bin/python fix_decompose.py                 # 全量 20 题
"""
import argparse
import csv
import hashlib
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = os.path.join(HERE, "ragas_eval_out", "ragas_scores.csv")
BONUS_PATH = os.path.join(HERE, "bonus_metric_out.json")
OUT_PATH = os.path.join(HERE, "bonus_metric_out_fixed.json")
CACHE_PATH = os.path.join(HERE, "fix_decompose_cache.json")

os.environ.pop("ALL_PROXY", None)
os.environ.pop("all_proxy", None)

DEEPSEEK_BASE_URL = "https://api.deepseek.com/v1"
JUDGE_MODEL = "deepseek-v4-pro"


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


def _parse_list(text):
    m = re.search(r"\[.*\]", text, re.DOTALL)
    if m:
        try:
            obj = json.loads(m.group(0))
            if isinstance(obj, list):
                return [s for s in obj if isinstance(s, str)]
        except (json.JSONDecodeError, TypeError):
            pass
    return None


def _parse_json(text):
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(0))
        except (json.JSONDecodeError, TypeError):
            pass
    return None


def _cached(key, fn):
    c = _load_cache()
    if key in c:
        return c[key]
    val = fn()
    c[key] = val
    _save_cache()
    return val


# ---------------------------------------------------------------------------
# prompts
# ---------------------------------------------------------------------------
DECOMPOSE_GOLD_PROMPT = """你是税收法规专家。把下面【参考答案】拆成一组【核心结论/规则】的原子陈述。

核心结论 = 直接回答【题目】所问的要点。拆分规则：
1. 只拆核心结论与关键规则；**忽略**以下内容，不要拆成陈述：
   - 举例说明：带具体公司名/金额/日期的案例（如"A公司…750万元…"、"8月21日…200万元…"）；
   - 并列列举：法规条文里为说明而完整罗列的并列项目（只保留与题目直接相关的那一项，其余列举项目不拆）；
   - 背景/政策目的说明（如"为贯彻落实中办、国办…意见"）；
   - 免责声明（"以上内容仅供参考…"）。
2. 每条陈述 = 一个可独立判定真伪的最小命题（能单独判断对/错）。
3. 条件命题保持完整，不拆"如果A则B"。
4. 不改写原文、不补省略的主语、不合并也不过度切分。
5. 只输出 JSON 数组，每个元素是一条陈述字符串，不要任何其他文字。

【题目】
{question}

【参考答案】
{gold}

输出格式：["陈述1", "陈述2", ...]"""


COVERAGE_PROMPT = """判断【答案】是否语义包含/陈述了下面这条【命题】。

语义包含 = 答案中存在该命题的实质（换表述、更细、更具体都算），不要求逐字。
只输出 JSON：{{"score": 0 或 1, "reason": "一句话"}}。score=1 表示答案陈述了该命题，0 表示没有。

【命题】
{gold_stmt}

【答案】
{answer}"""


def decompose_gold(question, gold):
    key = "decg_v1_" + _h(question + "||" + gold)
    raw = _cached(key, lambda: _call(DECOMPOSE_GOLD_PROMPT.format(question=question, gold=gold)))
    if isinstance(raw, list):
        return raw
    lst = _parse_list(raw)
    return lst if lst is not None else (["<<PARSE_FAIL>>" + raw[:200]] if isinstance(raw, str) else [])


def judge_coverage(gold_stmt, answer):
    key = "cov_" + _h(gold_stmt + "||" + answer)
    raw = _cached(key, lambda: _call(COVERAGE_PROMPT.format(gold_stmt=gold_stmt, answer=answer)))
    obj = _parse_json(raw)
    if obj and str(obj.get("score")) in ("0", "1"):
        return int(obj["score"]), obj.get("reason", "")
    return None, (raw[:200] if isinstance(raw, str) else str(raw)[:200])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qids", default="", help="逗号分隔的 qid（冒烟用）")
    args = ap.parse_args()

    rows = list(csv.DictReader(open(CSV_PATH, encoding="utf-8")))
    bonus = json.load(open(BONUS_PATH))
    qids = [x for x in args.qids.split(",") if x.strip()] if args.qids else sorted({r["qid"] for r in rows})

    out = {}
    for qid in qids:
        gold = [r["reference"] for r in rows if r["qid"] == qid][0]
        question = [r["user_input"] for r in rows if r["qid"] == qid][0]
        S_g = decompose_gold(question, gold)
        print(f"\n=== q{qid} ===  |S_g(核心)|={len(S_g)}")
        for s in S_g:
            print(f"    · {s[:70]}")
        q = {"question": question, "S_g": S_g}
        for tier in ("light", "heavy"):
            ans = [r["response"] for r in rows if r["qid"] == qid and r["tier"] == tier][0]
            cov = []
            for g in S_g:
                s, reason = judge_coverage(g, ans)
                cov.append({"stmt": g, "score": s, "reason": reason})
            c = sum(x["score"] == 1 for x in cov) / len(S_g) if S_g else None
            n_sa_dedup = bonus[qid][tier].get("n_Sa_dedup", 0)
            r_ = n_sa_dedup / len(S_g) if S_g else None
            q[tier] = {"coverage": cov, "C": c, "R": r_, "n_Sg": len(S_g), "n_Sa_dedup": n_sa_dedup}
            print(f"  [{tier}] C={c:.2f} R={r_:.1f} (旧 C={bonus[qid][tier]['C']:.2f}, 旧 |S_g|={bonus[qid][tier]['n_Sg']})")
        out[qid] = q

    json.dump(out, open(OUT_PATH, "w"), ensure_ascii=False, indent=2)
    print(f"\n已写 {OUT_PATH}")


if __name__ == "__main__":
    main()
