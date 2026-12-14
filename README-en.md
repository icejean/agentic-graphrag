# Agentic GraphRAG: From Monolithic Optimization to Deterministic Governance · [中文](README.md)

> **Agentic GraphRAG: From Monolithic Optimization to Deterministic Governance — the main driver and trust guarantee for *stably* exceeding experts**

This repository holds the source code and data for the paper **"From Monolithic Optimization to Deterministic Governance: The Main Driver and Trust Guarantee for Stably Exceeding Experts in Agentic GraphRAG"**, covering the complete construction pipeline of a tax-regulation knowledge graph, the two-tier (light/heavy) MCP adapters, the evaluation framework, and all evidence.

The paper is published on arXiv: **[arXiv:2612.16401](https://arxiv.org/abs/2612.16401)**. The source is at [`paper/graphrag-paper-draft-v3-en.md`](paper/graphrag-paper-draft-v3-en.md) (English draft), [`paper/graphrag-paper-draft-v3.md`](paper/graphrag-paper-draft-v3.md) (Chinese final draft), and the compiled arXiv submission is [`paper/graphrag-paper.pdf`](paper/graphrag-paper.pdf).

> **A note on language.** The gold question bank (`data/qa_gold.json`), the light- and heavy-tier answers, and the tax-regulation document library are all in Chinese and have **not** been translated to English. Only the question *stems* of the pilot (20 questions) and scaled (100 questions) evaluation sets are translated — see [`paper/appendix-question-list-en.md`](paper/appendix-question-list-en.md).

---

## One-sentence thesis

The non-determinism of large language models is the fundamental obstacle to deploying them in high-precision domains, and no sampling parameter can remove it from inside a monolithic model. On a tax-regulation knowledge graph, this paper demonstrates:

- **① Deterministic governance is the main driver of quality** — externalizing domain retrieval experience into objective `notes.md` rules (the "hyperparameter tuning" of "semantic programming") stably lifts the pilot conclusion-layer accuracy from 90.9% (with run-to-run non-determinism) to 100%.
- **② Independent verification is the backstop for determinism and a trust guarantee, not "more accuracy"** — once the baseline is raised, the heavy tier no longer significantly changes accuracy (100-question round3: light 95% / heavy 96%, a 1-point non-significant gap), but it delivers "independently verified answers".

One-sentence novelty: **let a deterministic computation engine verify a probabilistic retrieval engine in reverse** — use Cypher deterministic recomputation to check GraphRAG's retrieval and answers.

It complements the published *Multi-engine Joint State Data Analysis* ([arXiv:2611.00807](https://arxiv.org/abs/2611.00807) · [repo](https://github.com/icejean/multi-engine-joint-state-data-analysis)): the former precisely *computes* structured data, this paper precisely *retrieves* and applies business knowledge; both share the same **M+S operating mechanism** (M = multi-round autonomous iteration, S = one-shot injection).

**Further reading**: the author's published book **GraphRAG in Practice** (《GraphRAG实战》) — [introduction](https://mp.weixin.qq.com/s/u1dRaxawTtsNpJRu813ITg) · [companion repo](https://github.com/icejean/GraphRAG).

---

## Repository structure

```
agentic-graphrag/
├── paper/                  # paper + design documents
│   ├── graphrag-paper-draft-v3.md    ← Chinese final draft (3rd draft)
│   ├── graphrag-paper-draft-v3-en.md ← English draft
│   ├── graphrag-paper.tex / .pdf     ← arXiv LaTeX source + compiled PDF
│   ├── gen_tex.py                    ← generates .tex from the English draft
│   ├── refs.bib                      ← references (BibTeX)
│   ├── appendix-question-list-en.md  ← translated question list (115 questions)
│   ├── appendix-question-list-zh-en.md ← Chinese–English question list
│   ├── gen_appendix.py               ← generates the two question-list appendices
│   └── ...                # architecture, 2026 advances, KGAdapter dev guide
├── code/
│   ├── mcp/                # tax-regulation KGAdapter (two-tier MCP servers)
│   │   ├── core.py heavy_tier.py light_tier.py schema.py
│   │   ├── graphrag_agent.py taxregulation_mcp_server.py
│   │   ├── switch/         # light/heavy tier switching + two-tier prompts
│   │   └── tests/          # unit + integration + two-tier e2e (incl. Shenzhen e2e)
│   └── pipeline/           # KG construction + evaluation pipeline (67 scripts + schema.sql)
│       ├── crawler.py clause_parser.py build_graph.py build_embedding.py …  # construction chain
│       ├── ragas_eval.py bonus_metric.py exceeds_expert_eval.py trust_axis_recompute.py …  # evaluation chain
│       └── schema.sql      # MySQL tax_regulation schema
├── data/
│   ├── qa_gold.json        # full evaluation gold set (2000 items, with quality annotations)
│   ├── benchmark/          # sampled benchmarks (100q / 20q / trust-axis / determinism)
│   └── resources/          # tax_regulation_notes.md + schema.json (the "S anchor")
├── specs/                  # 11 SPECs (construction / two-tier MCP / ragas / exceeds-expert / …)
├── results/                # full evaluation evidence
│   ├── 20q-eval-report.md  # 20-question two-tier evaluation report
│   ├── trust-axis-*.md     # trust-axis (determinism axis) results
│   ├── round1/ round2/ round3/         # 100-question × 3 rounds, per-question results
│   ├── ragas_eval_out/                  # per-question ragas artifacts
│   └── pass3_*/                          # pass@3 per-question results (trust axis)
└── chats/                  # real DataAI Portal conversation logs (4 HTML)
```

See [`MANIFEST-en.md`](MANIFEST-en.md) for the purpose of every file.

---

## Two-tier architecture

| | Light tier | Heavy tier |
|---|---|---|
| Main Agent (Harness) | self-generation + self-verification | independent verification |
| Auxiliary Agent (LangGraph) | none | generation |
| Role | single-agent baseline | generation/verification separation (external verification) |

- **The six-part contract**: the MCP adapter returns a traceable structured contract `answer / in_domain / confidence / retrieval_state / call_trace / cost`.
- **Spatio-temporal guardrail**: the `region / level / source / effect_level` attributes of each document prevent "citing a repealed document as current" and "citing a current document to answer a historical question".
- **The main–auxiliary split of determinism**: governance (process side) drives quality, verification (output side) provides trust.

---

## Data

### Regulatory documents

The knowledge graph is built from tax-regulation documents on official tax-bureau websites — **8,331 documents** across three sources (all public, no copyright issue), plus 1,466 interpretations and 3 guidance items:

| source | documents | origin | interpretations |
|---|---|---|---|
| `fgk` (national) | 5,025 | fgk.chinatax.gov.cn policy/regulation library | 1,054 |
| `guangdong` (Guangdong) | 3,239 | guangdong.chinatax.gov.cn local regulations | 180 |
| `shenzhen` (Shenzhen) | 67 | shenzhen.chinatax.gov.cn local regulations (city with independent planning status) | 232 |

Document bodies and hierarchy are stored in MySQL (schema in `code/pipeline/schema.sql`); the graph is stored in Neo4j (`__TAX_*__` nodes). It can be downloaded directly from [`neo4j.dump`](https://huggingface.co/datasets/JeanYe/tax-regulation-knowledge-graph), or rebuilt with the crawlers in `code/pipeline/`.

### Gold question bank (qa_gold)

`data/qa_gold.json` is the full evaluation gold set of **2000 items**, all from public official tax-bureau website content (no copyright issue). It can also be downloaded directly from HuggingFace: [`tax-regulation-qa-gold`](https://huggingface.co/datasets/JeanYe/tax-regulation-qa-gold) (2000 items + field / source / answer-type distribution / citation notes):

| source | count | origin |
|---|---|---|
| `fgk` | 571 | fgk.chinatax.gov.cn regulation library "related policy Q&A" |
| `guangdong` | 1099 | guangdong.chinatax.gov.cn "policy documents > hot Q&A" |
| `shenzhen` | 323 | shenzhen.chinatax.gov.cn "policy documents > hot Q&A" |
| `constructed` | 7 | question rewrites (adding region / pinning time) |

Each item carries `answer_type` (binary/semantic/numeric/list), `region` (national / Guangdong / Shenzhen), `gold_qualified` (1281 passed the quality gate), and `gold_outdated` (110 timeliness-special items used for spatio-temporal guardrail testing). The quality gate and stratified-sampling rules are in [`specs/gold-curation-spec.md`](specs/gold-curation-spec.md).

Data is current as of **2026-11-04** and excludes documents added after that date by the three sources (fgk / guangdong / shenzhen). New documents are ingested through the unified incremental pipeline (the main gate is the `in_graph` flag; see [`specs/tax-kg-incremental-pipeline-spec.md`](specs/tax-kg-incremental-pipeline-spec.md)). **Incremental crawling needs no dedicated script or parameters — just re-run the same crawler** (`crawler.py` / `gd_crawler.py` / `sz_crawler.py`, triggered manually): the `(source, article_id)` unique key gives idempotent upsert + resume that skips already-crawled files; new files land with `in_graph=0`, files whose body (`content_html`) changed are reset to `in_graph=0` to trigger reprocessing, and unchanged files are left untouched. Then:

1. New files land (`in_graph=0`) → `scan_all --only-null` classifies `structure_type` → `llm_run --only-new` splits clauses;
2. **Local→national bridging**: provincial / city-with-independent-planning-status files (Guangdong, Shenzhen) have **no inline hyperlinks** in their bodies (national fgk has 5,004), so `gd_citation_extract.py` / `sz_citation_extract.py` extract 《X》 from the body → exact-title match → synthesize `inline_refs` (Guangdong 3,939, 74% pointing to national). **Without bridging, local files have no citation network and cannot reach the national framework at retrieval time**;
3. `fill_refs --only-null` clause-level backfill → `build_graph --incremental` MERGE by `document_id` (builds CITES edges from `inline_refs`) → `build_embedding --missing` fills vectors → set `in_graph=1`.

**Building from scratch (full one-shot)** differs from incremental in these points:

1. **Full crawl of all three sources, plus a "data cleaning" stage**: `crawler.py` (national) / `gd_crawler.py` (Guangdong) / `sz_crawler.py` (Shenzhen) → `scan_all.py` classify → `llm_run.py` split → data cleaning (`fix_parent_id.py` / `fix_toc.py` / `classify_scope.py` / `resplit_scope.py`) → bridging (`gd/sz_citation_extract.py`) → `fill_refs.py` backfill;
2. **`build_graph.py` rebuilds the whole graph, and structure must precede vectors**: full mode does `DETACH DELETE` to rebuild the graph (single transaction batched `LIMIT 20000` to avoid overflow), which **drops already-written embeddings** — so fix the structure first, then run `build_embedding.py`; incremental mode MERGEs by `document_id` and does not touch existing nodes. The full workflow and pitfalls are in [`specs/tax-kg-construction-spec.md`](specs/tax-kg-construction-spec.md).

---

## Reproduction

Python dependencies are pinned in [`requirements.txt`](requirements.txt) (`pip install -r requirements.txt`, including langgraph / neo4j / ragas / langchain, etc.).

Full reproduction requires the following runtime environments (none are included in this repository):

1. **Neo4j graph database** `tax_regulation`: built from public regulation sources by the `code/pipeline/` construction chain (`build_graph.py` + `build_embedding.py`, bge-m3 vectors). **Alternatively, download the pre-built graph** (≈2GB) [`neo4j.dump`](https://huggingface.co/datasets/JeanYe/tax-regulation-knowledge-graph) and load it with `neo4j-admin database load`, skipping crawling + construction + vectorization. The dump has been cleaned to a **pure tax-regulation-domain subgraph** containing only the six `__TAX_*__` label families (`__TAX_DOCUMENT__`/`__TAX_ITEM__`/`__TAX_INTERPRETATION__`/`__TAX_ATTACHMENT__`/`__TAX_GUIDANCE__`/`__TAX_REGULATION__`), with no unrelated subgraphs.
2. **MySQL database** `tax_regulation`: contains `documents` and other tables; the `qa_gold` table has been exported to `data/qa_gold.json` and can be re-inserted.
3. **DeepSeek API**: the key is read from a local `.datasources.json` or a backend credential file (see `code/mcp/config.py`) and **never enters the repository**.
4. **DataAI Portal runtime (required for full reproduction)**: the two-tier architecture's Harness Agent (outer orchestration / independent verification) runs on top of **DataAI Portal + DeepSeek Harness / OpenClaw backends**. DataAI Portal is currently **not open source**; for partial reproduction, see the open-source [DataAI](https://github.com/icejean/dataai_with_jupyterlab_and_rstudio) and implement the **MCP Cypher execution engine** yourself (the deterministic computation channel that "recomputes to verify GraphRAG retrieval").

Evaluation entry points:

- Two-tier benchmark: `code/pipeline/exceeds_expert_eval.py` (exceeds-expert evaluation; standard in `specs/exceeds-expert-spec.md`)
- ragas four-layer metrics: `code/pipeline/ragas_eval.py` (standard in `specs/ragas-exceeds-gold-spec.md`)
- Trust axis / determinism: `code/pipeline/trust_axis_recompute.py`

---

## Origin

This repository is not a flash of inspiration but the natural fruition of a long line of work:

- *GraphRAG in Practice* and *GraphRAG in Practice II* systematize the principles and practice of GraphRAG into books;
- *Multi-engine Joint State Data Analysis* ([arXiv:2611.00807](https://arxiv.org/abs/2611.00807)) clarifies the "multi-engine × persistent context" mechanism;
- This repository then grounds the Harness Agent's orchestration and independent verification, MCP's on-demand pluggability, and DataAI Portal's integration in the high-precision domain of tax regulation.

Rome was not built in a day. The tax-regulation-domain landing is the result of **long accumulation and natural fruition** of each of the above steps; all evidence — construction, evaluation, two-tier comparison, spatio-temporal guardrail — is public here, reproducible and auditable.

The tide of the times rolls forward; the AI era is a transformation unseen in a century. The world is vast and full of opportunity, room enough for all to show their talents; doing one's own part well is the surest way to go further.

Eagles cleave the sky, fish swim in the shallows, and all creatures vie for freedom in the frosty air — may we all compete with sportsmanship, so that AI empowers every industry faster and better.

---

## License

Code and data are under the [MIT License](LICENSE). The tax-regulation texts and hot Q&A are official public content and carry no copyright issue.

Paper author: Jean Ye ([@icejean](https://github.com/icejean)).
