#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""ragas_eval.py — 税收法规域 轻/重两档答案质量 ragas 评估。

先跑一题冒烟：走 e2e Harness（dsh headless）拿完整答案，两档分别切档跑，再用 ragas
参考 gold（qa_gold）多维判分对比。judge=DeepSeek Pro(deepseek-v4-pro)，embedding=Ollama bge-m3。

流程：
  1. 从 MySQL tax_regulation.qa_gold 读 gold（question + answer 作为 ground_truth）
  2. 切轻档 → dsh headless 跑题 → 拿轻档答案
  3. 切重档(deep) → dsh headless 跑题 → 拿重档答案
  4. ragas 判分（answer_correctness / answer_similarity / answer_relevancy，均不依赖 contexts）
  5. 输出 轻 vs 重 对比 + 原始答案落盘

用法（graphrag conda 环境，切档脚本内部用系统 python3）：
  /usr/lib64/anaconda3/envs/graphrag/bin/python ragas_eval.py --qid 1
  /usr/lib64/anaconda3/envs/graphrag/bin/python ragas_eval.py --limit 3
"""
import argparse
import glob
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))          # dataai-test/data/tax_documents/
MCP_DIR = "/opt/dataai/dist/taxregulation_mcp"
SWITCH = os.path.join(MCP_DIR, "switch", "switch_taxregulation_mode.py")
TAX_DOCS = HERE                                            # 脚本与 tax_documents 同目录，config.py 就在本目录

DSH = "/usr/bin/dsh"
DSH_CWD = "/home/ubuntu/.dsh"

DEEPSEEK_BASE_URL = "https://api.deepseek.com/v1"
JUDGE_MODEL = "deepseek-v4-pro"        # judge = DeepSeek Pro
OLLAMA_URL = "http://yangcloud.com.cn:11434"
EMBED_MODEL = "bge-m3"                 # 与建图一致

sys.path.insert(0, TAX_DOCS)
from config import mysql_conn_kwargs   # MySQL tax_regulation 连接（含密码，仅本地使用）

import pymysql

# 代理处理：httpx/openai 优先读 ALL_PROXY(socks5)，本机 socksio 未装会报错。
# 撇掉 ALL_PROXY，走 http_proxy/https_proxy（127.0.0.1:7890 HTTP 代理，可 CONNECT 直连）。
# 与 core.py 同款处理。
os.environ.pop("ALL_PROXY", None)
os.environ.pop("all_proxy", None)

OUT_DIR = os.path.join(HERE, "ragas_eval_out")


# ---------------------------------------------------------------------------
# 连接 / 凭证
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


def _make_llm():
    from langchain_openai import ChatOpenAI
    return ChatOpenAI(
        base_url=DEEPSEEK_BASE_URL,
        api_key=_load_deepseek_key(),
        model=JUDGE_MODEL,
        temperature=0,
        max_tokens=16384,               # 长答案的 answer_correctness 输出会超 8192（LLMDidNotFinish）
        reasoning_effort="none",        # deepseek-v4-pro 关 CoT，判分要短回答
    )


def _make_embeddings():
    from langchain_community.embeddings import OllamaEmbeddings
    return OllamaEmbeddings(base_url=OLLAMA_URL, model=EMBED_MODEL)


def _adapt_chinese(metrics, llm):
    """把 LLM-based 指标的提示词适配成中文（answer_similarity 是纯 embedding，无提示词跳过）。

    参考 https://docs.ragas.io/en/v0.3.1/howtos/customizations/metrics/_metrics_language_adaptation/
    参数是小写 "chinese"。adapt_prompts 要 BaseRagasLLM，故先 LangchainLLMWrapper 包一层；
    adapt_instruction=True 同时翻译 instruction + few-shot examples。
    """
    import asyncio
    from ragas import RunConfig
    from ragas.llms.base import LangchainLLMWrapper

    ragas_llm = LangchainLLMWrapper(llm, run_config=RunConfig())
    for m in metrics:
        if not hasattr(m, "adapt_prompts"):
            continue
        for attempt in range(3):  # 翻译 LLM 有抖动，重试 3 次
            try:
                adapted = asyncio.run(
                    m.adapt_prompts(language="chinese", llm=ragas_llm, adapt_instruction=True)
                )
                m.set_prompts(**adapted)
                print(f"  [中文适配] {m.name} ✓")
                break
            except Exception as e:
                if attempt == 2:
                    print(f"  [中文适配] {m.name} 失败(3次)，回退英文: {str(e)[:80]}")
                else:
                    print(f"  [中文适配] {m.name} 重试 {attempt + 1}: {str(e)[:60]}")


def _make_metrics(llm):
    """返回 (metric_map, context_metrics)。

    metric_map 按 answer_type 路由答案指标：binary/numeric 用 SimpleCriteriaScore 二值判分
    （结论/数值 一致=1 否则 0，strictness 自洽投票）；semantic/list 用 stock answer_correctness
    （中文适配）；所有类型都带 answer_similarity 作公共锚。
    context_metrics 用于轻档（有 context 的行）判 faithfulness/context_recall/context_precision。
    """
    from ragas.metrics import (
        answer_similarity,
        context_recall, context_precision,
    )
    from ragas.metrics._simple_criteria import SimpleCriteriaScore

    binary_correct = SimpleCriteriaScore(
        name="binary_correct",
        definition=(
            "判断候选答案的【最终结论】是否与参考答案的【最终结论】一致。"
            "结论一致（如都说「可以抵扣」或都说「不能抵扣」）记 1 分；结论相反记 0 分。"
            "只比较最终结论（能/不能、是/否、可以/不可以、需要/不需要），忽略表述差异和论据详略。"
            "score 只能输出 0 或 1。"
        ),
        strictness=3,
    )
    numeric_correct = SimpleCriteriaScore(
        name="numeric_correct",
        definition=(
            "判断候选答案中【题目所问的关键数值/事实】是否与参考答案精确一致。"
            "先看题目问的是哪个数值，只判题目所问的数值（数值、比例、数量、日期、税率、期限等）："
            "题目所问的数值全部正确记 1 分；题目所问的关键数值错误或缺失记 0 分。"
            "参考答案里出现的背景/对比数值（如过渡期数、其他年度数、其他地区数）若题目未问，"
            "缺失或略过不算错。忽略表述差异，只比较确定性数值。score 只能输出 0 或 1。"
        ),
        strictness=3,
    )

    # stock 指标中文适配（两个 context 指标；answer_correctness 已移除，见下）
    # faithfulness 已按 bonus-metric-spec §1 从跨档对比拿掉（grounding 参照=检索缓存≠真相，
    # 溯源查验已兜底属冗余；且它逐句分解长答案也会爆 token，同 answer_correctness 病）。
    # answer_correctness 也移除（11-28 全量重跑复现）：①语句级逐句分解对长答案爆 token
    # （LLMDidNotFinish，即使 2000 字软约束仍有 2600~3000 字超长答案）；②它是 reference-based
    # 「量距离」指标，超 gold 答案被反向惩罚（0.46）；③其职责（覆盖 gold 原子陈述）已由完备层
    # C 承接，语义/列举题的正确性锚 = C + ss，不再需要它。
    _adapt_chinese(
        [context_recall, context_precision], llm
    )

    metric_map = {
        "binary": [binary_correct, answer_similarity],
        "numeric": [numeric_correct, answer_similarity],
        "list": [answer_similarity],
        "semantic": [answer_similarity],
    }
    context_metrics = [context_recall, context_precision]
    return metric_map, context_metrics


# ---------------------------------------------------------------------------
# 切档 + Harness 跑题
# ---------------------------------------------------------------------------
def _switch_mode(mode):
    r = subprocess.run(["python3", SWITCH, mode], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise SystemExit(f"切档失败 {mode}: {r.stderr.strip()}")
    print(f"  [切档→{mode}] {r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ''}")


def _run_dsh(question, session_id=None, timeout=600):
    cmd = [DSH, "--profile", "headless"]
    if session_id:
        cmd.extend(["--session-id", session_id])
    cmd.append(question)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=DSH_CWD)
    return r.stdout.strip(), r.stderr


def _cleanup_session(session_id):
    """删除指定 session 目录，确保每次跑题都是全新 session（不 resume 旧历史）。"""
    import shutil
    base = os.path.join(os.path.expanduser("~"), ".dsh", "sessions")
    for d in glob.glob(os.path.join(base, "*", session_id)):
        shutil.rmtree(d, ignore_errors=True)


def _session_tool_results(session_id):
    """从 DSH session 文件（session.jsonl.zstd）提取所有 (tool_name, result_text, args)。

    复用 Portal deepseek_harness._parse_dsh_session 的思路：tool/call 建 callId→(工具名, arguments) 映射，
    tool/result 里 tool-result 块的 content 即工具返回原文。args 用于识别 jupyter 的 Cypher 查询目标库。
    """
    base = os.path.join(os.path.expanduser("~"), ".dsh", "sessions")
    paths = glob.glob(os.path.join(base, "*", session_id, "session.jsonl.zstd")) or \
            glob.glob(os.path.join(base, "*", session_id, "session.jsonl"))
    if not paths:
        return []
    path = paths[0]

    if path.endswith(".zstd"):
        r = subprocess.run(["zstd", "-dc", path], capture_output=True, text=True, timeout=30)
        text = r.stdout if r.returncode == 0 else ""
    else:
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
        except Exception:
            text = ""
    if not text:
        return []

    def _text_content(content):
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            return "".join(b.get("text", "") for b in content
                           if isinstance(b, dict) and b.get("type") == "text")
        return ""

    tool_meta = {}  # callId -> (name, args_dict)
    results = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        t = obj.get("type")
        data = obj.get("data", {})
        if t == "tool/call":
            call_id = data.get("callId")
            if call_id:
                try:
                    args = json.loads(data.get("arguments") or "{}")
                except (json.JSONDecodeError, TypeError):
                    args = {}
                if not isinstance(args, dict):
                    args = {}
                tool_meta[call_id] = (data.get("name", ""), args)
        elif t == "tool/result":
            msg = data.get("message", {})
            call_id = (msg.get("source") or {}).get("callId", "")
            tool_name, args = tool_meta.get(call_id, ("", {}))
            result_text = ""
            for block in (msg.get("content") or []):
                if isinstance(block, dict) and block.get("type") == "tool-result":
                    result_text += _text_content(block.get("content"))
            if result_text:
                results.append((tool_name, result_text, args))
    return results


def _is_jupyter_tax_cypher(name, args):
    """识别 jupyter-mcp 对 tax_regulation 库的 Cypher 查询（图检索，也是答案 grounding 材料）。"""
    return ("jupyter-mcp" in name and "run_code" in name
            and args.get("datasource") == "tax_regulation")


def _extract_contexts(session_id, tool_prefix="taxregulation_search"):
    """轻档：向量检索 tool/result + jupyter Cypher 图检索结果 一起作 contexts。

    轻档设计上由 Harness Agent 自主调向量检索（taxregulation_search_*）和图检索（jupyter Cypher），
    两者都是答案的 grounding 材料，须一并纳入 context（否则 faithfulness 会把 Cypher 查到的条文判成「无据」）。
    """
    ctx = []
    for name, text, args in _session_tool_results(session_id):
        if tool_prefix in name or _is_jupyter_tax_cypher(name, args):
            ctx.append(text)
    return ctx


def _extract_heavy_contexts(session_id):
    """重档：taxregulation_ask 契约的 retrieved_contexts + jupyter Cypher 图检索结果。

    DSH 对 >~25K 字的大工具结果会截断并 spill 到 /tmp/dsh-spill-*/...txt（契约含
    retrieved_contexts 后超限）。截断提示里带 spill 路径，据此读回完整契约。
    jupyter Cypher 结果与轻档同理，也是答案 grounding 材料，一并纳入。
    """
    import re
    contexts = []
    for name, text, args in _session_tool_results(session_id):
        if _is_jupyter_tax_cypher(name, args):
            contexts.append(text)
            continue
        if "taxregulation_ask" not in name:
            continue
        # 被截断：从 spill 文件读完整契约
        if "Omitted" in text and "dsh-spill" in text:
            m = re.search(r"stored at:\s*(\S+\.txt)", text)
            if m:
                try:
                    with open(m.group(1), encoding="utf-8") as f:
                        text = f.read()
                except Exception:
                    pass
        try:
            contract = json.loads(text)
            contexts.extend(contract.get("retrieved_contexts", []))
        except (json.JSONDecodeError, AttributeError):
            continue
    return contexts


# ---------------------------------------------------------------------------
# gold
# ---------------------------------------------------------------------------
def _load_gold(qid=None, limit=1, qids=None):
    conn = pymysql.connect(**mysql_conn_kwargs())
    cur = conn.cursor()
    if qids:
        placeholders = ",".join(["%s"] * len(qids))
        cur.execute(
            "SELECT id, question, answer, source_regulation, answer_type "
            f"FROM qa_gold WHERE id IN ({placeholders})", tuple(qids)
        )
        by_id = {r[0]: r for r in cur.fetchall()}
        rows = [by_id[q] for q in qids if q in by_id]  # 保持传入 qids 顺序
    elif qid:
        cur.execute(
            "SELECT id, question, answer, source_regulation, answer_type "
            "FROM qa_gold WHERE id=%s", (qid,)
        )
        rows = cur.fetchall()
    else:
        cur.execute(
            "SELECT id, question, answer, source_regulation, answer_type "
            "FROM qa_gold ORDER BY id LIMIT %s", (limit,)
        )
        rows = cur.fetchall()
    conn.close()
    return rows  # [(id, question, answer, source_regulation, answer_type), ...]


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qid", type=int, default=None, help="只跑 qa_gold 某 id")
    ap.add_argument("--qids", type=str, default=None, help="跑逗号分隔的多个 id（如 1,2,3）")
    ap.add_argument("--limit", type=int, default=1, help="跑前 N 题（默认 1 题冒烟）")
    ap.add_argument("--no-run", action="store_true", help="跳过 dsh，直接用已有答案文件判分")
    args = ap.parse_args()

    os.makedirs(OUT_DIR, exist_ok=True)

    qids = [int(x) for x in args.qids.split(",") if x.strip()] if args.qids else None
    gold = _load_gold(qid=args.qid, limit=args.limit, qids=qids)
    print(f"加载 gold {len(gold)} 条\n")

    # ---- 两档跑题拿答案 ----
    rows = []  # 每题两行：light / heavy
    for gid, question, gt, src_reg, atype in gold:
        atype = atype or "semantic"  # 未标注兜底按 semantic
        print(f"=== 题 #{gid}（{src_reg or '无来源'}）[{atype}] ===")
        print(f"  Q: {question}")

        light_ctx, heavy_ctx = [], []
        if args.no_run:
            with open(os.path.join(OUT_DIR, f"q{gid}.json")) as f:
                saved = json.load(f)
            light_ans, heavy_ans = saved["light"]["answer"], saved["heavy"]["answer"]
            light_ctx = saved.get("light", {}).get("contexts", [])
            heavy_ctx = saved.get("heavy", {}).get("contexts", [])
        else:
            light_sid = f"session-ragas-l{gid}"
            _cleanup_session(light_sid)
            _switch_mode("light")
            light_ans, light_err = _run_dsh(question, session_id=light_sid)
            light_ctx = _extract_contexts(light_sid)
            print(f"  [轻档] 答案 {len(light_ans)} 字，context {len(light_ctx)} 个，路由 taxregulation={('[taxregulation-mcp]' in light_err)}")

            heavy_sid = f"session-ragas-h{gid}"
            _cleanup_session(heavy_sid)
            _switch_mode("heavy")
            heavy_ans, heavy_err = _run_dsh(question, session_id=heavy_sid)
            heavy_ctx = _extract_heavy_contexts(heavy_sid)
            print(f"  [重档] 答案 {len(heavy_ans)} 字，context {len(heavy_ctx)} 个，路由 taxregulation={('[taxregulation-mcp]' in heavy_err)}")

            # 落盘原始答案 + 两档 context，便于人工抽查/复判
            with open(os.path.join(OUT_DIR, f"q{gid}.json"), "w") as f:
                json.dump(
                    {"id": gid, "question": question, "ground_truth": gt,
                     "answer_type": atype,
                     "light": {"answer": light_ans, "contexts": light_ctx},
                     "heavy": {"answer": heavy_ans, "contexts": heavy_ctx}},
                    f, ensure_ascii=False, indent=2,
                )

        rows.append({"qid": gid, "tier": "light", "answer_type": atype,
                     "question": question, "answer": light_ans, "ground_truth": gt,
                     "contexts": light_ctx})
        rows.append({"qid": gid, "tier": "heavy", "answer_type": atype,
                     "question": question, "answer": heavy_ans, "ground_truth": gt,
                     "contexts": heavy_ctx})

    # ---- ragas 判分（按 answer_type 路由指标）----
    print("\n=== ragas 判分（judge=deepseek-v4-pro, embedding=bge-m3）===")
    import pandas as pd
    from collections import defaultdict
    from datasets import Dataset
    from ragas import evaluate, RunConfig

    llm = _make_llm()
    embeddings = _make_embeddings()
    metric_map, context_metrics = _make_metrics(llm)

    by_type = defaultdict(list)
    for r in rows:
        by_type[r["answer_type"]].append(r)

    dfs = []
    for atype, group in sorted(by_type.items()):
        metrics = metric_map[atype]
        ds = Dataset.from_dict({
            "question": [r["question"] for r in group],
            "answer": [r["answer"] for r in group],
            "ground_truth": [r["ground_truth"] for r in group],
        })
        res = evaluate(
            ds, metrics=metrics, llm=llm, embeddings=embeddings,
            raise_exceptions=True, run_config=RunConfig(seed=42),
        )
        df = res.to_pandas()
        df.insert(0, "tier", [r["tier"] for r in group])
        df.insert(0, "qid", [r["qid"] for r in group])
        df.insert(0, "answer_type", [r["answer_type"] for r in group])
        dfs.append(df)
        print(f"  [{atype}] {len(group)} 行已判分", flush=True)

    combined = pd.concat(dfs, ignore_index=True)
    ans_score_cols = sorted({m.name for ms in metric_map.values() for m in ms})

    # ---- 两档 context 指标（faithfulness/context_recall/context_precision）----
    # 轻档 context = 检索 tool/result；重档 context = taxregulation_ask 契约里的 retrieved_contexts。
    ctx_score_cols = [m.name for m in context_metrics]
    ctx_rows = [r for r in rows if r.get("contexts")]
    if ctx_rows:
        print(f"\n=== 两档 context 指标（{len(ctx_rows)} 行）===")
        ctx_ds = Dataset.from_dict({
            "question": [r["question"] for r in ctx_rows],
            "answer": [r["answer"] for r in ctx_rows],
            "contexts": [[c[:3000] for c in r["contexts"]] for r in ctx_rows],  # 富信封截断
            "ground_truth": [r["ground_truth"] for r in ctx_rows],
        })
        ctx_res = evaluate(
            ctx_ds, metrics=context_metrics, llm=llm, embeddings=embeddings,
            raise_exceptions=True, run_config=RunConfig(seed=42),
        )
        ctx_df = ctx_res.to_pandas()
        ctx_df.insert(0, "tier", [r["tier"] for r in ctx_rows])
        ctx_df.insert(0, "qid", [r["qid"] for r in ctx_rows])
        combined = combined.merge(
            ctx_df[["qid", "tier"] + ctx_score_cols], on=["qid", "tier"], how="left"
        )
        print("  [两档 context] 判分完成", flush=True)

    show_cols = ["qid", "tier", "answer_type"] + [c for c in ans_score_cols + ctx_score_cols if c in combined.columns]
    print(combined[show_cols].to_string())

    # ---- 轻 vs 重 汇总（答案级指标）----
    print("\n=== 轻 vs 重 汇总（答案级指标）===")
    for col in ans_score_cols:
        if col not in combined.columns:
            continue  # 本次采样没有该类型题，未计算此指标
        lv = combined[combined["tier"] == "light"][col].mean()
        hv = combined[combined["tier"] == "heavy"][col].mean()
        print(f"  {col:22s} light={lv:.3f}  heavy={hv:.3f}  (重-轻={hv-lv:+.3f})")

    # ---- 两档 context 指标汇总 ----
    print("\n=== 两档 context 指标汇总 ===")
    for col in ctx_score_cols:
        if col not in combined.columns:
            continue
        lv = combined[combined["tier"] == "light"][col].mean()
        hv = combined[combined["tier"] == "heavy"][col].mean()
        print(f"  {col:22s} light={lv:.3f}  heavy={hv:.3f}  (重-轻={hv-lv:+.3f})")

    # ---- 分类型看类型专属指标 ----
    print("\n=== 分类型汇总（类型专属指标）===")
    type_metric = {"binary": "binary_correct", "numeric": "numeric_correct"}
    for atype, mcol in type_metric.items():
        sub = combined[combined["answer_type"] == atype]
        if sub.empty or mcol not in sub.columns:
            continue
        lv = sub[sub["tier"] == "light"][mcol].mean()
        hv = sub[sub["tier"] == "heavy"][mcol].mean()
        print(f"  [{atype:8s}] {mcol:22s} light={lv:.3f}  heavy={hv:.3f}  (重-轻={hv-lv:+.3f})")

    combined.to_csv(os.path.join(OUT_DIR, "ragas_scores.csv"), index=False)
    print(f"\n分数已写 {os.path.join(OUT_DIR, 'ragas_scores.csv')}")


if __name__ == "__main__":
    main()
