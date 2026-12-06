#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""判断当前 taxregulation-mcp 注册档位（light/heavy），供两套 harness e2e 做 mode-guard skip。

两套 harness e2e 互斥（SPEC §4.1 同域两档互斥激活）：注册轻档（taxregulation-mcp args 含
`--mode light`）时只跑轻档 e2e、跳重档 e2e；注册重档（默认，args 无 `--mode light`）时反之。
e2e 都经 `dsh --profile headless` 跑，故以 DSH headless 的 cordis.patch.yml 为准。
"""

import os

import yaml

_DSH_PATCH = os.path.expanduser("~/.dsh/profiles/headless/cordis.patch.yml")


def taxregulation_mode() -> str:
    """返回 'light' / 'heavy'。解析失败或缺 taxregulation-mcp 注册时默认 'heavy'（重档默认值）。"""
    try:
        with open(_DSH_PATCH) as f:
            patches = yaml.safe_load(f) or []
    except Exception:
        return "heavy"
    for patch in patches:
        if not isinstance(patch, dict):
            continue
        for item in patch.get("insert") or []:
            if not isinstance(item, dict):
                continue
            if item.get("id") != "mcp-taxregulation-mcp":
                continue
            args = (item.get("config") or {}).get("args") or []
            return "light" if "light" in args else "heavy"
    return "heavy"
