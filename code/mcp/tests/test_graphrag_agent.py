#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
graphrag_agent 集成测试（真实 deepseek-v4-flash + Neo4j + Ollama bge-m3）。

跑法（用 graphrag conda 环境，远程服务需可达）：
  /usr/lib64/anaconda3/envs/graphrag/bin/python -m pytest tests/test_graphrag_agent.py -v
单跑一个：
  /usr/lib64/anaconda3/envs/graphrag/bin/python -m pytest tests/test_graphrag_agent.py -k test_in_domain -v

注意：
- 每题真实调用 LLM，整套约 30~60s。
- deepseek-v4-flash 非确定（见记忆 dataai-flash-ignores-temperature），故：
    * 契约字段（in_domain / confidence / tools_used / 结构五件）严格断言 —— 来自结构化检索态，稳定；
    * 答案内容只用「任一关键词命中」宽松断言 —— 允许表述漂移。
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import graphrag_agent as ga


def _check_contract(r):
    """断言契约结构完整 + 类型正确，返回 r。"""
    assert isinstance(r, dict)
    for k in ("answer", "in_domain", "confidence", "retrieval_state", "latency_hint", "call_trace"):
        assert k in r, f"契约缺字段 {k}"
    assert isinstance(r["in_domain"], bool), "in_domain 应为 bool"
    assert isinstance(r["confidence"], (int, float)) and 0 <= r["confidence"] <= 1, "confidence 应在 [0,1]"
    for k in ("tools_used", "node_ids", "cypher"):
        assert k in r["retrieval_state"], f"retrieval_state 缺 {k}"
    assert isinstance(r["call_trace"], list), "call_trace 应为 list"
    return r


# 域内题：(题目名, 问题, 期望使用的检索工具, 答案宽松关键词[任一命中即过])
IN_DOMAIN_CASES = [
    ("增值税起征点", "增值税起征点是多少？", "item_tool",
     ["起征点", "免征", "10万", "1000", "5000"]),
    ("研发费用加计扣除", "研发费用加计扣除比例是多少？", "item_tool",
     ["加计扣除", "100%", "200%"]),
    ("企业所得税税率", "企业所得税的基本税率是多少？", "item_tool",
     ["25%", "25", "税率"]),
    ("一共几份文件", "税收法规库里一共有多少份文件？", "graph_tool",
     ["8321"]),
]


@pytest.mark.parametrize("name,question,tool,keywords", IN_DOMAIN_CASES)
def test_in_domain(name, question, tool, keywords):
    r = _check_contract(ga.taxregulation_ask(question, mode="deep"))
    assert r["in_domain"] is True, f"[{name}] in_domain 应为 True"
    assert r["confidence"] >= 0.8, f"[{name}] confidence 应 >=0.8，实为 {r['confidence']}"
    assert tool in r["retrieval_state"]["tools_used"], \
        f"[{name}] 应使用 {tool}，实为 {r['retrieval_state']['tools_used']}"
    assert r["answer"].strip(), f"[{name}] answer 不应为空"
    assert any(k in r["answer"] for k in keywords), \
        f"[{name}] answer 应含 {keywords} 之一：{r['answer'][:120]}"


def test_out_of_domain():
    r = _check_contract(ga.taxregulation_ask("今天天气怎么样？", mode="deep"))
    assert r["in_domain"] is False, "域外题 in_domain 应为 False"
    assert r["confidence"] < 1.0, "域外题 confidence 应 <1.0"


def test_fast_mode():
    r = _check_contract(ga.taxregulation_ask("增值税起征点是多少？", mode="fast"))
    assert r["in_domain"] is True, "快捷模式域内题 in_domain 应为 True"
    assert r["latency_hint"] == "fast"
    # fast 模式走 V1 ReAct，ToolMessage.name 直接是工具名（content 是检索原文），
    # 反推 tools_used 必须靠 name 字段。
    assert r["retrieval_state"]["tools_used"], "fast 模式 tools_used 不应为空（ReAct ToolMessage.name 反推）"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
