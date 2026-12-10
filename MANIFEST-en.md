# File Manifest (MANIFEST)

This document groups every file in the repository by directory and explains its purpose, covering the paper, source code (MCP servers + KG pipeline), data, SPECs, and evaluation evidence.

> Each per-question `q{gid}.json` under `results/` is a same-structure per-question artifact; they are explained by "directory-level description + a single-file example" rather than one by one (604 in total).

---

## Root directory

| File | Purpose |
|---|---|
| `README.md` | repository overview: one-sentence thesis, structure, two-tier architecture, data, reproduction, license (Chinese) |
| `README-en.md` | repository overview (English) |
| `MANIFEST.md` | this file manifest (Chinese) |
| `MANIFEST-en.md` | this file manifest (English) |
| `LICENSE` | MIT license |
| `requirements.txt` | graphrag environment dependencies (conda env: graphrag, Python 3.12, incl. langgraph/neo4j/ragas/langchain full stack) |
| `.gitignore` | ignores `__pycache__`/`.ipynb_checkpoints`/`.pytest_cache`/`.docx`/`.env`/`.datasources.json`, etc. |

---

## paper/ — paper and design documents (12)

| File | Purpose |
|---|---|
| `graphrag-paper-draft-v3.md` | **Chinese final draft (3rd draft)** *From Monolithic Optimization to Deterministic Governance* — deterministic governance as main driver + independent verification as trust guarantee |
| `graphrag-paper-draft-v3-en.md` | **English draft** (source for the arXiv LaTeX) |
| `gen_tex.py` | generates `graphrag-paper.tex` from the English draft (title/abstract extraction, citation substitution, pandoc conversion, unicode handling) |
| `graphrag-paper.tex` | arXiv LaTeX source |
| `graphrag-paper.pdf` | compiled arXiv submission PDF (25 pages) |
| `refs.bib` | references (BibTeX, 33 entries) |
| `appendix-question-list-en.md` | translated question list (115 unique questions: pilot 20 + scaled 100, 5 overlapping; question text only) |
| `appendix-question-list-zh-en.md` | Chinese–English question list for proofreading |
| `gen_appendix.py` | generates the two question-list appendices from the benchmark JSON |
| `graphrag-kgadapter-dev-guide.md` | KGAdapter development guide (8-variable-point copy method, one domain = one MCP tool) |
| `graphrag-2026-advances.md` | 2026 GraphRAG advances survey (KAG / LightRAG / LegalGraphRAG, etc.) |
| `graphrag-architecture-one-pager.md` | architecture one-pager |

---

## code/mcp/ — tax-regulation KGAdapter (two-tier MCP servers)

### Core modules

| File | Purpose |
|---|---|
| `config.py` | domain constants (KG_NAME/KG_SCHEMA/KG_NOTES) + Neo4j/DeepSeek connection loading (reads external `.datasources.json`/backend credentials only; keys never enter the repo) |
| `core.py` | shared runtime state: LLM / Embedding / Neo4j / vector tools / Text2Cypher infrastructure |
| `schema.py` | pure functions rendering text + structured schema from `KG_SCHEMA` (schema.json) |
| `cost.py` | pure functions for the cost observation block |
| `graphrag_agent.py` | taxregulation-mcp public entry (facade) |
| `light_tier.py` | the light tier's two vector-retrieval tools (a subset of the heavy tier, SPEC §4.1) |
| `heavy_tier.py` | the heavy tier's GraphRAG Adapter (V3 custom agent + contract + entry) |
| `taxregulation_mcp_server.py` | MCP server entry (registers tools, the six-part contract `answer/in_domain/confidence/retrieval_state/call_trace/cost`) |
| `REGISTER.md` | MCP registration notes |

### switch/ — tier switching (OpenClaw + DeepSeek Harness dual backends)

| File | Purpose |
|---|---|
| `switch_taxregulation_mode.py` | switches light/heavy tier, 5 places at once: OpenClaw (`openclaw.json` MCP registration + `MEMORY.md` prompt), DSH/DeepSeek Harness (`cordis.patch.yml` MCP registration + `AGENTS.md` prompt), shared `tax_regulation_notes.md` |
| `prompts/notes.light.md` / `notes.heavy.md` | the two tiers' shared notes prompt (retrieval experience, the runtime form of the paper's "S anchor") |
| `prompts/memory.light.md` / `memory.heavy.md` | OpenClaw MEMORY prompts for the two tiers |
| `prompts/agents.light.md` / `agents.heavy.md` | DSH (DeepSeek Harness) AGENTS prompts for the two tiers |

### tests/ — tests

| File | Purpose |
|---|---|
| `conftest.py` | pytest fixtures (connection/tier environment) |
| `_mode_guard.py` | tier guard (verifies the current tier before testing) |
| `test_mcp_server.py` | MCP server unit tests |
| `test_derive_contract.py` | six-part contract derivation tests |
| `test_graphrag_agent.py` | agent facade tests |
| `test_light_tier.py` | light-tier vector-retrieval tool tests |
| `test_harness_e2e.py` | heavy-tier e2e (8/8) |
| `test_harness_e2e_light.py` | light-tier e2e (6/6) |
| `test_shenzhen_e2e.py` | Shenzhen (local interpretation / spatio-temporal guardrail) e2e |

---

## code/pipeline/ — KG construction + evaluation pipeline (64 .py + 2 .sh + schema.sql)

### Config & LLM infrastructure

| File | Purpose |
|---|---|
| `config.py` | crawl config: reads MySQL connection from `.datasources.json`, fgk channel codes, crawler politeness parameters |
| `llm_split.py` | LLM splitting: sends regulation text to DeepSeek, splits into chapter/section/article/paragraph/item/attachment/signature nodes |
| `llm_run.py` | LLM splitting + quality check + persistence (for spike iteration and full runs) |
| `llm_check.py` | LLM quality-check of split results (original + split JSON → DeepSeek verifies correctness) |
| `analyze_problems.py` | analyzes quality-check results: problem rate, distribution, high-problem files, problem classification |

### Crawler (national fgk)

| File | Purpose |
|---|---|
| `crawler.py` | national tax-regulation-library crawler: list → body → relations → persistence (fgk.chinatax.gov.cn) |
| `parser.py` | national-site body-page parser (HTML → structured info) |
| `crawl_entities.py` | crawls "interpretation (text)" + "guidance" entities, into the interpretations/guidance tables |
| `crawl_qa.py` | crawls related-Q&A answer bodies, into the `qa_gold` table (gold question bank) |

### Crawler (Guangdong)

| File | Purpose |
|---|---|
| `gd_crawler.py` | Guangdong local tax-regulation crawler: navigation tree → list paging → body + attachments + interpretations → persistence |
| `gd_parser.py` | Guangdong-site body/interpretation-page parser |
| `gd_rdwd_crawler.py` | Guangdong hot-Q&A (rdwd) crawler → split Q&A → into qa_gold (source='guangdong') |
| `gd_citation_extract.py` | Guangdong body citation extraction + parsing → synthesize inline_refs (same structure as national) |

### Crawler (Shenzhen)

| File | Purpose |
|---|---|
| `sz_crawler.py` | Shenzhen local tax-regulation crawler: POST regulation-library list → paging → body + attachments + inline interpretations → persistence |
| `sz_parser.py` | Shenzhen-site body/interpretation-page parser |
| `sz_rdwd_crawler.py` | Shenzhen hot-Q&A crawler → split Q&A → LLM fine-judges suitability → into qa_gold (source='shenzhen') |
| `sz_zcjd_crawler.py` | Shenzhen standalone policy interpretation (zcjd) crawler: enumerate → title-match documents → download only on hit |
| `sz_citation_extract.py` | Shenzhen body citation extraction → synthesize inline_refs (same structure as national/Guangdong) |

### Splitting & structure cleaning

| File | Purpose |
|---|---|
| `clause_parser.py` | P2 document-hierarchy split parser: DOM segmentation first, then paragraph-by-paragraph cleaning |
| `classify_scope.py` | split-scope classification + general-law downgrading |
| `scan_all.py` | P1.5 structure census: scans all documents, classifies structure_type |
| `scan_nolevel.py` | scans level-less documents, produces a "supplementary split" list |
| `reclassify.py` | reclassifies the whole library with the corrected classify_structure, updates structure_type |
| `resplit_529.py` | re-splits documents misclassified by the P1.5 classification bug |
| `resplit_scope.py` | re-splits the 12 tax-adjacent laws that were wrongly downgraded |
| `fix_toc.py` | removes duplicate table-of-contents (TOC) nodes |
| `fix_parent_id.py` | fixes clauses_llm.parent_id: local 0-based index → global id |

### Graph construction & backfill

| File | Purpose |
|---|---|
| `build_graph.py` | tax-regulation KG edge construction: MySQL(tax_regulation) → Neo4j(tax_regulation) |
| `build_embedding.py` | builds vector index for KG nodes (bge-m3 / 1024 dim / COSINE) |
| `fill_refs.py` | inline_refs fine-grained backfill: source_clause_id / target_clause_id + granularity |
| `backfill_seq_no.py` | backfills `seq_no` (in-file sequence number), targeted UPDATE, no graph rebuild, no embedding loss |
| `backfill_node_attrs.py` | writes source/region/level back to Neo4j DOC + INTERPRETATION nodes |
| `backfill_doc_timeliness.py` | backfills document timeliness fields to Neo4j DOC nodes (from MySQL documents table) |
| `backfill_expiry.py` | backfills "expired" documents' effect_level (plan A) |
| `backfill_repeal_refs.py` | backfills "repealed by later documents" effect_level (from inline_refs) |
| `backfill_interp_content.py` | backfills interpretation/guidance body content to Neo4j (cleaned to plain text) |
| `backfill_gd_attachments.py` | re-fetches Guangdong body inline attachments (re-scans content_html to fill attachments) |
| `migrate_split.py` | splits the single associations table into 4 tables (related files/interpretations/guidance/Q&A) |
| `migrate_gd.py` | Guangdong incremental schema migration (adds source/region/level/in_graph + changes unique key) |
| `schema.sql` | full MySQL `tax_regulation` schema |

### Gold curation & sampling

| File | Purpose |
|---|---|
| `qa_gold_quality.py` | evaluates gold quality: LLM judges content form + extracts core regulations → mechanical verification of answerability/timeliness → marks gold_qualified/gold_outdated |
| `classify_qa_type.py` | scans qa_gold, labels answer_type via DeepSeek (binary/semantic/numeric/list) |
| `classify_region.py` | scans Guangdong Q&A, labels region (national / Guangdong / Shenzhen) |
| `sample_stratified.py` | stratified-samples 20 questions from usable gold (source×answer_type×region + local guarantee) |
| `sample_100.py` | stratified-samples 100 questions (20 outdated + 80 normal, each stratified) |

### Evaluation (exceeds-expert / ragas / Bonus / rigor layer)

| File | Purpose |
|---|---|
| `exceeds_expert_eval.py` | complete exceeds-expert evaluation pipeline (two stages: correctness gate + multi-dimensional quality-exceed) |
| `exceeds_expert_preview.py` | preview of new exceeds-expert metrics on the 20-question retained answers |
| `gen_20q_report.py` | generates the tax-domain 20-question two-tier evaluation report md (iterative-revision structure) |
| `ragas_eval.py` | tax-regulation-domain light/heavy answer-quality ragas evaluation (fetches context via DSH e2e) |
| `bonus_metric.py` | formal Bonus metric script (coverage C + richness R) |
| `aspect_critic_eval.py` | rigor-layer synthesis_soundness batch scoring (20 questions × 2 tiers) |
| `reverse_trap_eval.py` | reverse-trap judge (historical question citing latest document) validation on the outdated subset |
| `subset_eval.py` | supplementary scoring of 4 semantic/list questions (q746/q1202/q1222/q1837) |

### spike (metric smoke tests)

| File | Purpose |
|---|---|
| `spike_bonus.py` | Bonus metric smoke test (two questions: q1 ticket refund / q34 threshold) |
| `spike_aspect_critic.py` | rigor-layer synthesis_soundness rubric smoke test (known-groups targeted validation) |
| `spike_timeline_guardrail.py` | spatio-temporal guardrail mechanical-scoring spike |

### Fixes & re-scoring (during evaluation iteration)

| File | Purpose |
|---|---|
| `fix_decompose.py` | fixes gold decompose over-splitting, recomputes C/R |
| `fix_ss.py` | fixes ss (synthesis_soundness) judge misjudgment, re-scores groundedness |
| `fix_ss_web.py` | ss real verification: fetches all links in the answer, injects them into context, re-scores |
| `judge_round3_stage1.py` | round3 full Stage 1 correctness scoring (binary/numeric read CSV, semantic via sc3_) |
| `audit_q1222_sc3.py` | re-scores q1222's three semantic rounds with sc3, establishing judge variance |
| `pass3_judge_3semantic.py` | scores the 3 semantic questions of the 14-question union with sc3_ over the 3 archived rounds |
| `pass3_q45q217.py` | runs 3-round pass@3 + sc3_ scoring on the round3 newly-exposed semantic errors q45/q217 |
| `pass3_orchestrator.sh` | pass@3 multi-round orchestration script |
| `pass3_q909_run.sh` | q909 supplementary 3-round script |

### Trust axis & tests

| File | Purpose |
|---|---|
| `trust_axis_recompute.py` | recomputes the trust-axis 4 metrics (conclusion-flip rate / catch rate / guardrail-trigger rate / outdated-violation rate, 17 questions) |
| `test_delete_pipeline.py` | per-document subgraph deletion + incremental rebuild end-to-end test |

---

## data/ — data (7)

| File | Purpose |
|---|---|
| `qa_gold.json` | **full evaluation gold set, 2000 items** (full MySQL `qa_gold` table export, 19 columns incl. answer_type/region/gold_qualified/gold_outdated annotations). Three sources: fgk 571 + Guangdong 1099 + Shenzhen 323 + constructed 7 |
| `benchmark/sample100.json` | 100-question stratified sampling benchmark (20 outdated + 80 normal) |
| `benchmark/stratified_sample20.json` | 20-question stratified sampling benchmark (exceeds-expert evaluation) |
| `benchmark/determinism29.json` | 29-question determinism evaluation set |
| `benchmark/det10_qids.json` | the 10-question qid subset of the determinism evaluation |
| `resources/tax_regulation_notes.md` | **notes.md (the paper's "S anchor")** — objective rules externalizing domain retrieval experience |
| `resources/tax_regulation_schema.json` | **schema.json (paired resource file with notes.md)** — graph schema definition |

---

## specs/ — specification documents (11)

| File | Purpose |
|---|---|
| `tax-kg-construction-spec.md` | **tax-regulation KG construction spec** (core: unified ITEM label / single vector index / parent_id hierarchy / edge construction) |
| `tax-kg-guangdong-spec.md` | Guangdong local-regulation incorporation spec (3239 documents / 43445 clauses) |
| `tax-kg-shenzhen-spec.md` | Shenzhen local-regulation incorporation spec (city with independent planning status) |
| `tax-kg-incremental-pipeline-spec.md` | incremental pipeline spec (per-document subgraph deletion + rebuild; guardrail = refuse to delete if cited) |
| `taxregulation-mcp-spec.md` | **two-tier MCP contract spec** (six-part contract + two-tier wire contract §4.1) |
| `exceeds-expert-spec.md` | **exceeds-expert evaluation standard** (two-stage framework + 4 quantifiable dimensions + 4 determinism-axis metrics) |
| `ragas-exceeds-gold-spec.md` | ragas exceeds-gold four-layer metrics spec (mechanical / conclusion / semantic / rigor) |
| `ragas-eval-spec.md` | ragas evaluation metrics spec (Chinese adaptation / question-type routing / context scope) |
| `bonus-metric-spec.md` | Bonus metric (coverage C + richness R) spec |
| `gold-curation-spec.md` | gold curation spec (three-source collection / three hard gates / timeliness special / stratified sampling) |
| `P2-clause-splitting-spec.md` | P2 document-hierarchy splitting spec (LLM nested-JSON splitting) |

---

## results/ — evaluation evidence

### Top-level reports & summaries

| File | Purpose |
|---|---|
| `20q-eval-report.md` | 20-question two-tier evaluation report (iterative revision; body §1–6 + per-question appendix) |
| `100q-light-heavy-answers.md` | 100-question full set: question + gold + light/heavy answers + per-question 7-metric score table (Zhihu attachment) |
| `trust-axis-17q-results.md` | trust-axis 17-question composition + per-round correct + 4 metrics + two corrections |
| `trust-axis-pass3-17q.md` | trust-axis 17-question pass@3 (flip / catch / trigger / violation, Zhihu attachment) |
| `exceeds_expert_eval_out.json` | exceeds-expert evaluation 20-question final results (four dimensions + traceability) |
| `bonus_metric_out_fixed.json` | Bonus metric (C/R) final results |
| `synthesis_soundness_fixed.csv` | rigor-layer ss scoring final results |
| `trust_axis_17q_out.json` | trust-axis 17-question raw scoring output |

### Per-question raw results (one directory per group, one `q{gid}.json` per question)

| Directory | Content |
|---|---|
| `round1/` | **100-question benchmark** + 9 `gold_outdated` timeliness start set (each question: question/gold/light answer/heavy answer/scoring fields) + `ragas_scores_round1.csv` summary |
| `round2/` | **100-question benchmark** + 41 supplementary (28 `gold_outdated` timeliness expansion + 6 local-interpretation + 7 `constructed` rewrites) + `exceeds_expert_eval_out_round12.json` summary |
| `round3/` | **100-question benchmark** + 41 supplementary (same composition as round2; **paper's cited numbers: light 95% / heavy 96%**) + `ragas_scores.csv` summary |
| `ragas_eval_out/` | per-question ragas artifacts + 3 summary CSVs (`ragas_scores_100q.csv` / `ragas_scores_20q_full.csv` / `ragas_scores.csv`) |
| `pass3_round1/2/3/` | trust-axis 14-question union × 3-round pass@3 (flip-rate / catch-rate evidence) |
| `pass3_q45q217_r1/2/3/` | round3 newly-exposed semantic errors q45/q217 supplementary 3 rounds |
| `pass3_q909_r1/2/3/` | missed question q909 supplementary 3 rounds (list question, answers stably) |

> Relationship between per-question `q{gid}.json` and top-level summaries: the raw JSONs are scoring intermediate products (regenerable by re-running), while `ragas_scores*.csv` and the top-level `.md`/`_out.json` are the aggregated evidence. The accuracy / exceeds-expert rate / trust-axis metrics cited in paper §5 are all aggregated from these per-question JSONs.

---

## chats/ — real DataAI Portal conversation logs and runtime screenshots

Real conversation exports (HTML) + runtime screenshots (PNG) of tax_regulation knowledge-graph Q&A in DataAI Portal, showing the two-tier adapters running and their side-by-side comparison with the official "粤税宝-智能咨询" (Yue Shui Bao intelligent consulting).

### Conversation logs (HTML, 4)

| File | Purpose |
|---|---|
| `chat-0846c698.html` | earliest tax-domain MCP tool availability verification + VAT rate-bracket Q&A (national scope) |
| `chat-414d8ffd.html` | railway e-ticket refund-fee input-credit Q&A (with document_id/clause_id traceability) |
| `chat-9785cd49.html` | schema/notes usage notes + resource-comprehensive-utilization VAT refund-upon-collection (parallel query) |
| `chat-b7c890dc.html` | Shenzhen land VAT prepayment rate (local scope / spatio-temporal guardrail) |

### Runtime screenshots (PNG, 11)

| File | Purpose |
|---|---|
| `tax_regulation-1.PNG`, `-2.PNG`, `-3.PNG`, `-4.PNG`, `-6.PNG`, `-11.PNG` | DataAI Portal conversation screenshots (6) |
| `tax_regulation-5.PNG`, `-7.PNG`, `-8.PNG` | official "粤税宝-智能咨询" conversation screenshots (3, same-question comparison) |
| `tax_regulation-9.PNG`, `-10.PNG` | Neo4j Browser KG Schema screenshots (2) |
