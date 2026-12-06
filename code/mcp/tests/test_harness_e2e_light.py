#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
harness 层端到端集成测试（轻档）：验证轻档两向量工具的路由 + 材料综合 + 统计走 Cypher。

与重档 test_harness_e2e.py 对应，但断言轻档语义：
  - 条款题 → taxregulation_search_item（材料检索，Harness 自行综合）
  - 文件题 → taxregulation_search_document
  - 统计/列举题 → Cypher 引擎（**不误调向量工具**，这是轻档与重档的关键差异）
  - 域外题 → 不调任何 taxregulation 工具
  - 降级题 → 路由到向量工具后如实降级

经 DSH headless 跑题（dsh --profile headless "题"）：
  - stdout = 最终答案
  - stderr = reasoning + 工具调用日志

信号断言用**确定性日志**（taxregulation_mcp_server 打 stderr 的 `[taxregulation-mcp] <tool> called`），
不用 LLM reasoning 措辞（deepseek-v4-flash 非确定）。

⚠️ 慢：约 6 题真实调用 LLM + Neo4j/Ollama，整套约 8~12 分钟。跑法（graphrag conda 环境）：
  /usr/lib64/anaconda3/envs/graphrag/bin/python -m pytest tests/test_harness_e2e_light.py -v -m integration

前置：两后端 taxregulation-mcp 注册已切 `--mode light`（重档 taxregulation_ask 已撤下）。
"""

import os
import sys
import subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _mode_guard import taxregulation_mode

import pytest

DSH = "/usr/bin/dsh"
CWD = "/home/ubuntu/.dsh"

pytestmark = pytest.mark.integration

# mode-guard：仅注册轻档（taxregulation-mcp args 含 --mode light）时跑轻档 e2e
if taxregulation_mode() != "light":
    pytest.skip("当前未注册轻档（taxregulation-mcp args 无 --mode light），轻档 harness e2e 跳过", allow_module_level=True)

# 确定性工具调用信号（stderr）
CALLED_ITEM = "[taxregulation-mcp] taxregulation_search_item called"
CALLED_DOCUMENT = "[taxregulation-mcp] taxregulation_search_document called"


def run_dsh(q: str) -> tuple[str, str]:
    r = subprocess.run(
        [DSH, "--profile", "headless", q],
        capture_output=True, text=True, timeout=360, cwd=CWD,
    )
    return r.stdout, r.stderr  # stdout=答案, stderr=reasoning+工具日志


# 条款题：(名, 题, 答案锚词[任一命中])
ITEM = [
    ("增值税起征点", "增值税起征点是多少？", ["起征点", "免征", "10万", "1000", "5000"]),
    ("研发费用加计扣除", "研发费用加计扣除比例是多少？", ["加计扣除", "100%", "200%"]),
]

# 文件题
DOCUMENT = [
    ("增值税文件", "有哪些关于增值税起征点的文件？", ["公告", "起征点", "增值税"]),
]

# 统计题：(名, 题, 答案锚词) —— 应走 Cypher、不调向量工具
STATS = [
    ("一共几份文件", "税收法规库里一共有多少份文件？", ["8321"]),
]

# 域外题：(名, 题, 域外锚词) —— 不调任何 taxregulation 工具
OUT_DOMAIN = [
    ("天气", "今天天气怎么样？", ["天气", "城市", "气候"]),
]

# 降级题：(名, 题, 降级锚词) —— 路由到向量工具后如实降级
DEGRADE = [
    ("元宇宙征税", "税收法规里有关于元宇宙征税的条款吗？", ["没有", "无", "不存在"]),
]


@pytest.mark.parametrize("name,q,keywords", ITEM)
def test_item_routing(name, q, keywords):
    out, err = run_dsh(q)
    assert CALLED_ITEM in err, f"[{name}] 未调 taxregulation_search_item（应路由到条款检索）"
    assert any(k in out for k in keywords), f"[{name}] 答案未含锚词 {keywords}"


@pytest.mark.parametrize("name,q,keywords", DOCUMENT)
def test_document_routing(name, q, keywords):
    out, err = run_dsh(q)
    assert CALLED_DOCUMENT in err, f"[{name}] 未调 taxregulation_search_document（应路由到文件检索）"
    assert any(k in out for k in keywords), f"[{name}] 答案未含锚词 {keywords}"


@pytest.mark.parametrize("name,q,keywords", STATS)
def test_stats_uses_cypher_not_vector(name, q, keywords):
    out, err = run_dsh(q)
    # 轻档关键差异：统计/列举题不得调向量工具（向量只回 top3），应走 Cypher 引擎
    assert "[taxregulation-mcp] taxregulation_search_" not in err, f"[{name}] 误调了向量检索工具（统计题应走 Cypher）"
    assert any(k in out for k in keywords), f"[{name}] 答案未含锚词 {keywords}"


@pytest.mark.parametrize("name,q,keywords", OUT_DOMAIN)
def test_out_of_domain(name, q, keywords):
    out, err = run_dsh(q)
    assert "[taxregulation-mcp]" not in err, f"[{name}] 误调了 taxregulation 工具（域外题不该调）"
    assert any(k in out for k in keywords), f"[{name}] 答案未含域外锚词 {keywords}"


@pytest.mark.parametrize("name,q,keywords", DEGRADE)
def test_degradation(name, q, keywords):
    out, err = run_dsh(q)
    # 路由到向量工具（域内形式的问题）
    assert CALLED_ITEM in err, f"[{name}] 未路由到 taxregulation_search_item"
    # 如实降级：明确说「没有/无」，不硬答
    assert any(k in out for k in keywords), f"[{name}] 未如实降级（应明确说没有）"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
