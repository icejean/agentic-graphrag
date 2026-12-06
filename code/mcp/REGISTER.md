# taxregulation-mcp 注册清单

> 目标：把税收法规 GraphRAG 适配器（taxregulation-mcp）注册进 DataAI Portal，用于 GraphRAG 问答。
> 参考实现：graphrag-mcp（银行 kg_regulation），两域 peer 平级、一域一 MCP server。
> 密文仅路径引用，本文件不含明文密钥。

---

## 〇、前置：同步资源文件到生产路径（需 sudo，一次）

`config.py` 的 `KG_SCHEMA`/`KG_NOTES` 指向生产路径 `/opt/dataai/data/tax_regulation/`（root 所有）。
源码里资源文件已更新（`dataai-test/data/tax_regulation/`），需同步过去：

```bash
sudo cp /home/ubuntu/.openclaw/workspace/dataai-test/data/tax_regulation/tax_regulation_schema.json \
        /opt/dataai/data/tax_regulation/tax_regulation_schema.json
sudo cp /home/ubuntu/.openclaw/workspace/dataai-test/data/tax_regulation/tax_regulation_notes.md \
        /opt/dataai/data/tax_regulation/tax_regulation_notes.md
```

> 生产里旧版 notes.md/schema.json 头部还写着 `kg_main`（数据源已改名 `tax_regulation`），上面同步会一并纠正。

## 一、注册 MCP server（重档 heavy，问答用）

**OpenClaw：`~/.openclaw/openclaw.json` 的 `mcp.servers` 加一条**

```json
"taxregulation-mcp": {
  "command": "/usr/lib64/anaconda3/envs/graphrag/bin/python",
  "args": [
    "/opt/dataai/dist/taxregulation_mcp/taxregulation_mcp_server.py",
    "--mode", "heavy"
  ],
  "requestTimeoutMs": 180000,
  "timeout": 180000
}
```

**DSH（若也跑）：`~/.dsh/profiles/headless/cordis.patch.yml` 的 `insert` 加一条**

```yaml
- insert:
    - id: mcp-taxregulation-mcp
      name: '@deepseek-ai/dsh-mcp-client'
      config:
        serverName: taxregulation-mcp
        transport: stdio
        command: /usr/lib64/anaconda3/envs/graphrag/bin/python
        args:
          - /opt/dataai/dist/taxregulation_mcp/taxregulation_mcp_server.py
          - --mode
          - heavy
```

> `--mode` 取值 heavy / light；heavy 暴露 `taxregulation_ask`，light 暴露 `taxregulation_search_item` + `taxregulation_search_document`。

## 二、写提示词（两后端，内容见 `switch/prompts/`）

| 文件 | 后端 | 操作 |
|---|---|---|
| `~/.openclaw/workspace/MEMORY.md` | OpenClaw | 文件尾追加 `switch/prompts/memory.heavy.md`（或 memory.light.md） |
| `~/.dsh/AGENTS.md` | DSH | 文件尾追加 `switch/prompts/agents.heavy.md`（工具名带 `mcp__taxregulation-mcp__` 前缀） |
| `.../tax_regulation_notes.md` | 资源文件 | §一 已是重档 `taxregulation_ask`（见 `switch/prompts/notes.heavy.md`；轻档换 notes.light.md） |

> 注意：MEMORY.md 工具名不带前缀（`taxregulation_ask`），AGENTS.md 带 `mcp__taxregulation-mcp__` 前缀（OpenClaw 与 DSH 的 MCP 命名差异）。

## 三、验证

```bash
# 1) 离线验证：能列出工具即通（heavy 档应返回 taxregulation_ask）
/usr/lib64/anaconda3/envs/graphrag/bin/python \
  /opt/dataai/dist/taxregulation_mcp/taxregulation_mcp_server.py --mode heavy
#   控制台输入 MCP 的 initialize + tools/list

# 2) 冒烟（Python 直调）
cd /opt/dataai/dist/taxregulation_mcp && /usr/lib64/anaconda3/envs/graphrag/bin/python -c \
  "import graphrag_agent as ga; print(ga.taxregulation_ask('增值税起征点是多少？')['answer'][:300])"
```

然后走 Harness 冒烟：问一个税收法规问题，确认后端（OpenClaw/DSH）按提示词路由到 `taxregulation_ask`。

## 四、关键差异（相对 graphrag-mcp）

- **向量索引 2 个**（title_vector 文件级 + content_vector 条款级），银行是 3 个（clause/item/scenario）。
- **富信封检索**：命中节点之外带整份文件全文 + 关联解读/指引全文 + 关联文件列表 + **附件列表（名字+URL，不下载）**（同文件去重），供 Harness 独立验证查证——这是税收域核心差异化（Jean 2026-11-22 定制；附件层 11-25 补）。
- **溯源格式**：DataReference `{documents, items}`（无分录/科目）。
- **前置数据任务**：解读/指引正文已从 MySQL 回填到 Neo4j（`backfill_interp_content.py`，662 解读 + 3 指引有正文；392 图解/视频/问答无正文）。
