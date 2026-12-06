#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""config.py — taxregulation-mcp（税收法规 KGAdapter）本域配置 + 连接参数加载。

域专属常量（KG_NAME/KG_SCHEMA/KG_NOTES）、Neo4j 连接参数（从 .datasources.json 读）、
DeepSeek/Ollama 模型配置、向量索引名 + 富检索查询、轻档阈值。纯配置，无运行时状态。

与参考实现 kg_regulation 的差异：税收域向量索引只有 2 个（title_vector 文件级 +
content_vector 条款级，统一 ITEM 标签单一 content 索引覆盖全文），且检索查询是
「富信封」——命中节点之外还带整份文件全文 + 关联解读/指引全文 + 关联文件列表
（供 Harness 独立验证查证，Jean 2026-11-22 定制）。
"""
import os
import json

_HOME = os.path.expanduser("~")

# ===== 本域配置（复制模板到新知识域时，只改这一段；部署环境变化也只改这里）=====
KG_NAME = "tax_regulation"       # .datasources.json 里的数据源名 → Neo4j 连接参数从这里读
KG_SCHEMA = "/opt/dataai/data/tax_regulation/tax_regulation_schema.json"  # 资源文件绝对路径
KG_NOTES = "/opt/dataai/data/tax_regulation/tax_regulation_notes.md"      # 资源文件绝对路径

_DATASOURCES_CANDIDATES = (
    os.path.join(_HOME, ".openclaw", "workspace", ".datasources.json"),
    os.path.join(_HOME, ".dsh", "workspace", ".datasources.json"),
)

_OPENCLAW_CONFIG = os.path.join(_HOME, ".openclaw", "openclaw.json")
_DSH_CREDENTIALS = os.path.join(_HOME, ".dsh", ".credentials.yaml")


def _first_existing(paths):
    for p in paths:
        if os.path.isfile(p):
            return p
    return None


def _load_config():
    """从本用户后端 workspace 的 .datasources.json + 后端凭证文件读密钥，仅本地使用。"""
    cfg = {}

    ds_path = _first_existing(_DATASOURCES_CANDIDATES)
    if ds_path is None:
        raise FileNotFoundError(
            f"找不到数据源注册表，已尝试: {', '.join(_DATASOURCES_CANDIDATES)}"
        )
    with open(ds_path) as f:
        ds = json.load(f)
    reg = next(
        (d for d in ds.get("datasources", []) if d.get("name") == KG_NAME),
        None,
    )
    if reg is None:
        raise KeyError(f"数据源注册表 {ds_path} 中没有 {KG_NAME}（{KG_NAME} 知识图谱）")
    cfg["NEO4J_URI"] = reg["url"]
    cfg["NEO4J_USER"] = reg["username"]
    cfg["NEO4J_PASSWORD"] = reg["password"]
    cfg["NEO4J_DATABASE"] = reg.get("database", "neo4j")

    # DeepSeek key（与 harness 共用同一把 key，多用户共用）
    if os.path.isfile(_OPENCLAW_CONFIG):
        with open(_OPENCLAW_CONFIG) as f:
            cfg["DEEPSEEK_API_KEY"] = json.load(f)["models"]["providers"]["deepseek"]["apiKey"]
    elif os.path.isfile(_DSH_CREDENTIALS):
        import yaml
        with open(_DSH_CREDENTIALS) as f:
            cfg["DEEPSEEK_API_KEY"] = yaml.safe_load(f)["refs"]["DEEPSEEK_API_KEY"]
    else:
        raise FileNotFoundError(
            f"找不到 DeepSeek 凭证文件，已尝试: {_OPENCLAW_CONFIG}, {_DSH_CREDENTIALS}"
        )

    return cfg


CFG = _load_config()

NEO4J_URI = CFG["NEO4J_URI"]
NEO4J_USER = CFG["NEO4J_USER"]
NEO4J_PASSWORD = CFG["NEO4J_PASSWORD"]
NEO4J_DATABASE = CFG["NEO4J_DATABASE"]
DEEPSEEK_API_KEY = CFG["DEEPSEEK_API_KEY"]
DEEPSEEK_BASE_URL = "https://api.deepseek.com/v1"
DEEPSEEK_MODEL = "deepseek-v4-flash"

OLLAMA_URL = "http://yangcloud.com.cn:11434"
EMBED_MODEL = "bge-m3"

TOP_K = 3                   # 向量检索 top_k
RECURSION_LIMIT = 50        # 深度思考模式最大循环步数

# ragas 测评专用：重档契约是否输出检索材料 retrieved_contexts。
# 测评置 True；生产部署置 False 回退原契约（不输出中间结果，也省掉重复的向量检索）。
OUTPUT_RETRIEVED_CONTEXTS = True

# ---------------------------------------------------------------------------
# 向量索引 + 富检索查询（税收域 2 个索引）
# 富信封三层：命中节点(L1) → 整份文件全文(L2, seq_no 排序) → 解读/指引全文+关联文件列表(L3)
# 同文件去重：content_vector 多个命中条款落在同一文件时，文件全文/解读/指引只返回一次。
# 注意：ITEM 的 document_id 属性直接给所属文件 id（无需沿 BELONGSTO 链上溯）；全文收集
# 用 `(sib)-[:BELONGSTO*1..]->(doc)` 图遍历（顶层条款→文件 1 跳、内层条款多跳），天然带索引。
# ---------------------------------------------------------------------------

# 条款级索引：content_vector（__TAX_ITEM__.content_embedding）
item_index_name = "content_vector"
item_retrieval_query = """
// 富信封：命中条款 + 整份文件全文 + 关联解读/指引全文 + 关联文件列表（同文件去重）
WITH node AS item, score
WITH COLLECT({clause_id: item.clause_id, document_id: item.document_id, seq: item.seq,
              depth: item.depth, content: item.content, score: score}) AS hits
UNWIND hits AS h
WITH hits, COLLECT(DISTINCT h.document_id) AS doc_ids
UNWIND doc_ids AS did
MATCH (d:`__TAX_DOCUMENT__` {document_id: did})
OPTIONAL MATCH (sib:`__TAX_ITEM__`)-[:BELONGSTO*1..]->(d)
WITH hits, d, sib
ORDER BY sib.seq_no ASC
WITH hits, d, COLLECT({seq: sib.seq, seq_no: sib.seq_no, content: sib.content}) AS doc_items
WITH hits, d, doc_items,
     [(d)-[:HAS_INTERPRETATION]->(i:`__TAX_INTERPRETATION__`) WHERE i.content IS NOT NULL AND size(i.content) > 0 | {interpretation_id: i.interpretation_id, title: i.title, content: i.content}] AS interpretations,
     [(d)-[:HAS_GUIDANCE]->(g:`__TAX_GUIDANCE__`) WHERE g.content IS NOT NULL AND size(g.content) > 0 | {guidance_id: g.guidance_id, title: g.title, content: g.content}] AS guidance,
     [(d)-[:RELATED]->(r:`__TAX_DOCUMENT__`) | {document_id: r.document_id, article_id: r.article_id, title: r.title, source: r.source, region: r.region, level: r.level}] AS related_documents,
     [(d)-[:HAS_ATTACHMENT]->(a:`__TAX_ATTACHMENT__`) | {attachment_id: a.attachment_id, filename: a.filename, url: a.url, file_type: a.file_type}] AS attachments
WITH hits, COLLECT({
    document: {document_id: d.document_id, article_id: d.article_id, title: d.title,
               source: d.source, region: d.region, level: d.level,
               channel_name: d.channel_name, structure_type: d.structure_type,
               effect_level: d.effect_level, issue_date: d.issue_date, publish_date: d.publish_date},
    document_items: doc_items,
    interpretations: interpretations,
    guidance: guidance,
    related_documents: related_documents,
    attachments: attachments
}) AS documents
RETURN {items: hits, documents: documents} as text, 1.0 AS score, {} AS metadata
"""

# 文件级索引：title_vector（__TAX_DOCUMENT__.title_embedding）
document_index_name = "title_vector"
document_retrieval_query = """
// 富信封：命中文件 + 整份文件全文 + 关联解读/指引全文 + 关联文件列表（文件唯一，无需去重）
WITH node AS doc, score
OPTIONAL MATCH (sib:`__TAX_ITEM__`)-[:BELONGSTO*1..]->(doc)
WITH doc, score, sib
ORDER BY sib.seq_no ASC
WITH doc, score, COLLECT({seq: sib.seq, seq_no: sib.seq_no, content: sib.content}) AS doc_items
WITH doc, score, doc_items,
     [(doc)-[:HAS_INTERPRETATION]->(i:`__TAX_INTERPRETATION__`) WHERE i.content IS NOT NULL AND size(i.content) > 0 | {interpretation_id: i.interpretation_id, title: i.title, content: i.content}] AS interpretations,
     [(doc)-[:HAS_GUIDANCE]->(g:`__TAX_GUIDANCE__`) WHERE g.content IS NOT NULL AND size(g.content) > 0 | {guidance_id: g.guidance_id, title: g.title, content: g.content}] AS guidance,
     [(doc)-[:RELATED]->(r:`__TAX_DOCUMENT__`) | {document_id: r.document_id, article_id: r.article_id, title: r.title, source: r.source, region: r.region, level: r.level}] AS related_documents,
     [(doc)-[:HAS_ATTACHMENT]->(a:`__TAX_ATTACHMENT__`) | {attachment_id: a.attachment_id, filename: a.filename, url: a.url, file_type: a.file_type}] AS attachments
WITH COLLECT({
    document: {document_id: doc.document_id, article_id: doc.article_id, title: doc.title,
               source: doc.source, region: doc.region, level: doc.level,
               channel_name: doc.channel_name, structure_type: doc.structure_type,
               effect_level: doc.effect_level, issue_date: doc.issue_date, publish_date: doc.publish_date, score: score},
    document_items: doc_items,
    interpretations: interpretations,
    guidance: guidance,
    related_documents: related_documents,
    attachments: attachments
}) AS documents
RETURN {documents: documents} as text, 1.0 AS score, {} AS metadata
"""

LIGHT_IN_DOMAIN_THRESHOLD = 0.8   # in_domain = 首条（最高相似度）score ≥ 0.8（同银行域 Jean 11-08 裁决）
LIGHT_TOP_K = TOP_K               # 轻档返回 top 3（与重档向量检索同一 k）
