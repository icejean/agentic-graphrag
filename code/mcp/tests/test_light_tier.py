#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
轻档（两个向量检索工具）测试。

- test_light_domain_conf：纯逻辑单测（确定性，无 LLM / 无向量查询）
- test_search_item_* / test_search_document_*：真实向量检索集成测试
  （Neo4j + Ollama bge-m3，无 LLM 工作流）

轻档不跑 LLM，只做 embedding + 向量检索，比重档快且确定（score 来自向量索引，非 LLM 漂移）。
in_domain 阈值 0.8（Jean 11-08 裁决：max 而非均值），能把 bge-m3 域外基线（~0.70-0.73）
压到阈值下、域内（~0.85+）仍稳过——域外题可直接断言 in_domain=False。

税收域富信封材料结构：
  taxregulation_search_item → materials:{items, documents}
    items 元素 = {clause_id, document_id, seq, depth, content, score}
    documents 元素 = {document, document_items, interpretations, guidance, related_documents, attachments}
  taxregulation_search_document → materials:{documents}（同上 documents 结构）

跑法（graphrag conda 环境，远程服务需可达）：
  /usr/lib64/anaconda3/envs/graphrag/bin/python -m pytest tests/test_light_tier.py -v
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import graphrag_agent as ga


# ---------------------------------------------------------------------------
# 纯逻辑：_light_domain_conf（Jean 11-08 裁决：confidence=首条 max、in_domain=max≥0.8）
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("scores,expected", [
    ([], (False, 0.0)),
    ([0.9, 0.8, 0.75], (True, 0.9)),     # 首条 max=0.9
    ([0.6, 0.5], (False, 0.6)),          # 首条 max=0.6 < 0.8
    ([0.9, 0.6, 0.3], (True, 0.9)),      # Jean 例子：均值 0.6 不过、首条 0.9 可靠
    ([0.1, 0.9], (True, 0.9)),           # 乱序：取 max
    ([0.9, None, 0.8], (True, 0.9)),     # 过滤 None，取 max
    ([0.8, 0.1], (True, 0.8)),           # 边界：0.8 恰好 ≥ 阈值
    ([0.799], (False, 0.799)),           # 略低于阈值
])
def test_light_domain_conf(scores, expected):
    got = ga._light_domain_conf(scores)
    assert got[0] == expected[0], f"scores={scores} in_domain 应为 {expected[0]}，实为 {got[0]}"
    assert got[1] == pytest.approx(expected[1]), f"scores={scores} confidence 应为 {expected[1]}，实为 {got[1]}"


# ---------------------------------------------------------------------------
# 集成：taxregulation_search_item（条款检索，富信封）
# ---------------------------------------------------------------------------
def test_search_item_in_domain():
    r = ga.taxregulation_search_item("增值税起征点是多少？")
    assert set(r.keys()) == {"in_domain", "confidence", "materials", "cost"}
    assert r["in_domain"] is True
    assert isinstance(r["confidence"], (int, float)) and 0 <= r["confidence"] <= 1
    assert set(r["materials"].keys()) == {"items", "documents"}
    # cost 块（轻档纯向量检索）：无 LLM、一次向量检索、token 全 0
    assert set(r["cost"].keys()) == {"elapsed_sec", "llm_calls", "tool_calls", "token_usage"}
    assert r["cost"]["llm_calls"] == 0
    assert r["cost"]["tool_calls"] == 1
    assert r["cost"]["token_usage"] == {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    items = r["materials"]["items"]
    documents = r["materials"]["documents"]
    assert items, "增值税起征点应命中条款"
    # 条款元素结构：clause_id/document_id/seq/depth/content/score
    for it in items:
        assert set(it.keys()) == {"clause_id", "document_id", "seq", "depth", "content", "score"}, \
            f"条款元素键应为 clause_id/document_id/seq/depth/content/score，实为 {sorted(it.keys())}"
    # 文件富信封结构：document/document_items/interpretations/guidance/related_documents/attachments
    for d in documents:
        assert set(d.keys()) == {"document", "document_items", "interpretations", "guidance", "related_documents", "attachments"}, \
            f"文件元素键应为 document/document_items/interpretations/guidance/related_documents/attachments，实为 {sorted(d.keys())}"
        assert set(d["document"].keys()) == {"document_id", "article_id", "title", "channel_name", "structure_type",
                                            "effect_level", "issue_date", "publish_date", "source", "region", "level"}
        assert isinstance(d["document_items"], list) and d["document_items"], "文件应有整份全文"
        for di in d["document_items"]:
            assert set(di.keys()) == {"seq", "seq_no", "content"}
        assert isinstance(d["interpretations"], list)
        assert isinstance(d["guidance"], list)
        assert isinstance(d["related_documents"], list)
        assert isinstance(d["attachments"], list)
        for att in d["attachments"]:
            assert set(att.keys()) == {"attachment_id", "filename", "url", "file_type"}


def test_search_item_out_of_domain():
    """域外题（阈值 0.8 区分 bge-m3 域外基线 ~0.79）：in_domain 应为 False。

    注意别用「今天天气怎么样」——税收语料含「气象」条款，bge-m3 把「天气↔气象」判成 0.811
    误报（这是轻档纯向量阈值的已知局限，重档 LLM 能正确拒绝）。用无语义重叠的「冒泡排序」。
    """
    r = ga.taxregulation_search_item("帮我写一个冒泡排序")
    assert set(r.keys()) == {"in_domain", "confidence", "materials", "cost"}
    assert set(r["materials"].keys()) == {"items", "documents"}
    assert r["in_domain"] is False
    assert 0 <= r["confidence"] < 0.8
    assert all("score" in it for it in r["materials"]["items"])


# ---------------------------------------------------------------------------
# 集成：taxregulation_search_document（文件检索，富信封）
# ---------------------------------------------------------------------------
def test_search_document_in_domain():
    r = ga.taxregulation_search_document("增值税起征点")
    assert set(r.keys()) == {"in_domain", "confidence", "materials", "cost"}
    assert r["in_domain"] is True
    assert isinstance(r["confidence"], (int, float)) and 0 <= r["confidence"] <= 1
    assert set(r["materials"].keys()) == {"documents"}
    # cost 块（轻档纯向量检索）：无 LLM、一次向量检索、token 全 0
    assert set(r["cost"].keys()) == {"elapsed_sec", "llm_calls", "tool_calls", "token_usage"}
    assert r["cost"]["llm_calls"] == 0
    assert r["cost"]["tool_calls"] == 1
    assert r["cost"]["token_usage"] == {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
    documents = r["materials"]["documents"]
    assert documents, "增值税起征点应命中文件"
    for d in documents:
        assert set(d.keys()) == {"document", "document_items", "interpretations", "guidance", "related_documents", "attachments"}
        assert "score" in d["document"], "文件检索的 score 应嵌在 document 内"


def test_search_document_out_of_domain():
    """域外题：in_domain 应为 False（阈值 0.8）。"""
    r = ga.taxregulation_search_document("帮我写一个冒泡排序")
    assert set(r.keys()) == {"in_domain", "confidence", "materials", "cost"}
    assert set(r["materials"].keys()) == {"documents"}
    assert r["in_domain"] is False
    assert 0 <= r["confidence"] < 0.8


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
