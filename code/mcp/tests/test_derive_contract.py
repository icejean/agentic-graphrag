#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
_derive_contract 契约反推的确定性单元测试（无 LLM 调用）。

只验「tools_used / graph_tool」从 messages 反推的逻辑：
  - fast 模式（V1 ReAct）：ToolMessage 有 `name`（工具名），`content` 是检索原文（首词非工具名）。
  - deep 模式（V3）：vector_tool 的 ToolMessage 无 `name`（None），`content` 形如 "item_tool 返回：..."。
  - deep 模式 graph_tool：由 generate_cypher 的 AIMessage（content 以 MATCH 开头）反推。

税收域工具名：item_tool / document_tool / graph_tool（无 scenario/subject）。

注意：本文件仍 import graphrag_agent（模块级连 Neo4j + 建 2 个向量检索器，~10s），
但每个用例不调 LLM，纯构造 messages 反推，故结果确定、无漂移。

跑法：
  /usr/lib64/anaconda3/envs/graphrag/bin/python -m pytest tests/test_derive_contract.py -v
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import graphrag_agent as ga
from langchain_core.messages import HumanMessage, AIMessage, ToolMessage


def _derive(messages, mode="deep", answer=None):
    state = {
        "messages": messages,
        "intermediate_results": {},
        "sub_questions": [],
        "sub_answers": [],
    }
    return ga._derive_contract("测试问题", mode, state, 0.0)


def test_fast_mode_tool_name_extraction():
    """fast 模式：ToolMessage 带 name，content 是检索原文，反推 tools_used 必须靠 name。"""
    msgs = [
        HumanMessage(content="增值税起征点是多少？"),
        ToolMessage(content="增值税起征点幅度如下……", tool_call_id="tc1", name="item_tool"),
        AIMessage(content="增值税起征点为月销售额10万元……"),
    ]
    r = _derive(msgs, mode="fast")
    assert "item_tool" in r["retrieval_state"]["tools_used"], \
        f"fast 模式应靠 name 反推出 item_tool，实为 {r['retrieval_state']['tools_used']}"


def test_fast_mode_graph_tool_via_name():
    """fast 模式：graph_tool 也由 ToolMessage.name 反推（content 是图查询结果，非 MATCH）。"""
    msgs = [
        HumanMessage(content="税收法规库里一共有多少份文件？"),
        ToolMessage(content="5025 份……", tool_call_id="tc1", name="graph_tool"),
        AIMessage(content="一共 5025 份文件。"),
    ]
    r = _derive(msgs, mode="fast")
    assert "graph_tool" in r["retrieval_state"]["tools_used"], \
        f"fast 模式应靠 name 反推出 graph_tool，实为 {r['retrieval_state']['tools_used']}"


def test_deep_mode_content_fallback():
    """deep 模式：vector_tool 的 ToolMessage 无 name，content 首词是工具名，走 content 兜底。"""
    msgs = [
        HumanMessage(content="研发费用加计扣除比例？"),
        ToolMessage(content="item_tool 返回：研发费用加计扣除比例100%……", tool_call_id="tc1"),
        AIMessage(content="研发费用加计扣除比例为100%……"),
    ]
    r = _derive(msgs, mode="deep")
    assert "item_tool" in r["retrieval_state"]["tools_used"], \
        f"deep 模式应靠 content 首词兜底反推出 item_tool，实为 {r['retrieval_state']['tools_used']}"


def test_deep_mode_graph_tool_via_cypher():
    """deep 模式：graph_tool 由 generate_cypher 的 AIMessage（MATCH 开头）反推。"""
    msgs = [
        HumanMessage(content="税收法规库里一共有多少份文件？"),
        AIMessage(content="MATCH (d:`__TAX_DOCUMENT__`) WHERE d.domain='tax_regulation' RETURN count(d)"),
        AIMessage(content="5025"),
    ]
    r = _derive(msgs, mode="deep")
    assert "graph_tool" in r["retrieval_state"]["tools_used"], \
        f"deep 模式应靠 MATCH AIMessage 反推出 graph_tool，实为 {r['retrieval_state']['tools_used']}"
    assert r["retrieval_state"]["cypher"], "graph_tool 命中时应带 cypher 文本"


def test_cost_block_derivation():
    """cost 块从 messages 反推：llm_calls=AIMessage 数、tool_calls=ToolMessage 数、token 累加 usage_metadata。"""
    msgs = [
        HumanMessage(content="研发费用加计扣除政策？"),
        AIMessage(content="分解子问题……",
                  usage_metadata={"input_tokens": 100, "output_tokens": 20, "total_tokens": 120}),
        ToolMessage(content="item_tool 返回：……", tool_call_id="tc1"),
        AIMessage(content="相关性判断：relevant",
                  usage_metadata={"input_tokens": 50, "output_tokens": 5, "total_tokens": 55}),
        AIMessage(content="最终答案……",
                  usage_metadata={"input_tokens": 80, "output_tokens": 30, "total_tokens": 110}),
    ]
    r = _derive(msgs, mode="deep")
    cost = r["cost"]
    assert set(cost.keys()) == {"elapsed_sec", "llm_calls", "tool_calls", "token_usage"}, \
        f"cost 字段应为 {sorted(cost.keys())}"
    assert cost["llm_calls"] == 3, f"llm_calls 应为 3，实为 {cost['llm_calls']}"
    assert cost["tool_calls"] == 1, f"tool_calls 应为 1，实为 {cost['tool_calls']}"
    tu = cost["token_usage"]
    assert tu["input_tokens"] == 230, f"input_tokens 应为 230，实为 {tu['input_tokens']}"
    assert tu["output_tokens"] == 55, f"output_tokens 应为 55，实为 {tu['output_tokens']}"
    assert tu["total_tokens"] == 285, f"total_tokens 应为 285，实为 {tu['total_tokens']}"


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-v"]))
