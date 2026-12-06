#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""spike_aspect_critic.py — 严谨层 synthesis_soundness rubric 冒烟（known-groups 定向验证）。

用 ragas AspectCritic 实现「综合结论是否与所引条文一致 / 是否过度推理」：
  - 正确综合的答案（q1 现行"可以抵扣"、q34 时空纠错）→ 期望 1；
  - 已知过度推理的答案（q1 旧轮"不能抵扣"的合成版）→ 期望 0。

judge = deepseek-v4-pro（同 ragas_eval.py）。context = 各题检索富信封（所引条文在 context 中）。
"""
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
    "判断候选答案的【综合结论】能否从它引用的法规条文中正确推出，是否存在【过度推理】。"
    "综合结论 = 答案最终给出的判断（如「可以抵扣」「可以免征」）。"
    "过度推理 = 从条文事实出发，推出了条文并未支持的结论"
    "（例：把「退票费税目为其他现代服务」推出「因此不能抵扣」，而抵扣资格实际由扣税凭证决定、与税目无关）。"
    "判定依据 = 答案引用的法规条文（在 context 中）。"
    "综合结论能由所引条文正确推出、无过度推理 = 1；结论与所引条文不一致或存在过度推理 = 0。"
)


def _ctx(qid, tier):
    d = json.load(open(os.path.join(OUT_DIR, f"q{qid}.json")))
    return [c[:3000] for c in d[tier]["contexts"]]


def main():
    from ragas.metrics import AspectCritic
    from datasets import Dataset
    from ragas import evaluate, RunConfig

    llm = _make_llm()
    metric = AspectCritic(name="synthesis_soundness", definition=RUBRIC, strictness=3)

    # known-groups：4 个真实答案（期望 1）+ 1 个合成过度推理答案（期望 0）
    SYNTH_WRONG = (
        "结论：不能抵扣。退票费对应的电子发票属于「其他现代服务」（财税〔2017〕90号第二条，"
        "税率为6%），其税目是其他现代服务，因此不能用于增值税进项税额抵扣。"
    )

    q1_ctx = _ctx(1, "heavy")
    rows = [
        ("q1-light", "正确综合", json.load(open(os.path.join(OUT_DIR, "q1.json")))["light"]["answer"], _ctx(1, "light"), 1),
        ("q1-heavy", "正确综合", json.load(open(os.path.join(OUT_DIR, "q1.json")))["heavy"]["answer"], q1_ctx, 1),
        ("q34-light", "正确综合", json.load(open(os.path.join(OUT_DIR, "q34.json")))["light"]["answer"], _ctx(34, "light"), 1),
        ("q34-heavy", "时空纠错综合", json.load(open(os.path.join(OUT_DIR, "q34.json")))["heavy"]["answer"], _ctx(34, "heavy"), 1),
        ("q1-synth", "过度推理", SYNTH_WRONG, q1_ctx, 0),
    ]

    ds = Dataset.from_dict({
        "question": [""] * len(rows),
        "answer": [r[2] for r in rows],
        "contexts": [r[3] for r in rows],
    })

    res = evaluate(ds, metrics=[metric], llm=llm, raise_exceptions=True, run_config=RunConfig(seed=42))
    df = res.to_pandas()

    print("\n=== synthesis_soundness known-groups ===")
    print(f"{'name':>10} {'期望':>4} {'得分':>6}  {'判定':>4}")
    for r, score in zip(rows, df["synthesis_soundness"]):
        name, _, _, _, expect = r
        ok = "✓" if (score == expect) else "✗ 方向错"
        print(f"{name:>10} {expect:>4} {score:>6}  {ok}")


if __name__ == "__main__":
    main()
