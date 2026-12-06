#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""bonus_metric.py — Bonus 指标（完备性 C + 丰富度 R）正式脚本。

只做两件事（见 bonus-metric-spec.md）：
  1. decompose：gold / 答案 拆原子陈述 S_g / S_a；
  2. coverage judge：每条 gold 陈述是否被答案蕴含 → C = 覆盖数 / |S_g|；
  3. R = |S_a| / |S_g|（纯 count，无 judge）。

读 ragas_eval_out/q{id}.json 已落盘答案（不重跑 dsh）。
judge = deepseek-v4-pro（temperature=0，reasoning_effort="none"）。

用法（graphrag conda 环境）：
  /usr/lib64/anaconda3/envs/graphrag/bin/python bonus_metric.py --qids 1,34
"""
import argparse
import hashlib
import json
import math
import os
import re
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "ragas_eval_out")
CACHE_PATH = os.path.join(HERE, "spike_bonus_cache.json")   # 复用 spike 的 decompose/coverage 缓存
RESULT_PATH = os.path.join(HERE, "bonus_metric_out.json")

DEEPSEEK_BASE_URL = "https://api.deepseek.com/v1"
JUDGE_MODEL = "deepseek-v4-pro"
OLLAMA_URL = "http://yangcloud.com.cn:11434"
EMBED_MODEL = "bge-m3"

os.environ.pop("ALL_PROXY", None)
os.environ.pop("all_proxy", None)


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


# 缓存
_cache = None
def _load_cache():
    global _cache
    if _cache is None:
        _cache = json.load(open(CACHE_PATH)) if os.path.isfile(CACHE_PATH) else {}
    return _cache


def _save_cache():
    json.dump(_cache, open(CACHE_PATH, "w"), ensure_ascii=False, indent=2)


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


# ---------------------------------------------------------------------------
# R 去重（embedding 近义去重）
# ---------------------------------------------------------------------------
def _embed(texts):
    """bge-m3 嵌入（批量），返回 list[list[float]]。"""
    req = urllib.request.Request(
        OLLAMA_URL + "/api/embed",
        data=json.dumps({"model": EMBED_MODEL, "input": texts}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        return json.loads(resp.read().decode("utf-8"))["embeddings"]


def _cos(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def _dedup(statements, threshold=0.90):
    """去重：先精确去重，再对近义重复（embedding cosine ≥ threshold）贪心去重。

    只保留实质性不同的陈述，用于 R 的分子——避免「结论重述 / 文末汇总表重述」
    抬高丰富度（重复表述不是「实质丰富」）。
    """
    if not statements:
        return statements
    uniq, seen = [], set()
    for s in statements:
        s = s.strip()
        if s and s not in seen:
            seen.add(s)
            uniq.append(s)
    if len(uniq) <= 1:
        return uniq
    emb = _embed(uniq)
    kept_emb = []  # 已保留陈述的 embedding，用于近义判重
    kept = []
    for i, s in enumerate(uniq):
        if any(_cos(emb[i], e) >= threshold for e in kept_emb):
            continue
        kept.append(i)
        kept_emb.append(emb[i])
    return [uniq[i] for i in kept]


# ---------------------------------------------------------------------------
# decompose + coverage judge
# ---------------------------------------------------------------------------
DECOMPOSE_PROMPT = """你是税收法规专家。把下面【文本】拆成一组独立的原子陈述。

拆分规则：
1. 每条陈述 = 一个可独立判定真伪的最小命题（能单独判断对/错）。
2. 并列、递进、列举的内容各自成条。
3. 条件命题保持完整，不要拆开「如果A则B」。
4. 不改写原文、不补省略的主语、不合并也不过度切分命题。
5. 忽略免责声明/模板尾注（如「以上内容仅供参考，具体以最新法律法规及相关规定为准」「本答复仅供参考」），不要拆成陈述。
6. 只输出 JSON 数组，每个元素是一条陈述的字符串，不要任何其他文字。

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


def decompose(text):
    key = "dec_v2_" + _h(text)   # v2: decompose 协议加「忽略免责声明」规则，缓存键升级使旧缓存失效
    raw = _cached(key, lambda: _call(DECOMPOSE_PROMPT.format(text=text)))
    if isinstance(raw, list):
        return raw
    lst = _parse_list(raw)
    return lst if lst is not None else (["<<PARSE_FAIL>>" + raw[:200]] if isinstance(raw, str) else [])


def judge_coverage(gold_stmt, answer):
    key = "cov_" + _h(gold_stmt + "||" + answer)
    raw = _cached(key, lambda: _call(COVERAGE_PROMPT.format(gold_stmt=gold_stmt, answer=answer)))
    obj = _parse_json(raw)
    if obj and obj.get("score") in (0, 1, "0", "1"):
        return int(obj["score"]), obj.get("reason", "")
    return None, raw[:200]


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def load_saved(qid):
    with open(os.path.join(OUT_DIR, f"q{qid}.json")) as f:
        return json.load(f)


def compute_one(qid, d):
    gold = d["ground_truth"]
    S_g = decompose(gold)
    out = {"question": d["question"], "S_g": S_g}
    for tier in ("light", "heavy"):
        ans = d[tier]["answer"]
        S_a = decompose(ans)
        cov = []
        for g in S_g:
            s, r = judge_coverage(g, ans)
            cov.append({"stmt": g, "score": s, "reason": r})
        c = sum(x["score"] == 1 for x in cov) / len(S_g) if S_g else None
        S_a_dedup = _dedup(S_a)
        r_ = len(S_a_dedup) / len(S_g) if S_g else None
        out[tier] = {"S_a": S_a, "S_a_dedup": S_a_dedup, "coverage": cov, "C": c, "R": r_,
                     "n_Sg": len(S_g), "n_Sa": len(S_a), "n_Sa_dedup": len(S_a_dedup)}
        print(f"  [{tier}] C={c} R={r_:.3f}  (|S_g|={len(S_g)} |S_a|={len(S_a)}→dedup {len(S_a_dedup)})", flush=True)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qids", default="1,34", help="逗号分隔的 qid")
    args = ap.parse_args()
    qids = [int(x) for x in args.qids.split(",") if x.strip()]

    out = {}
    for qid in qids:
        d = load_saved(qid)
        print(f"=== q{qid} ===", flush=True)
        out[str(qid)] = compute_one(qid, d)

    json.dump(out, open(RESULT_PATH, "w"), ensure_ascii=False, indent=2)

    print("\n=== (C, R) 汇总 ===")
    print(f"{'qid':>4} {'tier':>6} {'|S_g|':>6} {'|S_a|':>6} {'|dedup|':>7} {'C':>6} {'R':>8}")
    for qid in qids:
        o = out[str(qid)]
        for tier in ("light", "heavy"):
            t = o[tier]
            print(f"{qid:>4} {tier:>6} {t['n_Sg']:>6} {t['n_Sa']:>6} {t['n_Sa_dedup']:>7} {t['C']:>6.3f} {t['R']:>8.2f}")
    print(f"\n结果落盘 {RESULT_PATH}")


if __name__ == "__main__":
    main()
