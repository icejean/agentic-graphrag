#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
taxregulation_mcp_server 集成测试。

1) test_graph_tool_schema —— 纯本地，校验 tool 定义（name/正负空间/契约字段），不起 server、不连库。
2) test_taxregulation_mcp_end_to_end —— 起真实 stdio server，跑 list_tools + 域内/域外 call_tool。

跑法（用 graphrag conda 环境）：
  /usr/lib64/anaconda3/envs/graphrag/bin/python -m pytest tests/test_mcp_server.py -v
"""

import asyncio
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

SERVER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "taxregulation_mcp_server.py")
PY = "/usr/lib64/anaconda3/envs/graphrag/bin/python"


def test_graph_tool_schema():
    """校验 tool 定义：name / 正负空间 / 契约字段，无需起 server。"""
    import taxregulation_mcp_server as srv
    t = srv.GRAPH_TOOL
    assert t.name == "taxregulation_ask"
    # 正负空间必须在 description 里同时点明（路由成败关键）
    assert "处理" in t.description and "不处理" in t.description
    # 契约六件要在 description 里点名 in_domain，好让 Harness 知道要验证
    assert "in_domain" in t.description
    # 入参 schema
    assert "question" in t.inputSchema.get("required", [])
    assert t.inputSchema["properties"]["mode"]["enum"] == ["deep", "fast"]


def test_light_tool_schema():
    """轻档两 tool 定义校验：name / 正负空间 / 入参 schema，无需起 server、不连库。"""
    import taxregulation_mcp_server as srv
    it = srv.LIGHT_ITEM_TOOL
    dt = srv.LIGHT_DOCUMENT_TOOL
    # name 对齐
    assert it.name == "taxregulation_search_item"
    assert dt.name == "taxregulation_search_document"
    for t in (it, dt):
        # 正负空间必须同时点明（路由成败关键）
        assert "处理" in t.description and "不处理" in t.description
        # 轻档不吐成品答案，描述须点明「返回材料、自行综合」+ 读 in_domain 验证
        assert "in_domain" in t.description
        assert ("自行" in t.description) and ("综合" in t.description)
        # 入参只收 question（轻档无 mode）
        assert list(t.inputSchema["properties"].keys()) == ["question"]
        assert t.inputSchema["required"] == ["question"]


def test_tools_for_mode(monkeypatch):
    """--mode 互斥激活：heavy 只暴露 taxregulation_ask，light 只暴露两个轻档 tool。"""
    import taxregulation_mcp_server as srv
    monkeypatch.setattr(srv, "MODE", "heavy")
    assert [t.name for t in srv._tools_for_mode()] == ["taxregulation_ask"]
    monkeypatch.setattr(srv, "MODE", "light")
    assert [t.name for t in srv._tools_for_mode()] == [
        "taxregulation_search_item",
        "taxregulation_search_document",
    ]


@pytest.mark.asyncio
async def test_taxregulation_mcp_end_to_end():
    """起真实 stdio server，端到端验证 list_tools + 域内/域外 call_tool。"""
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(command=PY, args=[SERVER])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            # list_tools
            tools = await session.list_tools()
            names = [t.name for t in tools.tools]
            assert "taxregulation_ask" in names, f"应暴露 taxregulation_ask，实为 {names}"

            # 域内题
            r = await session.call_tool("taxregulation_ask", {"question": "增值税起征点是多少？", "mode": "deep"})
            d = json.loads(r.content[0].text)
            for k in ("answer", "in_domain", "confidence", "retrieval_state", "latency_hint", "call_trace"):
                assert k in d, f"契约缺字段 {k}"
            assert d["in_domain"] is True
            assert d["confidence"] >= 0.8
            assert any(k in d["answer"] for k in ("起征点", "免征", "10万", "10万", "5000", "1000"))

            # 域外题
            r2 = await session.call_tool("taxregulation_ask", {"question": "今天天气怎么样？", "mode": "deep"})
            d2 = json.loads(r2.content[0].text)
            assert d2["in_domain"] is False


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
