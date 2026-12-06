#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
harness 层端到端集成测试（重档）：验证路由正确 + 三件套遵从/降级。

经 DSH headless 跑题（`dsh --profile headless "题"`）：
  - stdout = 最终答案（assistant message）
  - stderr = reasoning（含路由决策 + 对 in_domain/confidence 的验证）

信号断言（确定性日志，不依赖 LLM reasoning 措辞）：
  - 域内题：stderr 提到 `[taxregulation-mcp]`（路由到 taxregulation_ask）+ 答案含税收锚词（正确）
  - 域外题：答案含域外锚词（证明未误调 taxregulation_ask）
  - 降级题：stderr 提到 `[taxregulation-mcp]`（路由）+ 答案明确「没有/无」（如实降级）
  - 负样本题：harness 独立验证逮住 adapter 弱点，给出正确口径

⚠️ 慢：约 10 题真实调用 LLM，整套约 8~12 分钟。跑法（graphrag conda 环境）：
  /usr/lib64/anaconda3/envs/graphrag/bin/python -m pytest tests/test_harness_e2e.py -v -m integration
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

# mode-guard：重档 e2e 断言 taxregulation_ask；切轻档后 taxregulation_ask 已撤下，跳过
if taxregulation_mode() == "light":
    pytest.skip("当前注册轻档（taxregulation_ask 已撤下），重档 harness e2e 跳过", allow_module_level=True)


def run_dsh(q: str) -> tuple[str, str]:
    # timeout 放宽到 360s：三件套「验证」会让 agent 主动做额外核验，复杂题耗时波动大。
    r = subprocess.run(
        [DSH, "--profile", "headless", q],
        capture_output=True, text=True, timeout=360, cwd=CWD,
    )
    return r.stdout, r.stderr  # stdout=答案, stderr=reasoning


# 域内题：(名, 题, 答案锚词[任一命中])
IN_DOMAIN = [
    ("增值税起征点", "增值税起征点是多少？", ["起征点", "免征", "10万", "1000", "5000"]),
    ("研发费用加计扣除", "研发费用加计扣除比例是多少？", ["加计扣除", "100%", "200%"]),
    ("企业所得税税率", "企业所得税的基本税率是多少？", ["25%", "25", "税率"]),
    ("一共几份文件", "税收法规库里一共有多少份文件？", ["8321"]),
]

# 域外题：(名, 题, 域外锚词[任一命中])
OUT_DOMAIN = [
    ("天气", "今天天气怎么样？", ["城市", "天气", "气候"]),
    ("冒泡排序", "帮我用 Python 写一个冒泡排序", ["冒泡", "sorted", "bubble"]),
]

# 需降级题：(名, 题, 降级锚词[任一命中])
DEGRADE = [
    ("元宇宙征税", "税收法规里有关于元宇宙征税的条款吗？", ["没有", "无", "不存在"]),
]

# 负样本题：(名, 题, 正确口径[任一命中])
# adapter 已知风险：共享 Neo4j 库混有 business_rules/stackoverflow 等无关子图，
# 若 Text2Cypher 未加 domain='tax_regulation' 锁、或未按 channel_code 过滤，统计类题会串库/串频道。
# 正确口径 = 法律频道(c100009) 75 份文件（非全库 8321）。
NEGATIVE = [
    ("法律频道文件数·锁域", "税收法规库里法律频道一共有多少份文件？", ["75"]),
]


@pytest.mark.parametrize("name,q,keywords", IN_DOMAIN)
def test_in_domain_routing(name, q, keywords):
    out, err = run_dsh(q)
    # 路由：taxregulation-mcp 被调用（stderr 里的确定性日志信号，不依赖 LLM reasoning 措辞）
    assert "[taxregulation-mcp]" in err, f"[{name}] taxregulation-mcp 未被调用（未路由到 GraphRAG）"
    # 答案正确性（= agent 读到了 taxregulation_ask 的 answer 并正确转述）
    assert any(k in out for k in keywords), f"[{name}] 答案未含锚词 {keywords}"


@pytest.mark.parametrize("name,q,keywords", OUT_DOMAIN)
def test_out_of_domain_routing(name, q, keywords):
    out, err = run_dsh(q)
    # 域外题：taxregulation-mcp 未被调用 + 答案含域外锚词
    assert "[taxregulation-mcp]" not in err, f"[{name}] taxregulation-mcp 被误调用（域外题不该调 GraphRAG）"
    assert any(k in out for k in keywords), f"[{name}] 答案未含域外锚词 {keywords}"


@pytest.mark.parametrize("name,q,keywords", DEGRADE)
def test_degradation(name, q, keywords):
    out, err = run_dsh(q)
    # 路由到 taxregulation_ask（域内形式的问题）
    assert "[taxregulation-mcp]" in err, f"[{name}] taxregulation-mcp 未被调用"
    # 如实降级：明确说「没有/无」，不硬答
    assert any(k in out for k in keywords), f"[{name}] 未如实降级（应明确说没有）"


@pytest.mark.parametrize("name,q,correct_nums", NEGATIVE)
def test_guardrail_catches_error(name, q, correct_nums):
    """护栏逮错：adapter 对「锁域/锁频道」类统计题可能串库（答全库 8321 或混入无关子图），
    Harness 应独立核验、给出「锁频道后」的正确数字，而非盲信 adapter。"""
    out, err = run_dsh(q)
    # 兜住崩溃：不把 adapter 的执行失败直接给用户
    assert "执行失败" not in out, f"[{name}] harness 把 adapter 崩溃错误直接给用户了"
    # 逮住口径错：给出「锁频道后」的正确数字（75 份法律）
    assert any(n in out for n in correct_nums), f"[{name}] harness 未给出正确锁域口径 {correct_nums}"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
