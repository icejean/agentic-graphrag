#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""spike_bonus.py — Bonus 指标冒烟（两题：q1 退票费 / q34 起征点）。

对 light/heavy 两档答案做三件事，全链路落盘供肉眼检查：
  1. decompose：gold 与答案各拆成原子陈述 S_g / S_a；
  2. 三个 judge：coverage（答案⊨gold 陈述）/ grounding（材料⊨答案陈述）/ novelty（gold 未覆盖）；
  3. 汇总 Coverage / Bonus / Faithfulness / Score = C + B。

只读 ragas_eval_out/q{id}.json 已落盘答案，不重跑 dsh（非确定且贵）。
judge = deepseek-v4-pro（temperature=0，reasoning_effort="none"），同 ragas_eval.py::_make_llm。

用法（graphrag conda 环境）：
  /usr/lib64/anaconda3/envs/graphrag/bin/python spike_bonus.py --stage decompose --qids 1,34
  /usr/lib64/anaconda3/envs/graphrag/bin/python spike_bonus.py --stage judge     --qids 1,34
"""
import argparse
import hashlib
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "ragas_eval_out")
CACHE_PATH = os.path.join(HERE, "spike_bonus_cache.json")
RESULT_PATH = os.path.join(HERE, "spike_bonus_out.json")

DEEPSEEK_BASE_URL = "https://api.deepseek.com/v1"
JUDGE_MODEL = "deepseek-v4-pro"

# 代理：同 ragas_eval.py，撇 ALL_PROXY 走 http 代理（本机 socksio 未装）。
os.environ.pop("ALL_PROXY", None)
os.environ.pop("all_proxy", None)


# ---------------------------------------------------------------------------
# LLM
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
            base_url=DEEPSEEK_BASE_URL,
            api_key=_load_deepseek_key(),
            model=JUDGE_MODEL,
            temperature=0,
            max_tokens=8192,
            reasoning_effort="none",
        )
    return _llm


def _call(prompt):
    return _make_llm().invoke(prompt).content


# ---------------------------------------------------------------------------
# 缓存（decompose / judge 结果按输入哈希缓存，重跑不重复花钱）
# ---------------------------------------------------------------------------
_cache = None
def _load_cache():
    global _cache
    if _cache is None:
        if os.path.isfile(CACHE_PATH):
            with open(CACHE_PATH) as f:
                _cache = json.load(f)
        else:
            _cache = {}
    return _cache


def _save_cache():
    with open(CACHE_PATH, "w") as f:
        json.dump(_cache, f, ensure_ascii=False, indent=2)


def _cached(key, fn):
    c = _load_cache()
    if key in c:
        return c[key]
    val = fn()
    c[key] = val
    _save_cache()
    return val


def _h(s):
    return hashlib.md5(s.encode("utf-8")).hexdigest()[:12]


# ---------------------------------------------------------------------------
# 解析 LLM 输出
# ---------------------------------------------------------------------------
def _parse_json(text):
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(0))
        except (json.JSONDecodeError, TypeError):
            pass
    return None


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


def _parse_score(text):
    obj = _parse_json(text)
    if obj and obj.get("score") in (0, 1, "0", "1"):
        return int(obj["score"]), obj.get("reason", "")
    return None, text[:200]


# ---------------------------------------------------------------------------
# decompose + 三个 judge
# ---------------------------------------------------------------------------
DECOMPOSE_PROMPT = """你是税收法规专家。把下面【文本】拆成一组独立的原子陈述。

拆分规则：
1. 每条陈述 = 一个可独立判定真伪的最小命题（能单独判断对/错）。
2. 并列、递进、列举的内容各自成条。
3. 条件命题保持完整，不要拆开「如果A则B」。
4. 不改写原文、不补省略的主语、不合并也不过度切分命题。
5. 只输出 JSON 数组，每个元素是一条陈述的字符串，不要任何其他文字。

【文本】
{text}

输出格式：["陈述1", "陈述2", ...]"""

COVERAGE_PROMPT = """判断【答案】是否语义包含/陈述了下面这条【命题】。

语义包含 = 答案中存在该命题的实质（换表述、更细、更具体都算），不要求逐字。
只输出 JSON：{{"score": 0 或 1, "reason": "一句话"}}。score=1 表示答案陈述了该命题，0 表示没有。

【命题】
{gold_stmt}

【答案】
{answer}"""

GROUNDING_PROMPT = """判断【材料】是否支持下面这条【陈述】。

支持 = 该陈述能由材料（整体）演绎推出，或为材料明确陈述，且不与材料矛盾。
允许多条材料综合推出；允许否定式陈述（由材料中「废止/取代/不再单列/同时停止执行」等字样推出）。
纯领域惯例（材料之外的知识）不算支持。
只输出 JSON：{{"score": 0 或 1, "reason": "一句话"}}。score=1 表示材料支持该陈述，0 表示不支持。

【材料】
{material}

【陈述】
{claim}"""

NOVELTY_PROMPT = """判断【参考答案】是否已经覆盖下面这条【陈述】的实质。

覆盖 = 参考答案已经陈述了该命题的实质（换表述、更细、更具体都算）。
只输出 JSON：{{"score": 0 或 1, "reason": "一句话"}}。
score=1 表示【参考答案未覆盖】该陈述（该陈述是新增内容）；score=0 表示【参考答案已覆盖】（不新增）。

【陈述】
{claim}

【参考答案】
{gold}"""


def decompose(text):
    key = "dec_" + _h(text)
    raw = _cached(key, lambda: _call(DECOMPOSE_PROMPT.format(text=text)))
    if isinstance(raw, list):
        return raw
    lst = _parse_list(raw)
    return lst if lst is not None else (["<<PARSE_FAIL>>" + raw[:200]] if isinstance(raw, str) else [])


def judge_coverage(gold_stmt, answer):
    key = "cov_" + _h(gold_stmt + "||" + answer)
    raw = _cached(key, lambda: _call(COVERAGE_PROMPT.format(gold_stmt=gold_stmt, answer=answer)))
    s, r = _parse_score(raw)
    return s, r, raw


def judge_grounding(claim, material):
    key = "grd_" + _h(claim + "||" + material)
    raw = _cached(key, lambda: _call(GROUNDING_PROMPT.format(material=material, claim=claim)))
    s, r = _parse_score(raw)
    return s, r, raw


def judge_novelty(claim, gold):
    key = "nov_" + _h(claim + "||" + gold)
    raw = _cached(key, lambda: _call(NOVELTY_PROMPT.format(claim=claim, gold=gold)))
    s, r = _parse_score(raw)
    return s, r, raw


# ---------------------------------------------------------------------------
# 材料 M 拼接
# ---------------------------------------------------------------------------
def _material(contexts, per_ctx=2500, total=26000):
    parts = []
    for c in contexts:
        parts.append(c[:per_ctx])
    joined = "\n\n---[材料分隔]---\n\n".join(parts)
    return joined[:total]


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def load_saved(qid):
    with open(os.path.join(OUT_DIR, f"q{qid}.json")) as f:
        return json.load(f)


def run_decompose(qids):
    out = {}
    for qid in qids:
        d = load_saved(qid)
        out[qid] = {
            "gold": d["ground_truth"],
            "question": d["question"],
            "S_g": decompose(d["ground_truth"]),
            "light": {"S_a": decompose(d["light"]["answer"])},
            "heavy": {"S_a": decompose(d["heavy"]["answer"])},
        }
        print(f"[q{qid}] S_g={len(out[qid]['S_g'])}条 "
              f"light S_a={len(out[qid]['light']['S_a'])}条 "
              f"heavy S_a={len(out[qid]['heavy']['S_a'])}条", flush=True)
    return out


def run_judge(qids, decompose_out):
    for qid in qids:
        d = load_saved(qid)
        gold = d["ground_truth"]
        S_g = decompose_out[str(qid)]["S_g"]
        print(f"\n=== q{qid} ===", flush=True)
        for tier in ("light", "heavy"):
            ans = d[tier]["answer"]
            ctx = d[tier]["contexts"]
            M = _material(ctx)
            S_a = decompose_out[str(qid)][tier]["S_a"]

            # coverage：每条 gold 陈述是否被答案蕴含
            cov = []
            for g in S_g:
                s, r, _ = judge_coverage(g, ans)
                cov.append({"stmt": g, "score": s, "reason": r})
                print(f"  [cov {tier}] {s} | {g[:40]}", flush=True)

            # grounding + novelty：每条答案陈述
            grd, nov = [], []
            for a in S_a:
                gs, gr, _ = judge_grounding(a, M)
                ns, nr, _ = judge_novelty(a, gold)
                grd.append({"stmt": a, "score": gs, "reason": gr})
                nov.append({"stmt": a, "score": ns, "reason": nr})
                print(f"  [grd/nov {tier}] g={gs} n={ns} | {a[:40]}", flush=True)

            c = sum(x["score"] == 1 for x in cov) / len(S_g) if S_g else None
            f_ = sum(x["score"] == 1 for x in grd) / len(S_a) if S_a else None
            n_novel_grd = sum(1 for g_, n_ in zip(grd, nov) if g_["score"] == 1 and n_["score"] == 1)
            b_count = n_novel_grd / len(S_g) if S_g else None      # 按 gold 粒度计数（可 >1，尺度不稳）
            b_density = n_novel_grd / len(S_a) if S_a else None    # 按答案密度（∈[0,1]，有界可比）

            decompose_out[str(qid)][tier]["coverage"] = cov
            decompose_out[str(qid)][tier]["grounding"] = grd
            decompose_out[str(qid)][tier]["novelty"] = nov
            decompose_out[str(qid)][tier]["C"] = c
            decompose_out[str(qid)][tier]["B_count"] = b_count
            decompose_out[str(qid)][tier]["B_density"] = b_density
            decompose_out[str(qid)][tier]["F"] = f_
            decompose_out[str(qid)][tier]["Score_count"] = (c + b_count) if (c is not None and b_count is not None) else None
            decompose_out[str(qid)][tier]["Score_density"] = (c + b_density) if (c is not None and b_density is not None) else None
            print(f"  >> {tier}: C={c} F={f_} | B_count={b_count} Score_count={decompose_out[str(qid)][tier]['Score_count']} | B_density={b_density} Score_density={decompose_out[str(qid)][tier]['Score_density']}", flush=True)
    return decompose_out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="decompose", choices=["decompose", "judge", "all"])
    ap.add_argument("--qids", default="1,34", help="逗号分隔的 qid")
    args = ap.parse_args()
    qids = [int(x) for x in args.qids.split(",") if x.strip()]

    print(f"stage={args.stage} qids={qids}", flush=True)

    # decompose 输出复用（judge 阶段不重新拆）
    if args.stage in ("decompose", "all"):
        out = run_decompose(qids)
        with open(RESULT_PATH, "w") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        print(f"\n[分解落盘] {RESULT_PATH}")
        if args.stage == "decompose":
            print("\n=== S_g / S_a 逐条 ===")
            for qid in qids:
                o = out[qid]
                print(f"\n## q{qid}  S_g ({len(o['S_g'])} 条)")
                for i, s in enumerate(o["S_g"], 1):
                    print(f"  g{i}: {s}")
                for tier in ("light", "heavy"):
                    print(f"  -- {tier} S_a ({len(o[tier]['S_a'])} 条)")
                    for i, s in enumerate(o[tier]["S_a"], 1):
                        print(f"    a{i}: {s}")
            return

    if args.stage in ("judge", "all"):
        with open(RESULT_PATH) as f:
            out = json.load(f)
        out = run_judge(qids, out)
        with open(RESULT_PATH, "w") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        print(f"\n[判分落盘] {RESULT_PATH}")


if __name__ == "__main__":
    main()
