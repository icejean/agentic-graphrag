#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""pytest 配置：注册 integration marker（慢速集成测试）。"""


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "integration: 慢速集成测试，依赖 Neo4j/Ollama/DeepSeek + DSH，需显式 `-m integration` 跑",
    )
