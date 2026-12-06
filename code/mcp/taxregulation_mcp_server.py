#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
taxregulation_mcp_server.py — 税收法规 GraphRAG 适配器 MCP server

与 graphrag-mcp（银行 kg_regulation）同技术栈、peer 平级，是税收法规知识图谱
（tax_regulation 数据源）的 KGAdapter。按 --mode 互斥暴露重/轻两档（SPEC §4.1）：
  heavy（默认）：taxregulation_ask(question, mode="deep"|"fast")，返回契约六件。
  light        ：taxregulation_search_item + taxregulation_search_document，返回材料 + 置信。

与参考实现的差异：税收域向量检索是「富信封」——命中节点之外带整份文件全文 +
关联解读/指引全文 + 关联文件列表 + 附件列表（名字+URL），供 Harness 独立验证查证（Jean 2026-11-22 定制；附件层 11-25 补）。

运行环境：/usr/lib64/anaconda3/envs/graphrag/bin/python
依赖：graphrag_agent.py（同目录，懒加载——import 需 ~10s 连库+建向量检索器）。

tool description 写清正负空间——这是 Harness 路由成败的关键（见 graphrag-2026-advances.md §6.5）。
"""

import os
import sys
import json
import argparse
import asyncio

# 保证 `import graphrag_agent` 在任意 cwd 下都可用
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mcp.server import Server
from mcp.server.stdio import stdio_server
import mcp.types as types

server = Server("taxregulation-mcp")

# ----------------------------------------------------------------------------
# --mode light|heavy：同域两档互斥激活（SPEC §4.1）。harness 经 MCP 注册的 args 传入：
#   heavy（默认）：注册 taxregulation_ask（重档，契约六件）
#   light        ：注册 taxregulation_search_item + taxregulation_search_document（轻档，材料+置信）
# ----------------------------------------------------------------------------
def _parse_mode() -> str:
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--mode", choices=["heavy", "light"], default="heavy")
    args, _ = parser.parse_known_args()
    return args.mode


MODE = _parse_mode()

# 懒加载：import graphrag_agent 要连 Neo4j + 建 2 个向量检索器（~10s），
# 推迟到首次调用，让 initialize / tools/list 秒回。
_agent = None


def _load_agent():
    global _agent
    if _agent is None:
        import graphrag_agent
        _agent = graphrag_agent
    return _agent


def make_text(content: str) -> list[types.TextContent]:
    return [types.TextContent(type="text", text=content)]


def _zero_cost() -> dict:
    """空问/异常兜底路径的统一 cost 块（与 cost._cost_block 同构，保持契约恒有 cost）。"""
    return {
        "elapsed_sec": 0.0,
        "llm_calls": 0,
        "tool_calls": 0,
        "token_usage": {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0},
    }


GRAPH_TOOL = types.Tool(
    name="taxregulation_ask",
    title="税收法规 GraphRAG 问答",
    description=(
        "回答中国税收法规相关的问题。"
        "内部用「精确知识图谱 + 向量检索 + Text2Cypher 图查询」检索，支持多跳与一句多问，"
        "答案带精确溯源（法规文件 document_id / 条款 clause_id）。\n"
        "\n"
        "【处理（正空间）】：\n"
        "- 税种政策：增值税/企业所得税/个人所得税/消费税/关税/印花税等，税率、起征点、计税依据\n"
        "- 纳税申报、发票管理、税收征管、税收优惠/减免、研发费用加计扣除\n"
        "- 法规条文的文本内容检索、数量统计、对象列举、全局/多跳图查询\n"
        "- 一句多问的复杂问题（内部拆子问题逐个回答再汇总）\n"
        "\n"
        "【不处理（负空间）】：\n"
        "- 税收法规之外的任何内容：天气、通用常识、其它文档/数据库/知识图谱\n"
        "- 非税法律（民法典/刑法/公司法等，图里仅作被引锚点、无条款正文）\n"
        "- 不需要税收法规知识就能回答的问题\n"
        "\n"
        "【返回】契约六件 JSON：answer（答案+DataReference 溯源）、in_domain（是否域内）、"
        "confidence（置信度 0~1）、retrieval_state（命中的工具+节点+cypher）、call_trace（内部调用轨迹）、"
        "cost（耗时/LLM 轮数/工具次数/token 观测块）。\n"
        "\n"
        "【何时调用】问题明确涉及中国税收法规时调用；调用后必须读 in_domain / confidence / "
        "retrieval_state 验证答案合理性（不合理则换其它引擎，都不行则如实降级）；域外问题不要调用本工具。"
    ),
    inputSchema={
        "type": "object",
        "properties": {
            "question": {
                "type": "string",
                "description": "关于中国税收法规的问题（中文）",
            },
            "mode": {
                "type": "string",
                "enum": ["deep", "fast"],
                "default": "deep",
                "description": "deep=深度思考（拆子问题+多跳+图查询，适合复杂/一句多问）；fast=快捷（单轮向量检索，适合简单问题）",
            },
        },
        "required": ["question"],
    },
)


# 轻档两 tool 共用入参 schema：只收 question（轻档不跑 LLM 工作流）
_LIGHT_INPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "question": {
            "type": "string",
            "description": "关于中国税收法规的问题（中文）",
        },
    },
    "required": ["question"],
}

LIGHT_ITEM_TOOL = types.Tool(
    name="taxregulation_search_item",
    title="税收法规 条款 向量检索",
    description=(
        "检索中国税收法规的「条款」原文材料（content_vector 索引，统一 ITEM 标签，覆盖全部法规条文）。"
        "返回命中条款 + 所属整份文件全文 + 关联解读/指引全文 + 关联文件列表 + 附件列表（富信封），"
        "返回检索材料而非成品答案，需自行综合。\n"
        "\n"
        "【处理（正空间）】：\n"
        "- 条款原文检索：税率、起征点、计税依据、优惠政策等条文原文\n"
        "- 需要精确条文原文 + 所在文件上下文 + 关联解读/指引时\n"
        "\n"
        "【不处理（负空间）】：\n"
        "- 文件/主题检索（如「有哪些增值税文件」用 taxregulation_search_document）\n"
        "- 数量统计、对象列举（向量检索只返回 top3，用 Cypher 引擎 / taxregulation_ask 深度模式）\n"
        "- 税收法规之外的任何内容\n"
        "\n"
        "【返回】{in_domain, confidence, materials:{items, documents}}：in_domain=是否域内（首条相似度≥0.8）、"
        "confidence=首条相似度 0~1、materials=命中条款(items，带 clause_id/seq/depth/content/score) + "
        "去重后的所属文件富信封(documents，带元数据+整份全文 document_items+关联解读 interpretations/指引 guidance/关联文件 related_documents/附件 attachments(filename+url+file_type))。\n"
        "\n"
        "【何时调用】问题涉及条文原文时调用；拿到 materials 后自行综合答案，并读 in_domain/confidence "
        "验证材料是否可用（不可用则换其它引擎，都不行则如实降级）；域外问题不要调用本工具。"
    ),
    inputSchema=_LIGHT_INPUT_SCHEMA,
)

LIGHT_DOCUMENT_TOOL = types.Tool(
    name="taxregulation_search_document",
    title="税收法规 文件 向量检索",
    description=(
        "检索中国税收法规的「文件」（title_vector 索引，按文件名/主题找相关法规文件）。"
        "返回命中文件 + 整份文件全文 + 关联解读/指引全文 + 关联文件列表 + 附件列表（富信封），"
        "返回检索材料而非成品答案，需自行综合。\n"
        "\n"
        "【处理（正空间）】：\n"
        "- 文件/主题检索：按法规名称或主题找相关法规文件\n"
        "\n"
        "【不处理（负空间）】：\n"
        "- 条款原文检索（用 taxregulation_search_item）\n"
        "- 数量统计、对象列举（用 Cypher 引擎 / taxregulation_ask）\n"
        "- 税收法规之外的任何内容\n"
        "\n"
        "【返回】{in_domain, confidence, materials:{documents}}：documents=命中文件富信封"
        "（元数据+score + 整份全文 document_items + 关联解读/指引 + 关联文件列表 + 附件列表）。\n"
        "\n"
        "【何时调用】问题涉及文件/主题检索时调用；拿到 materials 后自行综合答案，并读 in_domain/confidence "
        "验证材料是否可用（不可用则换其它引擎，都不行则如实降级）；域外问题不要调用本工具。"
    ),
    inputSchema=_LIGHT_INPUT_SCHEMA,
)


def _tools_for_mode() -> list[types.Tool]:
    if MODE == "light":
        return [LIGHT_ITEM_TOOL, LIGHT_DOCUMENT_TOOL]
    return [GRAPH_TOOL]


@server.list_tools()
async def handle_list_tools() -> list[types.Tool]:
    return _tools_for_mode()


def _call_light(tool_name: str, question: str) -> dict:
    """轻档两 tool 的公共分发：拿材料 + 置信，异常降级为 in_domain=False（不把异常给 Harness）。"""
    empty_materials = (
        {"items": [], "documents": []} if tool_name == "taxregulation_search_item"
        else {"documents": []}
    )
    # 被调用信号：打到 stderr（不污染 stdout 的 MCP 协议通道），供 harness 层测试断言
    print(f"[taxregulation-mcp] {tool_name} called: question={question[:60]!r}", file=sys.stderr, flush=True)

    if not question:
        return {"in_domain": False, "confidence": 0.0, "materials": empty_materials, "cost": _zero_cost()}

    try:
        ga = _load_agent()
        if tool_name == "taxregulation_search_item":
            return ga.taxregulation_search_item(question)
        return ga.taxregulation_search_document(question)
    except Exception as e:
        import traceback
        print(f"[taxregulation-mcp] {tool_name} failed: {traceback.format_exc()[-1000:]}", file=sys.stderr, flush=True)
        return {"in_domain": False, "confidence": 0.0, "materials": empty_materials, "error": repr(e), "cost": _zero_cost()}


@server.call_tool()
async def handle_call_tool(name: str, arguments: dict | None) -> list[types.TextContent]:
    arguments = arguments or {}

    # 轻档：taxregulation_search_item / taxregulation_search_document（无 mode，不跑 LLM 工作流）
    if name in ("taxregulation_search_item", "taxregulation_search_document"):
        question = str(arguments.get("question", "")).strip()
        result = _call_light(name, question)
        return make_text(json.dumps(result, ensure_ascii=False, indent=2))

    # 重档：taxregulation_ask
    if name != "taxregulation_ask":
        raise ValueError(f"Unknown tool: {name}")

    question = str(arguments.get("question", "")).strip()
    mode = arguments.get("mode", "deep")
    if mode not in ("deep", "fast"):
        mode = "deep"

    # 被调用信号：打到 stderr（不污染 stdout 的 MCP 协议通道），供 harness 层测试断言
    print(f"[taxregulation-mcp] taxregulation_ask called: mode={mode} question={question[:60]!r}", file=sys.stderr, flush=True)

    if not question:
        return make_text(json.dumps({
            "answer": "问题为空，无法回答。",
            "in_domain": False,
            "confidence": 0.0,
            "retrieval_state": {"tools_used": [], "node_ids": [], "cypher": None},
            "latency_hint": mode,
            "call_trace": [],
            "cost": _zero_cost(),
        }, ensure_ascii=False))

    try:
        ga = _load_agent()
        result = ga.taxregulation_ask(question, mode=mode)
    except Exception as e:
        import traceback
        result = {
            "answer": f"[taxregulation_ask 执行失败] {repr(e)}",
            "in_domain": False,
            "confidence": 0.0,
            "retrieval_state": {"tools_used": [], "node_ids": [], "cypher": None},
            "latency_hint": mode,
            "call_trace": [{"node": "error", "summary": traceback.format_exc()[-1000:]}],
            "cost": _zero_cost(),
        }

    return make_text(json.dumps(result, ensure_ascii=False, indent=2))


async def main():
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options(),
        )


if __name__ == "__main__":
    asyncio.run(main())
