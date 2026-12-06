#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""cost.py — 成本观测块（cost）纯函数。

_cost_block：统一 cost 块结构；_sum_llm_tokens：累加 AIMessage 的 usage_metadata。
无模块级状态，轻档/重档复用。
"""
from langchain_core.messages import AIMessage

def _cost_block(elapsed: float, llm_calls: int, tool_calls: int, token_usage: dict | None = None) -> dict:
    """统一 cost 观测块（SPEC §4.1 契约扩展）。

    单次 adapter 调用的耗时 / LLM 调用次数 / 工具调用次数 / token 消耗，
    供 DataAI Portal 之外（benchmark 脚本等）统计端到端开销——轻档与重档的口径
    不同（重档 LangGraph 内部多轮 LLM，轻档无 LLM 纯向量检索），靠这里各自如实上报，
    端到端汇总在 Portal 侧做。token_usage 取 OpenAI/DeepSeek 兼容的
    {input_tokens, output_tokens, total_tokens}。
    """
    tu = token_usage or {}
    return {
        "elapsed_sec": round(elapsed, 2),
        "llm_calls": int(llm_calls),
        "tool_calls": int(tool_calls),
        "token_usage": {
            "input_tokens": int(tu.get("input_tokens") or 0),
            "output_tokens": int(tu.get("output_tokens") or 0),
            "total_tokens": int(tu.get("total_tokens") or 0),
        },
    }

def _sum_llm_tokens(messages) -> dict:
    """累加所有 AIMessage 的 token 用量（OpenAI/DeepSeek 兼容），供 cost 统计。

    优先读 langchain 的 ``usage_metadata``（OpenAI 兼容：input_tokens/output_tokens/
    total_tokens）；缺失时回退 ``response_metadata["token_usage"]``（prompt_tokens/
    completion_tokens/total_tokens）。total_tokens 缺失时用 input+output 兜底。
    纯向量检索的轻档无 AIMessage，返回全 0。
    """
    input_tokens = output_tokens = total_tokens = 0
    for m in messages:
        if not isinstance(m, AIMessage):
            continue
        um = getattr(m, "usage_metadata", None) or {}
        if not um:
            tu = (getattr(m, "response_metadata", None) or {}).get("token_usage") or {}
            if tu:
                um = {
                    "input_tokens": tu.get("prompt_tokens", 0),
                    "output_tokens": tu.get("completion_tokens", 0),
                    "total_tokens": tu.get("total_tokens", 0),
                }
        if not um:
            continue
        input_tokens += int(um.get("input_tokens") or 0)
        output_tokens += int(um.get("output_tokens") or 0)
        total_tokens += int(um.get("total_tokens") or 0)
    if total_tokens == 0:
        total_tokens = input_tokens + output_tokens
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
    }
