#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""graphrag_agent.py — taxregulation-mcp 公共入口（facade）。

模块划分与参考实现 kg_regulation 一致：config.py（配置）、core.py（运行时状态）、
schema.py（schema 渲染）、cost.py（成本观测）、light_tier.py（轻档两 tool）、
heavy_tier.py（重档 workflow + 入口）。本文件只做重导出，保持既有调用面
（taxregulation_mcp_server / tests）。
"""
import json

# 运行时状态 + 配置（公开名）
from core import *  # noqa: F401,F403
from config import *  # noqa: F401,F403
# 私有名（tests 直接引用）
from cost import _cost_block, _sum_llm_tokens  # noqa: F401
from schema import _render_prop, build_schema  # noqa: F401
from light_tier import (  # noqa: F401
    _vector_search_materials, _light_domain_conf,
    taxregulation_search_item, taxregulation_search_document,
)
from heavy_tier import (  # noqa: F401
    _make_fast_agent, _deep_initial_state, _derive_contract, taxregulation_ask,
)

# ----------------------------------------------------------------------------
# 测试入口
# ----------------------------------------------------------------------------
if __name__ == "__main__":
    import sys
    q = sys.argv[1] if len(sys.argv) > 1 else "增值税起征点是多少？"
    m = sys.argv[2] if len(sys.argv) > 2 else "deep"
    r = taxregulation_ask(q, mode=m)
    print(json.dumps(r, ensure_ascii=False, indent=2))
