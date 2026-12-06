#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
切换 taxregulation-mcp 档位：MCP 注册 + 提示词（persona + notes）一起切，light ↔ heavy。

用法（用系统 python3 即可，无需 graphrag env）：
  python3 switch/switch_taxregulation_mode.py light     # 切轻档（两向量工具）
  python3 switch/switch_taxregulation_mode.py heavy     # 切重档（taxregulation_ask）
  python3 switch/switch_taxregulation_mode.py --status  # 查看当前档位

切换范围（5 处，一起切，缺一不可）：
  1. ~/.openclaw/openclaw.json  的 mcp.servers.taxregulation-mcp.args --mode
  2. ~/.dsh/profiles/headless/cordis.patch.yml 的 mcp-taxregulation-mcp.args --mode
  3. ~/.openclaw/workspace/MEMORY.md 的「## 税收法规 GraphRAG」段
  4. ~/.dsh/AGENTS.md 的「## 税收法规 GraphRAG」段
  5. /opt/dataai/data/tax_regulation/tax_regulation_notes.md 的 §一（## 一、GraphRAG → ## 二、检索用法）

注意：税收段插在银行「## GraphRAG 知识图谱问答（graphrag-mcp）」段之前（不是文件尾），
故段边界是「## 税收法规 GraphRAG」→「## GraphRAG 知识图谱问答（graphrag-mcp）」，区别于
银行 switch 的「## GraphRAG → 文件尾」。这样银行 switch 整段替换不会误删税收段。

提示词两档 block 存于 switch/prompts/<name>.<mode>.md（light/heavy 各一份）。
"""

import json
import os
import re
import sys

HOME = os.path.expanduser("~")
HERE = os.path.dirname(os.path.abspath(__file__))
PROMPTS = os.path.join(HERE, "prompts")

OPENCLAW_JSON = os.path.join(HOME, ".openclaw", "openclaw.json")
DSH_PATCH = os.path.join(HOME, ".dsh", "profiles", "headless", "cordis.patch.yml")
MEMORY_MD = os.path.join(HOME, ".openclaw", "workspace", "MEMORY.md")
AGENTS_MD = os.path.join(HOME, ".dsh", "AGENTS.md")
NOTES_MD = "/opt/dataai/data/tax_regulation/tax_regulation_notes.md"


def _current_mode():
    """读 openclaw.json 里 taxregulation-mcp args，返回 light/heavy（无 --mode 默认 heavy）。"""
    with open(OPENCLAW_JSON) as f:
        cfg = json.load(f)
    args = cfg["mcp"]["servers"]["taxregulation-mcp"]["args"]
    return args[args.index("--mode") + 1] if "--mode" in args else "heavy"


def _switch_openclaw(mode):
    raw = open(OPENCLAW_JSON).read()
    pat = re.compile(r'(taxregulation_mcp_server\.py",\s*\n\s*"--mode",\s*\n\s*")[^"]*(")')
    new, n = pat.subn(lambda m: m.group(1) + mode + m.group(2), raw)
    assert n == 1, f"openclaw.json taxregulation-mcp --mode 命中 {n} 处，应 1 处"
    open(OPENCLAW_JSON, "w").write(new)


def _switch_dsh_patch(mode):
    raw = open(DSH_PATCH).read()
    pat = re.compile(r'(taxregulation_mcp_server\.py\s*\n\s*-\s*--mode\s*\n\s*-\s*)(light|heavy)')
    new, n = pat.subn(lambda m: m.group(1) + mode, raw)
    assert n == 1, f"cordis.patch.yml taxregulation-mcp --mode 命中 {n} 处，应 1 处"
    open(DSH_PATCH, "w").write(new)


def _swap_prompt_section(path, block):
    """把 path 里「## 税收法规 GraphRAG」段替换为 block（段边界到银行「## GraphRAG 知识图谱问答」之前）。"""
    text = open(path).read()
    start = text.find("## 税收法规 GraphRAG")
    end = text.find("## GraphRAG 知识图谱问答（graphrag-mcp）")
    assert start != -1, f"{path} 找不到「## 税收法规 GraphRAG」段"
    assert end != -1 and end > start, f"{path} 找不到税收段结束边界（银行 GraphRAG 段）"
    # block 自带结尾换行；补一个空行 + 分隔线，再接银行段
    open(path, "w").write(text[:start] + block + "\n---\n\n" + text[end:])


def _swap_notes_section(mode):
    """把 notes.md 的 §一（## 一、GraphRAG → ## 二、检索用法）替换为目标档 block。"""
    with open(os.path.join(PROMPTS, f"notes.{mode}.md")) as f:
        block = f.read()
    text = open(NOTES_MD).read()
    start = text.find("## 一、GraphRAG")
    end = text.find("## 二、检索用法")
    assert start != -1 and end != -1, f"{NOTES_MD} 找不到 §一/§二 边界"
    open(NOTES_MD, "w").write(text[:start] + block + "\n" + text[end:])


def switch(mode):
    if mode not in ("light", "heavy"):
        raise SystemExit(f"未知档位 {mode}，应为 light/heavy")
    _switch_openclaw(mode)
    _switch_dsh_patch(mode)
    for name in ("memory", "agents"):
        with open(os.path.join(PROMPTS, f"{name}.{mode}.md")) as f:
            block = f.read()
        _swap_prompt_section(MEMORY_MD if name == "memory" else AGENTS_MD, block)
    _swap_notes_section(mode)
    print(f"已切到 {mode} 档（MCP 注册 + 3 处提示词一起切）")
    print(f"  校验：注册 --mode = {_current_mode()}")


def main():
    arg = sys.argv[1] if len(sys.argv) > 1 else "--status"
    if arg == "--status":
        print(f"当前档位：{_current_mode()}")
        return
    switch(arg)


if __name__ == "__main__":
    main()
