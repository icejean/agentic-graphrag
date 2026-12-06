#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""light_tier.py — 轻档两个向量检索工具（重档子集，SPEC §4.1）。

只吐「材料 + 置信」，不吐 answer/call_trace/latency_hint；图检索由 Harness 用 Cypher 引擎兜底。
复用 core 已建好的两个向量索引 + 富检索查询，无 LLM、纯向量检索。

富信封材料（Jean 2026-11-22 定制）：命中节点之外带整份文件全文 + 关联解读/指引全文 +
关联文件列表，供 Harness 独立验证查证——这是税收域相对银行域的核心差异化。
"""
import time

from config import (
    LIGHT_IN_DOMAIN_THRESHOLD, LIGHT_TOP_K,
    document_index_name, document_retrieval_query,
    item_index_name, item_retrieval_query,
)
from core import graph, embeddings
from cost import _cost_block


def _vector_search_materials(index_name, retrieval_query, question, k=LIGHT_TOP_K):
    """直接跑「向量检索 + 既有 retrieval_query」，返回结构化 dict（原生 Neo4j map）。

    包法与 langchain NODE_VECTOR_INDEX_QUERY 一致：queryNodes 出 top-k 的 node+score，再接既有
    retrieval_query（其内部已含 COLLECT 聚合 + 富信封 MATCH）。返回 rows[0]["text"]，
    即 {items:..., documents:...} / {documents:...} 原生 dict；无命中返回 None。
    """
    q_embedding = embeddings.embed_query(question)
    full_query = (
        "CALL db.index.vector.queryNodes($index, $k, $embedding) "
        "YIELD node, score WITH node, score LIMIT $k\n"
        + retrieval_query
    )
    rows = graph.query(full_query, params={"index": index_name, "k": k, "embedding": q_embedding})
    if not rows:
        return None
    return rows[0].get("text")


def _light_domain_conf(scores):
    """轻档 in_domain / confidence 判定（SPEC §4.1：先写死、后参数化）。

    Jean 11-08 裁决：阈值取「首条（最高相似度）」而非 top-k 均值——均值压低估有强命中的序列
    （[0.9,0.6,0.3] 均值 0.6 不过、首条 0.9 可靠）。故：
      confidence = 首条（最高）score；
      in_domain  = 首条 score ≥ 阈值（0.8）。
    无命中 → (False, 0.0)。scores 内可含 None（字段缺失），过滤后取 max。
    """
    scores = [float(s) for s in scores if isinstance(s, (int, float))]
    if not scores:
        return False, 0.0
    top1 = max(scores)
    confidence = round(top1, 3)
    in_domain = top1 >= LIGHT_IN_DOMAIN_THRESHOLD
    return in_domain, confidence


def taxregulation_search_item(question: str) -> dict:
    """轻档 tool 1：条款向量检索（content_vector）。

    返回 {in_domain, confidence, materials:{items, documents}, cost}。
    items=命中条款（clause_id/seq/depth/content/score），documents=去重后的所属文件富信封
    （元数据 + 整份文件全文 + 关联解读/指引全文 + 关联文件列表）。
    cost：纯向量检索，无 LLM（llm_calls=0）；一次向量检索（tool_calls=1）；token=0。
    """
    t0 = time.time()
    m = _vector_search_materials(item_index_name, item_retrieval_query, question)
    items = (m or {}).get("items", [])
    documents = (m or {}).get("documents", [])
    scores = [i.get("score") for i in items]
    in_domain, confidence = _light_domain_conf(scores)
    return {
        "in_domain": in_domain,
        "confidence": confidence,
        "materials": {"items": items, "documents": documents},
        "cost": _cost_block(time.time() - t0, llm_calls=0, tool_calls=1),
    }


def taxregulation_search_document(question: str) -> dict:
    """轻档 tool 2：文件向量检索（title_vector）。

    返回 {in_domain, confidence, materials:{documents}, cost}。
    documents=命中文件富信封（元数据+score + 整份文件全文 + 关联解读/指引全文 + 关联文件列表）。
    cost：纯向量检索，无 LLM（llm_calls=0）；一次向量检索（tool_calls=1）；token=0。
    """
    t0 = time.time()
    m = _vector_search_materials(document_index_name, document_retrieval_query, question)
    documents = (m or {}).get("documents", [])
    scores = [d.get("document", {}).get("score") for d in documents]
    in_domain, confidence = _light_domain_conf(scores)
    return {
        "in_domain": in_domain,
        "confidence": confidence,
        "materials": {"documents": documents},
        "cost": _cost_block(time.time() - t0, llm_calls=0, tool_calls=1),
    }
