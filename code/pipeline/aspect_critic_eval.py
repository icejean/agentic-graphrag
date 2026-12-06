#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""aspect_critic_eval.py — 严谨层 synthesis_soundness 批量判分（20 题两档）。

对 ragas_eval_out/q{id}.json 已落盘的两档答案，用 AspectCritic rubric 判「综合结论能否
从所引条文正确推出 / 是否过度推理」。context = 该档检索富信封（所引条文在 context 中）。

judge = deepseek-v4-pro（同 ragas_eval.py）。输出 synthesis_soundness.csv + 逐题 JSON。

用法（graphrag conda 环境）：
  /usr/lib64/anaconda3/envs/graphrag/bin/python aspect_critic_eval.py --qids 1,2,3
"""
import argparse
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(HERE, "ragas_eval_out")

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


def _make_llm():
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(
        base_url=DEEPSEEK_BASE_URL, api_key=_load_deepseek_key(),
        model=JUDGE_MODEL, temperature=0, max_tokens=8192, reasoning_effort="none",
    )


RUBRIC = (
    "判断候选答案的【事实性细节与结论】能否由【检索上下文】中的法规条文推导出来，是否存在【无依据的编造】。"
    "可推导 = 该细节是检索上下文里条文的直接陈述，或是其合理的逻辑推论"
    "（换表述、更具体、给出算例、追溯废止等都算合理推论）；不要求逐字出现在条文里。"
    "编造 = 没有任何来源依据、凭空给出的细节或结论（既不能从图内 context 推导，"
    "也未标注【网络搜索】或【附件原文】来源）。已标注【网络搜索】/【附件原文】的图外语料不算编造。"
    "判定依据 = 检索上下文（context 里的法规条文全文/解读/指引 + Cypher 查得的条款）。"
    "答案的细节与结论基本都能由上下文推导或已标来源、无明显编造 = 1；存在明显无依据的编造 = 0。"
)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qids", required=True, help="逗号分隔的 qid（对应 ragas_eval_out/q{id}.json）")
    args = ap.parse_args()
    qids = [int(x) for x in args.qids.split(",") if x.strip()]

    from ragas.metrics import AspectCritic
    from datasets import Dataset
    from ragas import evaluate, RunConfig

    llm = _make_llm()
    metric = AspectCritic(name="synthesis_soundness", definition=RUBRIC, strictness=3)

    rows = []  # (qid, tier, question, answer, contexts)
    for qid in qids:
        d = json.load(open(os.path.join(OUT_DIR, f"q{qid}.json")))
        for tier in ("light", "heavy"):
            ctx = [c[:3000] for c in d[tier]["contexts"]] or [""]
            rows.append((qid, tier, d["question"], d[tier]["answer"], ctx))

    ds = Dataset.from_dict({
        "question": [r[2] for r in rows],
        "answer": [r[3] for r in rows],
        "contexts": [r[4] for r in rows],
    })
    res = evaluate(ds, metrics=[metric], llm=llm, raise_exceptions=True,
                   run_config=RunConfig(seed=42))
    df = res.to_pandas()
    df.insert(0, "qid", [r[0] for r in rows])
    df.insert(1, "tier", [r[1] for r in rows])

    out_csv = os.path.join(HERE, "synthesis_soundness.csv")
    df.to_csv(out_csv, index=False)
    print(f"已写 {out_csv}")
    print(df[["qid", "tier", "synthesis_soundness"]].to_string(index=False))

    for tier in ("light", "heavy"):
        sub = df[df["tier"] == tier]["synthesis_soundness"]
        print(f"  {tier}: mean={sub.mean():.3f}  n={len(sub)}")


if __name__ == "__main__":
    main()
