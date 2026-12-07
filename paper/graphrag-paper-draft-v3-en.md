# From Monolithic Optimization to Deterministic Governance: The Main Driver and Trust Guarantee for Stably Exceeding Experts in Agentic GraphRAG

> Status: **draft v0.3 (rewrite, third version)** | Date: 2026-12-04
> Code repository: [icejean/agentic-graphrag](https://github.com/icejean/agentic-graphrag)
> Basis: empirical [`20q-eval-report.md`](../dataai-test/data/tax_documents/20q-eval-report.md), `exceeds_expert_eval_out.json` | evaluation standard [`exceeds-expert-spec.md`](../dataai-test/data/tax_documents/exceeds-expert-spec.md)
> The previous version (v0.2, centered on "heavy-tier independent verification") is archived: `graphrag-paper-draft-v2.md`
> **This draft differs from v0.2 in its main line**: v0.2 took "the checks-and-balances of generator/verifier separation" as its narrative core; this draft, following the empirical results, takes "**deterministic governance (notes.md) is the main driver of quality**" as its core, and repositions independent verification (heavy tier) as the "**trust guarantee**" (auditable, deliverable, accountable).
> Note: the evaluation-methodology literature in §2 (NMISS/DeCE/CLEVER, etc.) comes from a 12-01 search; each title/venue/year must be checked one by one before formal submission.
> **Data backfilled (12-04)**: full 100-question re-run (round3) accuracy light 95% / heavy 96% (a 1-point difference, non-significant at n=100); trust-axis metrics (flip rate / catch rate / guardrail violations) in §4.5.

---

## Terminology (writing convention, to prevent drift)

| 中文 | English | Note |
|---|---|---|
| 单体优化 | monolithic optimization | |
| 制衡 | checks-and-balances | generator/verifier separation (i.e., the heavy tier's "external verification", see §3.1) |
| 独立验证 | independent verification | the heavy tier's architectural guarantee; repositioned in this draft from "catching errors" to "trust" |
| 自证 | self-verification | light tier: the orchestrator agent generates and verifies by itself |
| 外证 | external verification | heavy tier: the generator agent generates, the orchestrator agent independently verifies |
| 确定性治理 | deterministic governance | externalizing domain retrieval experience into objective rules in notes.md; this draft's **main driver** of quality |
| 治理确定性 | governance determinism | one source of determinism (process side) |
| 验证确定性 | verification determinism | one source of determinism (output side) |
| 语义编程 | semantic programming | writing programs in natural language; the LLM is a stochastic interpreter; four layers: prompt engineering / context engineering / RAG / notes |
| 超参调优 | hyperparameter tuning | the counterpart of ML hyperparameter tuning in Agentic GraphRAG, embodied by notes.md |
| M+S | Multi-run + Single-shot | the operating mechanism shared by the two papers (continuing arXiv:2611.00807): M = multi-run autonomous iteration, S = one-shot injection. Anchors here: notes.md = S (objectively-injected objective rules), Harness Agent autonomous iterative verification = M (multi-run autonomous checking) |
| 主 Agent | orchestrator agent | = Harness Agent (outer orchestration; in the light tier also generates, in the heavy tier verifies) |
| 辅 Agent | generator agent | = LangGraph Agent (the GraphRAG adapter; in the heavy tier generates, absent in the light tier) |
| notes.md | notes.md (kept as-is) | accumulated domain retrieval experience, a paired resource file (produced alongside the Schema) |
| 轻档 | light tier | single agent, self-generation + self-verification |
| 重档 | heavy tier | LangGraph generation + Harness independent verification |
| 超专家 / 超 gold | exceeds-expert | stably exceeding a business-expert baseline (gold = Q&A published on official sites and reviewed/confirmed by business experts) |
| 两阶段框架 | two-stage framework | Stage 1 correctness gate + Stage 2 multi-dimensional quality exceedance |
| 丰富度 | richness (R) | \|deduplicated S_a\| / \|S_g\| |
| 覆盖度 | coverage (C) | number of gold core statements covered / \|S_g\| |
| 溯源 | traceability | recall of the regulation document numbers cited by the answer |
| 溯源查验 | traceability verification | re-running queries with a deterministic engine to verify answer provenance (a capability of independent verification, distinct from the "traceability" metric) |
| 时空护栏 | spatio-temporal guardrail | the region/level/source + effect_level attributes of documents |
| 踩坑 | guardrail violation | citing a repealed document as currently-effective, or citing a current document for a historical question |
| 信任保证 | trust guarantee | the repositioning of independent verification: auditable, deliverable, accountable |

---

## Abstract

The non-determinism of large language models (LLMs) is the fundamental obstacle to deploying them in high-precision domains such as finance, law, medicine, and education. No sampling parameter can remove this non-determinism from inside a monolithic model. What these domains need is not a "probably correct" answer but a deterministic one that is deliverable, auditable, and accountable.

This paper quantifies "stably exceeding experts" on a tax-regulation knowledge graph using a two-stage evaluation framework. Two tiers are compared: a light tier with a single agent, and a heavy tier that separates generation from verification. On difficult tax-domain Q&A they reach 95% and 96% accuracy respectively, which is SOTA-level. The key question is where this accuracy comes from and what is still missing beyond it. Two findings answer this question. First, **deterministic governance is the main driver of quality**. Domain retrieval experience is externalized into objective rules in notes.md, which is an empirical demonstration of hyperparameter tuning in semantic programming, and it stably lifts the Pilot conclusion-layer accuracy from 90.9%, with run-to-run non-determinism, to 100%. Second, **independent verification is a backstop for determinism and a trust guarantee, not "more accuracy"**. Once the baseline is raised, the heavy tier no longer changes accuracy by a significant margin, but it delivers answers that have been independently verified, which is the source of confidence and trust in high-precision domains.

This paper complements the published *Multi-engine Joint State Data Analysis*. The earlier paper precisely computes structured data, while this paper precisely retrieves and applies business knowledge. It also lets a deterministic computation engine verify a probabilistic retrieval engine in reverse, because Cypher recomputation automatically checks GraphRAG's retrieval and answers. The two papers share the same M+S operating mechanism, and they meet in the super-context of DataAI Portal to clear the twin bottlenecks of AI deployment in high-precision domains.

---

## 1. Introduction

### 1.1 Non-determinism is an intrinsic property, not a tunable parameter

A large language model (LLM) is probabilistic, so its output is inherently non-deterministic. MoE routing, batching, and long chains of thought (CoT) all amplify this randomness. Even with `temperature=0`, the same prompt run twice will not produce identical text. Sampling parameters such as `reasoning_effort` do not help either, because the non-determinism lives in the inference infrastructure, not in the sampling layer.

This is acceptable for applications that only need to be probably correct: chat, creative writing, and general knowledge. It is not acceptable for high-precision domains such as finance, law, medicine, and education. Those domains do not want "probably correct". They want determinism.

### 1.2 The two legs of high-precision deployment: precise computation and precise retrieval

Deploying AI in a high-precision domain requires two different kinds of precision.

The first is **precise computation over structured data**: deterministic queries and statistics over hundreds of millions of rows and over graph structures. This is the domain of computational determinism.

The second is **precise retrieval and application of business knowledge**: regulations, procedures, processes, and interpretation standards. This knowledge is unstructured. It changes over time and across regions, and it carries hierarchy and citation relations. This is the domain of retrieval determinism.

The author's earlier paper, *Multi-engine Joint State Data Analysis* (arXiv:2611.00807), solved the first problem. This paper solves the second: how to retrieve and apply large-scale business knowledge precisely inside an AI context. The two papers share the same M+S operating mechanism, and they meet in the super-context of DataAI Portal.

### 1.3 Monolithic optimization hits a ceiling, and it has a self-verification blind spot

GraphRAG is the mainstream attempt to make LLM question answering more deterministic. Recent variants all move in the same direction. KAG uses ontology constraints and logical reasoning to improve multi-hop ability. LightRAG uses a two-layer index to lower the cost of building the graph. Both try to make the GraphRAG monolith more accurate and faster.

This path hits two ceilings.

The first is **diminishing returns**. However accurate the monolith becomes, its generation stage is still non-deterministic and error-prone. That stage translates natural language into Cypher and synthesizes an answer from the retrieved material.

The second, more subtle one is the **self-verification blind spot**. GraphRAG's internal checks, such as Cypher syntax validation and retrieval-relevance judgment, share the same understanding of the graph schema with the generation stage. Passing those checks therefore does not mean the result is correct. The most common failure is **semantic retrieval ambiguity**. Vector retrieval is essentially top-K semantic similarity, and semantic similarity is not the same as correct scope. Ask "what is Shenzhen's land appreciation tax (LAT) pre-levy rate?" on the tax graph, and pure vector retrieval returns the same-named announcements of Yangjiang, Yunfu, and Zhaoqing. "Shenzhen" is treated as a single token, too weak to outweigh near-identical content from other cities. The Shenzhen document never enters the top-K. This kind of error passes every check that GraphRAG runs on itself.

### 1.4 The claim: deterministic governance drives quality, independent verification guarantees trust

Harness Agents such as OpenClaw and DSH are outer agent runtimes. They flip the LLM from "a kernel invoked by the retrieval framework" into "the outer layer that calls tools". This reversal opens up a capability that has not been fully used: **the Harness Agent can act as an independent verifier of GraphRAG**.

This paper uses two terms. The **orchestrator agent** is the Harness Agent: the outer orchestrator, present in both tiers. The **generator agent** is the LangGraph Agent, the GraphRAG adapter, present only in the heavy tier, where it generates. In the light tier, the orchestrator agent generates and verifies on its own. In the heavy tier, the generator agent generates and the orchestrator agent verifies independently.

The paper then makes two claims about where determinism comes from.

**Deterministic governance (governance determinism) is the main driver of quality.** Retrieval experience in a specific knowledge domain is moved from the LLM's implicit internal judgment on each call, into objective rules in notes.md that can be accumulated and governed. It fixes the error of "experience relying on implicit judgment", an error that happens before the answer is produced, so no mechanism that verifies an existing answer can catch it.

**Independent verification (verification determinism) is the guarantee of trust.** The generator agent produces an answer, and the orchestrator agent verifies it independently by re-running the query, deduplicating, and scanning the text. Once governance lifts the baseline to 95%–96%, verification no longer changes accuracy by a statistically significant margin. Its value is not "more accuracy". Its value is that it upgrades the answer from "correct" to "correct and independently verified". That upgrade is the structural precondition for an answer that is auditable, deliverable, and accountable.

The two sources are related as primary and secondary. Governance decides where the ceiling of quality is; verification decides whether that ceiling can be delivered responsibly. Without governance, even strict verification can only confirm an answer that is consistently wrong. With governance in place, verification retreats from catching errors to endorsing correctness.

These two sources are where the M+S operating mechanism from the earlier paper lands in the knowledge-retrieval domain. M is multi-run autonomous iteration; S is one-shot injection. Deterministic governance, embodied in notes.md, is the anchor of S: domain experience is externalized into objective rules, injected once, and treated as a deterministic premise. Independent verification is the anchor of M: the Harness Agent re-checks on its own by re-running queries, deduplicating, and scanning the text. The earlier paper used this mechanism to compute structured data precisely. This paper uses it to retrieve and apply business knowledge precisely.

### 1.5 Contributions

On the engineering side, the system has three components, described in §3.

1. The **two-tier architecture**: a light tier where the orchestrator agent generates and verifies on its own, and a heavy tier where the generator agent generates and the orchestrator agent verifies independently.
2. The **six-part contract**: the MCP adapter returns a structured, traceable contract made of answer, in_domain, confidence, retrieval_state, call_trace, and cost.
3. **notes.md deterministic governance**: domain retrieval experience externalized into objective rules.

The one-sentence novelty is **to let a deterministic computation engine verify a probabilistic retrieval engine in reverse**. The increment is not "a more accurate monolith". It is closed-loop integration, plus governance as the main driver, plus verification as the trust guarantee. Precise computation and precise retrieval are joined in the same context. notes.md deterministic governance drives quality; it is an empirical demonstration of hyperparameter tuning in semantic programming. Heavy-tier independent verification guarantees trust; Cypher deterministically recomputes and checks GraphRAG's retrieval. The result is auditable, deliverable, and accountable.

On the academic side, there are three contributions at three levels: theory, method, and result.

1. A **primary-secondary dichotomy of determinism sources** (theory). Deterministic governance sits on the process side and is the main driver; independent verification sits on the output side and is the trust guarantee. They are not two parallel, orthogonal sources. One does quality; the other does trust (§3.2, §3.3).
2. An **empirical demonstration of deterministic governance** (method). Externalizing domain experience into notes.md is lifted from a prompt-engineering trick into an interface for semantic programming and hyperparameter tuning, backed by the closed-loop evidence of "guardrail violation → externalization → re-run" (§3.2, §5.4).
3. An **empirical demonstration of exceeding experts** (result). On difficult tax-domain hot Q&A, the two tiers reach 95% and 96% accuracy (SOTA-level), a 1-point gap that is not significant. Every answer is traceable down to clause_id and document number. This supports the strong claim of stably exceeding experts (§5).

---


## 2. Related Work

### 2.1 Six related research lines

| Line | Representatives | Level | Relation to this paper |
|---|---|---|---|
| GraphRAG monolithic optimization | KAG, LightRAG | making GraphRAG itself more accurate/faster | orthogonal: this paper does no monolithic optimization, but "governance + verification" |
| GraphRAG integrated with a Harness (division of labor) | Agentic GraphRAG Kit, Memgraph MCP, Neo4j ADK | GraphRAG as the retrieval tool, Harness orchestrating | only "division of labor", no "verification" |
| Multi-agent verification (checks-and-balances) | MACV, VERITAS, MARCO, Agentic Graph-RAG, CLAIR-Fin | dedicated verification agents + preset procedures + fact-level checking | closest, but the verifier / object / independence differ (§2.2) |
| Verification determinism (theory) | Deterministic by Default, Verification as Architectural Layer, Grounded Scaling | deterministic code does the verification, the model only proposes | most overlap (§2.2-①, §2.2-④) |
| LLM answer evaluation | RAGAS, DeCE, NMISS, LLM-as-judge | reference-based metrics measuring "alignment with the reference" | this paper shows they systematically fail on "beyond-reference" answers, and offers a two-stage + mechanical-dimension solution (§4) |
| Exceeds-expert baseline evaluation | EASL, CLEVER, HealthBench, LegalBench | evaluating LLMs against human-expert baselines (MCQ accuracy / expert blind review / rubric) | all are "alignment with experts" evaluations; none quantifies multi-dimensional "beyond-gold" quality, and none has a spatio-temporal guardrail risk dimension |

### 2.2 Four distinctions from the closest work

**Distinction 1: "verification determinism" versus "decision-determinism".** *Deterministic by Default* (2026) proposes "decision-determinism". Behavior written into a prompt is a property of the model, and it is lost when the backbone changes. Behavior written into code is a property of the system, and it is transmitted by construction. This paper agrees that determinism should not be parasitic on generation, but it differs on the vehicle of verification. The mainstream view uses deterministic code to verify, with the model only proposing. This paper instead lets a general Harness Agent verify through autonomous iteration.

**Distinction 2: "self/external verification" versus "independence is the active ingredient".** *Where Does Agent Reliability Come From* (2026) concludes that a verifier using the same model is nearly useless, so independence must come from switching models. This paper's empirical results point the other way. Different systems built on the same model, with different roles, contexts, and tool isolation, can form effective checks and balances. The contradiction comes from different definitions of "independence". This paper means independence of systems, not of models.

**Distinction 3: "multi-agent verification" versus MACV/VERITAS.** Those works build dedicated fact-checking, validator, and critic agents that run preset procedures for fact-level checking. This paper's verifier is not a dedicated verification agent but a general Harness, and verification emerges from its autonomous iteration rather than from a preset function.

**Distinction 4: "governance determinism" versus "decision-determinism".** *Deterministic by Default* holds that behavior written in a prompt is a model property, while behavior written in code is a system property. Its sibling work uses a deterministic ensemble to judge ALLOW, DENY, or ABSTAIN, with the LLM doing only blocking-only veto. This paper's deterministic governance sits between the two. It externalizes domain retrieval experience from LLM self-assessment into objective rules in notes.md, but still has the LLM honor the prompt and execute. This is cheaper and more general than a code gate, and more deterministic than self-assessment. It is the third notch on the spectrum of self-assessment, objective rules, and code gate, developed in §3.2.

---

## 3. Method: Deterministic Governance as Main Driver, Independent Verification as Trust Guarantee

### 3.1 The two-tier architecture: self-verification and external verification

GraphRAG integrates with the Harness in two tiers, depending on how completely the retrieval strategy is encapsulated. Both tiers share one contract but implement it differently.

**The light tier is a vector-retrieval tool.** It wraps only `embedding → retrieval → combination rules`, and returns material: the clause and sub-clause text, provenance information, and similarity scores. The Harness calls it directly and synthesizes the answer itself. This is a single agent doing self-generation and self-verification.

**The heavy tier is a GraphRAG adapter.** It wraps the full pipeline — decompose, route, retrieve, verify, synthesize — and returns an answer plus the six-part contract. The Harness delegates to it and then verifies independently. Here a generator agent (LangGraph) produces the answer, and the orchestrator agent (Harness) verifies it.

The only difference between the two tiers is whether a generator agent is introduced. The light tier has none, so it can only self-verify. The heavy tier introduces one, so it can verify externally. This difference has a structural consequence. In the heavy tier, the answer is an external object produced by the adapter, so the Harness can verify it from the outside. In the light tier, the Harness synthesizes the answer itself, there is no second pair of eyes, and verification collapses into self-verification.

The paper wants to stress the real empirical weight of this difference. The two tiers share the same model, the same vector retrieval, and the same knowledge graph. Their quality parity is an experimental control that isolates the verification-architecture variable; it is not a gap to fill. What the heavy tier's extra tokens and time buy is not better synthesis, but an answer object that can be independently verified. That object does not change accuracy much, but it changes the nature of the answer (§3.3).

### 3.2 Deterministic governance (governance determinism): the main driver of quality

Deterministic governance is the empirical main line of this paper and the answer to "why is it this accurate". The failure mode it targets is not "the answer is wrong", but "domain experience relies on implicit judgment".

> A domain has retrieval experience: which questions need to check regulatory succession, how terms should be anchored, when a local interpretation takes priority, whether a summary may rewrite the original text, and whether relative time words must be anchored first. When this experience stays inside the LLM's internal judgment, it drifts from call to call, and a confident but wrong model can turn it against itself. This kind of error happens before the answer is produced, so independent verification cannot fix it. Verification checks the answer that exists; it cannot check whether the retrieval should have happened, or by what rules.

Governance externalizes this experience into objective rules written in notes.md. The rules become the deterministic premise for every orchestrator-agent call. The tax-domain notes.md covers the whole retrieval-and-answering process:

1. **Succession citation boundary** (§VII.1). When a new regulation cites an old one, the citation carries over only the old regulation's "other matters", not its core restrictions. For eligibility, re-registration, reduction, and preferential-treatment questions, check three things: whether the new window is open, what the citation scope is, and whether the old restriction is restated or relaxed.
2. **Term anchoring** (§VII.2). "Tax-inclusive" and "tax-exclusive", "full amount" and "net amount" are context-dependent. Clarify which tax "tax" refers to before concluding.
3. **Summarization must not change the interpretation** (§VII.3). Summarizing may enrich the answer, but must not rewrite the precise interpretation of the original text.
4. **Local interpretation priority** (§VII.4). When the question implies a place or a pooling area, first identify the region, then find that place's specific interpretation. When the question names no region, do not guess.
5. **Relative time anchoring** (§VII.5). When the question uses relative time words such as "now", "this year", or "newly issued" and asks about a time-varying rule, first anchor the absolute time. Without an anchor, make the spatio-temporal boundary explicit.
6. **Web-search trigger conditions** (§V.3). Four classes — new-versus-old conflict, local current interpretation, succession-exception repeal, and official Q&A — always search the official interpretation first. The criterion is whether the in-graph text can answer the question directly, not whether the model can answer it.
7. **Answer output specification** (§VI). First be logically complete (conclusion, basis, key premises, covering exceptions, boundaries, and timeliness) and rigorous (every conclusion carries a source, distinguishing current from repealed). Then be concise (remove redundancy, quote only key sentences, let web search add only decisive facts). Keep the answer to about 2000 characters where possible.

> Note: the cross-references §V / §VI / §VII above (and throughout the paper) point to the internal sections of the tax-domain `notes.md` — the objective governance rules — rather than to sections of this paper.

Once experience is externalized into objective rules, it no longer drifts from one inference to the next. It becomes accumulable, reusable, and auditable. This is the source of governance determinism.

From the standpoint of machine-learning methodology, notes.md is the counterpart of hyperparameter tuning in Agentic GraphRAG. In supervised learning, capability comes from training, which fits the weights; generalization comes from tuning hyperparameters on a validation set; and final evaluation happens on a held-out test set. In Agentic GraphRAG, capability comes from building the knowledge graph, which learns graph structure and embeddings from regulatory corpora; generalization comes from notes.md, which externalizes domain retrieval experience into objective rules; and evaluation happens on freshly-sampled gold Q&A. The three-way separation of training, validation, and test arises naturally: the regulatory corpora are not the 20-question pilot, and the pilot is not the 100-question sample. This mapping holds at four points, and each suits high-precision domains better than weight tuning:

1. **Auditable.** notes.md is plain-text rules; weights are a black box.
2. **Versionable and rollback-able.** Git manages notes.md; weights are hard to roll back.
3. **Accumulative without forgetting.** A violation adds a rule incrementally without overwriting old ones; weight fine-tuning suffers catastrophic forgetting.
4. **Deterministic triggering.** Objective rules trigger, not stochastic model reasoning.

The paper therefore lifts deterministic governance from a prompt-engineering trick into a tuning interface with theoretical grounding. "Tuning" an Agentic GraphRAG is not tuning model weights; it is externalizing domain experience into objective notes.md rules that are auditable, versionable, and continuously accumulable in use. Its substance is hyperparameter tuning. The "violation → externalization → re-run" loop in §5.4 is how this tuning interface runs in the tax domain.

An honest boundary on positioning: the notes.md rules are objective classifications and objective constraints, but they are still written in the prompt and executed by the LLM honoring that prompt. They are not code-level gates. By the transfer law of *Deterministic by Default*, they remain model properties and do not satisfy by-construction determinism. The paper places them as the middle notch on the spectrum of self-assessment, objective rules, and code gate: more deterministic than self-assessment, and cheaper and more general than a code gate.

### 3.3 Independent verification (verification determinism): from "catching errors" to "trust"

Independent verification is unique to the heavy tier. The orchestrator agent cannot see the generator agent's reasoning, only its output. It verifies with its own tools, chiefly the Cypher execution engine. Because the two blind spots do not overlap, the orchestrator catches errors that self-verification cannot: semantic retrieval ambiguity, multi-hop paths, hierarchical semantics, and Cypher generation.

This verification delivers two capabilities that mainstream fact-checking routes cannot. The first is AI-automated traceability verification. Instead of another LLM reading the answer and judging correctness, which is non-deterministic and cannot re-run the query, a deterministic Cypher engine re-runs the query and compares results. The second is supplementary correction. When a deviation is found, the system does not just flag the answer as suspicious; it re-executes with a corrected query and produces the correct answer, closing the catch-then-correct loop.

The paper gives this mechanism an honest correction based on the evidence. Once deterministic governance lifts the baseline to 95%–96%, the light tier rarely errs, and heavy-tier verification no longer changes accuracy by a statistically significant margin. The errors it catches are as sparse as a few neutrinos. This is not evidence that it is useless; it is a shift in its value.

- **From "more accurate" to "deliverable".** With a 1-point non-significant gap, the heavy tier does not sell an accuracy premium. It sells an independently-verified answer. In a high-precision domain, whether an answer can be delivered depends not only on whether it is correct, but on whether it has passed a verification whose blind spots do not overlap. That verification is the structural precondition for an answer that is auditable, deliverable, and accountable.
- **The backstop truly exists, but the raised baseline suspends it into a standing guarantee.** The pre-fix q55 shows this. Before notes.md gained the relative-time-anchoring rule, the light tier over-extrapolated "2023 Announcement No.1 has been repealed" on the question "can the prepaid tax be refunded when quarterly sales at the prepayment location do not exceed 300,000?", and answered "cannot be refunded", wrongly thinking the 2026 rules replaced refund with offset-carryforward. The heavy tier's verification recognized that offset-carryforward is a mechanism and refund is a conclusion, and backstopped the error. Once governance went live, the rule was externalized, the light tier stopped drifting, and the heavy tier's backstop opportunity disappeared. But the case proves the backstop is real; it has simply retreated into a last line of defense for when governance fails.
- **The architectural guarantee matters only when governance fails.** Governance rules age, under-cover, and lag behind policy. Independent verification does not depend on whether the rules are remembered correctly. It depends on the structural fact that the two systems' blind spots do not overlap. When governance fails, the heavy tier can still turn a consistently wrong answer back into a verifiable one.

In one sentence: deterministic governance decides the quality ceiling, and independent verification decides whether that ceiling can be responsibly delivered. The first value is explicit and quantifiable (§5.4). The second is implicit and qualitative: it does not change the score, but it changes where the confidence in the answer comes from.

### 3.4 The six-part contract: traceability is the precondition for measuring "exceeds-expert"

The two tiers share a structured contract: `answer` (with provenance), `in_domain`, `confidence`, `retrieval_state`, `call_trace`, and `cost`. The first five give the Harness its handles for verification, and they are the precondition for the §4 evaluation framework to work at all. The traceability dimension of "exceeds-expert" requires answers to carry per-clause `clause_id` and document numbers, and the soundness dimension requires answers to label their sources as knowledge graph, web search, or attachment. Without the contract, "beyond-gold" cannot be measured.

---

## 4. Evaluation Methodology: Quantifying "Stably Exceeding Experts"

This paper operationalizes "exceeds-expert" as "exceeds-gold". The expert baseline is the gold reference answer, and every gold answer is a Q&A published on an official site and reviewed and confirmed by business experts. "Exceeding the expert" therefore means that the AI answer stably exceeds this baseline on correctness (Stage 1) and on multi-dimensional quality (Stage 2).

### 4.1 The systematic failure of reference-based metrics

A single reference-based metric cannot measure "exceeds-gold". RAGAS's `answer_correctness` and `faithfulness` essentially align the answer with the reference sentence by sentence, so the more the answer exceeds the reference, the lower the score. This paper observes the failure in concrete form. `answer_correctness` blows up the token count on long answers. `faithfulness` scores 0.3 to 0.66 on correct answers. `answer_similarity` is anti-correlated with quality: it is only 0.82 when R is 31, while a mediocre answer that restates gold verbatim scores near 1.0. The failure itself is not new; NMISS and DeCE already mitigate it. This paper's contribution is to turn "measuring exceedance" from a patch into a structure. Stage 1 correctness and Stage 2 quality are separated, and quality exceedance is measured with mechanical metrics (C, R, traceability) rather than LLM scoring.

### 4.2 The two-stage framework

- **Stage 1, the correctness gate**, judges each question as 0/1, "is the answer correct", routed to a judge chosen by question type (answer_type). It produces accuracy.
- **Stage 2, multi-dimensional quality exceedance**, compares the answer against gold dimension by dimension, only on questions that Stage 1 judged correct. It produces per-dimension exceedance rates.

Question types are divided by conclusion form into four classes. `binary` questions are yes/no or can/cannot judgments. `numeric` questions ask for specific values such as tax rates, amounts, or thresholds. `semantic` questions ask for a semantic explanation of rule applicability and conditions. `list` questions ask for an enumeration. The four classes need different correctness criteria: binary checks whether the conclusion agrees, numeric checks whether the asked number is exact, semantic checks whether the core judgment direction agrees, and list checks whether the list agrees, reusing C plus ss. Stage 1 routes each question to the matching judge.

The two stages must be separated. An early attempt merged correctness and richness into one Bonus index, and it exploded in the scale pitfall. |S_g| is often just 2 to 3 brief statements, while |S_a| can reach 38 to 62, so the ratio spikes to 17 to 31 times and becomes incomparable across questions. More fundamentally, "correct or not" and "good or not" are two different scientific questions. Merging them into one number loses interpretability. Quality exceedance only means anything on questions already judged correct.

### 4.3 Four quantifiable dimensions and a risk metric

| Dimension | Meaning | Metric | Type | Exceedance criterion |
|---|---|---|---|---|
| Soundness | detailed accuracy, no fabrication | `synthesis_soundness` (ss) | judge | exceedance rate >90% |
| Coverage | proportion of gold core conclusions covered | `C = covered gold statements / \|S_g\|` | mechanical | ≥0.9 |
| Richness | richer, more details | `R = \|deduplicated S_a\| / \|S_g\|` | mechanical | >1 |
| Traceability | no gold regulation document number missed | document-number recall (0/1) | mechanical | =1 |

**The meaning and tension of C and R.** C measures the proportion of gold core conclusions the answer covers; it is not the completeness of the answer. R measures how much more the answer says than gold. The two are naturally in tension: the more supplementary detail an answer adds, the more its proportion covering gold's original points may drop. This is the root of why "exceeds-gold" looks richer, more rigorous, and more traceable, but not necessarily broader in coverage.

**Why traceability is not a one-strike veto.** ss treats fabrication as an error and vetoes it outright. Traceability checks whether any gold document number was missed, and a miss may simply mean the answer cited the root document. For example, q1225 cites the national root document number rather than the Guangdong local detail. This is a quality-check record that post-hoc inspection can reverse, not a correctness gate.

**Traceability is changed to mechanical document-number recall.** Extract the gold regulation document numbers, normalize them, and check whether the answer missed any. Two cases pass without checking: gold has no document number, or gold's core regulation is already repealed or expired (`gold_outdated=1`). In the second case, gold itself is outdated and notes.md requires searching the latest version, so the answer citing the current document is what governance demands; checking whether it missed an outdated number would always flag a miss and is meaningless. A judge will hallucinate document numbers that do not exist in gold, whereas mechanical matching is exact and hallucination-free. This "mechanical over judge" choice has 2026 literature backing it. LLM judges have citation-attribution recall as low as 16–41% (CiteGuard, VERICITE). They can be flipped by authoritative phrasing and fabricated citations (*Persuading the Judge*). Multi-LLM consensus converges on the same fabrication (*Convergent Hallucination*). Legal citation hallucination even has a claim-level benchmark (*When Citations Mislead*). Document numbers are mechanically verifiable deterministic attributes, so they should never be delegated to an LLM judge.

**Why traceability only tests recall.** The precision of the answer's own citations — whether each citation truly exists and truly supports the conclusion — has no separate metric. Self-verification and independent verification already guarantee it structurally. A fabricated `clause_id` or document number is caught when the Harness's Cypher re-run finds no such clause. A distorted real clause is caught by soundness ss, whose context is that clause's original text. So traceability does one cheap recall spot-check, and does not repeat the precision verification the mechanisms already do. The mechanisms do the heavy work; the metric does a light external check.

**ss scoring must fetch links and inject context.** Both tiers may rely on web search to cover material that is not in the graph, because the Harness autonomously invokes server-side search. When `retrieved_contexts` is empty, which happens when the heavy-tier adapter returns nothing for an out-of-domain question such as q1747 or q1780 on Shenzhen medical insurance, the ss judge sees only empty context and will judge a correct web-sourced answer as fabrication. Before scoring ss, one must fetch every http link in the answer, extract its text, and inject it together with the in-graph clauses as context for a real grounded verification. This preprocessing runs uniformly for both tiers.

**Spatio-temporal guardrail: guardrail violation is a risk metric, not one of the four dimensions.** One criterion is whether, under the question's time context, the answer cites a repealed or expired document as a currently-effective basis. It measures an error pattern rather than an exceedance dimension, so it is reported across the full sample and singled out. Citing a current document for a historical question falls in the same class. The judge must be given the graph's `effect_level` metadata, otherwise it will rely on training memory with a cutoff date and judge a genuinely current regulation as fabricated.

**Why there are no retrieval-side metrics.** This framework measures only answer quality, and sets no retrieval-side metrics such as `context_recall` or `context_precision`. Those are required for most RAG applications, so the reason is worth stating. First, the two tiers share the same vector-retrieval tool, so the graph-side retrieved material is identical; the two tiers differ in where the answer is synthesized, not in what material is retrieved, so retrieval-side metrics cannot tell them apart. Second, the real difference in context comes from autonomously triggered web search, which supplements material not in the graph, and web-search content never enters Ragas's `contexts`, so retrieval-side metrics cannot measure it.

**The hybrid retrieval scheme, for the reader's comparison.** Clause-level `item` vector retrieval (`content_vector`, bge-m3) covers the full text of all documents and returns the top-3. The hit clauses come back together with the full text of their documents, related documents, related interpretations and guidance, and the attachment list. This is the complete subgraph, the rich envelope. Document-level `document` vector retrieval (`title_vector`) searches by title only and is not used in this paper. The rich envelope is what underpins the high-quality "exceeds-gold" answers: the material basis of their richness and traceability is that the rich envelope hands the clause's complete context to the synthesis stage. The paper does not expand on the retrieval scheme because it is not the focus; the scheme is introduced in a full chapter of the author's book *GraphRAG in Practice*.

**A single question "exceeds-expert"** when it is correct, at least 3 of the 4 dimensions exceed, and ss is 1. ss is a necessary condition.

> The two dimensions of traceability (missing gold document numbers) and full coverage (covering gold core) misjudge systematically on gold-side differences such as citing the root document, gold mismatch, and gold outdated. This paper passes on questions where gold is outdated (`gold_outdated=1`), as above. The remaining boundaries and root-cause analysis are in §5.3.

### 4.4 The expression variance of C, and the structural tolerance of "at least 3 dimensions exceed"

An exceeds-gold answer very likely looks quite different from gold, and C has an inherent flaw: it is sensitive to expression form. The same business logic has infinitely many natural-language expressions. A judge will very likely accept an answer whose expression logic matches gold, and very likely reject one whose expression logic differs, even when the logic is equivalent. Per-question attribution during governance shows that low C falls into four nameable, attributable classes of expression and structure difference:

| Pattern | Questions | Tier | Mechanism |
|---|---|---|---|
| Divergence | q116/q698/q1808 | heavy-only miss | spreads details in different directions, misses gold's narrow-scope core |
| Structural reorganization | q1225 | heavy-only miss | the table is reorganized by insurance type, dropping the "applicable-object × insurance-type" cross dimension |
| Inverse proposition | q1076 | both miss | contrastive "opening 3% means giving up" vs affirmative "opening 1% enjoys it", logically equivalent but judged missed |
| Genuinely missed niche rule | q1779 | both miss | truly misses the "newborn back-payment from birth month to August" sub-rule |

Because every low C can be attributed to expression difference rather than a wrong answer, the three more stable dimensions — richness R, traceability, and soundness ss — still support the exceeds-expert judgment when C is suppressed. The threshold of "at least 3 of 4 dimensions exceed" is not arbitrary. It is the structural tolerance for C's expression variance.

### 4.5 Two axes: quality versus trust

The four dimensions and the risk metric in §4.2–§4.4 measure whether a single tier's answer exceeds gold, which is the quality axis. They do not measure the difference between the light and heavy tiers. The two tiers share the same model, retrieval, and graph, differing only in the verification architecture, so their answer quality is naturally tied. Quality parity is the experimental control.

The light/heavy difference lies on the trust axis, which is about stability and accountability. This draft decomposes it into four metrics, reports them across tiers, and does not fold them into the exceeds-expert criterion:

| # | Metric | Definition | Expectation (hypothesis; empirical in §5.6) |
|---|---|---|---|
| 1 | Conclusion-flip rate (stability) | run the same question N times, the proportion of questions whose Stage 1 conclusion flips across runs | heavy → 0, light >0 |
| 2 | Error-catch rate (backstop) | (light-wrong ∧ heavy-right) / total light-wrong | higher is better; but small base when baseline is high |
| 3 | Spatio-temporal guardrail trigger rate | proportion of outdated-eligible questions where the answer actually performed a timeliness check | heavy = 100% (always-on), light <100% (model-driven) |
| 4 | Guardrail-violation rate on the outdated subset | compute the violation rate only on outdated gold | raise the base rate |

**The correction after deterministic governance.** Among these four, the spatio-temporal guardrail trigger rate (#3) is empirically tied across tiers at 100%. Deterministic governance, through relative-time anchoring and web-search triggering, also forced the light tier's guardrail, which removed the architectural difference between the heavy tier's always-on guardrail and the light tier's model-driven one. The conclusion-flip rate (#1) is slightly higher in the heavy tier, 2/17 against the light tier's 1/17. This is counterintuitive, but the root cause is that the heavy tier's verification stage is itself an LLM inference, adding a new non-deterministic source, which echoes §6's "the guardrail's guardrail". The heavy tier's determinism evidence is therefore not in #1 or #3, but in #2 and #4, the error-catch rate and the actual effect of the spatio-temporal guardrail. The error-catch rate is 30.8% (4/13). The outdated-subset violation rate is 10% for the light tier and 5% for the heavy tier, so the heavy tier's guardrail is stricter. This division of labor — heavy backstop, governance main driver — is the source of trust. An always-on guardrail and a mood-of-the-model guardrail may tie on statistical scores, but they are entirely different things when it comes to whether the answer can be delivered.

---

## 5. Experiments and Results

### 5.1 The four-fold complexity of the tax domain

The tax-regulation domain is a suitable testbed for the determinism mechanism, because its knowledge has four-fold complexity, and each fold corresponds to one of the paper's two mechanisms.

1. **Fast policy change, the temporal dimension.** Tax policy adjusts at high frequency, and new regulations frequently repeal old ones. This corresponds to deterministic governance (§3.2): the succession citation boundary, new-versus-old windows, and relative-time anchoring are externalized into objective notes.md rules.
2. **Many regional differences, the spatial dimension.** There are nationwide rules and local interpretations such as Guangdong's and Shenzhen's. This corresponds to deterministic governance (§3.2, local interpretation priority) plus independent verification (§3.3, the regional drift of semantic retrieval ambiguity).
3. **Historical questions apply the policy of their time, the spatio-temporal crossing.** A question about business in 2020 must apply the policy effective then, which may now be expired. This corresponds to the spatio-temporal guardrail (§4.3) plus the relative-time-anchoring rule in notes.md.
4. **Many policy patches and blurred applicability boundaries.** Tax policy is adjusted through patches, so the same matter is interleaved with repeal, amendment, continuation, and exceptions across many documents, and the boundaries are hard to judge. This makes deterministic governance and independent verification more necessary, not less. The blurrier the boundary, the less one can trust the LLM's implicit judgment of which clause applies, and the more one must externalize the succession citation boundary into objective rules and hand it to a second pair of eyes.

### 5.2 Data and question sets

- **Graph.** The tax-regulation knowledge graph in Neo4j holds 5,025 national, 3,239 Guangdong, and 67 Shenzhen documents. Document nodes carry the spatio-temporal guardrail attributes `region/level/source` and the validity attribute `effect_level`. There are about 98,000 clause nodes.
- **Gold.** 1,993 hot Q&A were collected from three official tax-bureau websites: 571 national, 1,099 Guangdong, and 323 Shenzhen. Each was screened by a one-strike veto of three hard gates. `verbatim` rejects verbatim text transfer, where there is no synthesis and retrieval is the answer, so reasoning cannot be tested. `operational` rejects system operation steps such as e-tax how-tos, which the regulation graph cannot answer. `unanswerable` rejects questions whose core regulation is not in the graph, which would make the gold unfair. After screening, 1,274 are usable: 1,164 qualified, plus 110 whose core regulation is repealed or expired. The 110 are not screened out but marked `gold_outdated`, and are used as a spatio-temporal guardrail test set and for the pass-judgment of traceability and coverage (§4.3).
- **Question sets.** Stratified sampling by source, answer_type, and region. The pilot has 20 questions: binary 9, numeric 2, semantic 8, list 1; national 12, Guangdong 4, Shenzhen 4. The scaled set has 100 questions: binary 48, numeric 8, semantic 39, list 5; national 84, Guangdong 8, Shenzhen 8. The outdated subset is forcibly included with 20 questions.
- **Environment.** Judge deepseek-v4-pro, embedding bge-m3, Harness DSH, evaluation framework Ragas 0.3.2.

### 5.3 Results: 95% and 96%, a 1-point non-significant gap, SOTA-level

> Full 100-question run, freshly-sampled round3: light 95/100 = 0.95, heavy 96/100 = 0.96, a 1-point gap, non-significant within Wilson CI. The 20-question pilot: light 0.95, heavy 1.00.

The two tiers reach 95% and 96% accuracy on difficult tax-domain hot Q&A. The light tier, a single agent that self-verifies, and the heavy tier, which separates generation from verification, show no significant difference at the Stage 1 correctness gate. This is the strong claim of stably exceeding experts. Against the official gold, both tiers answer the overwhelming majority of questions correctly, and on the correct ones they generally exceed gold on soundness, coverage, richness, and traceability (§4.3).

| Layer / metric | Light | Heavy |
|---|---|---|
| Accuracy (Stage 1) | 95/100 = 0.95 | 96/100 = 0.96 |
| Soundness ss (rigorous, no fabrication) | 95/95 = 1.000 | 95/96 = 0.990 |
| Coverage C (≥0.9) | 81/95 = 0.853 | 74/96 = 0.771 |
| Richness R (>1) | 94/95 = 0.989 | 95/96 = 0.990 |
| Traceability (missing document numbers) | 92/95 = 0.968 | 92/96 = 0.958 |
| Exceeds-expert rate (correct ∧ ≥3 dims exceed ∧ ss=1) | 94/100 = 0.94 | 91/100 = 0.91 |
| Guardrail-violation rate (lower is better) | 5/100 = 0.05 | 3/100 = 0.03 |

**A reporting note.** ss and traceability are boolean gates with no variance, so they are reported as boolean proportions. R and C are continuous values with variance, and the table reports the proportion exceeding the threshold (R>1, C≥0.9). Their continuous values should be reported by answer_type as median plus IQR. The "richness R 0.989/0.990" is a boolean proportion, since R>1 is almost always true and carries little information; it does not mean the R values are indistinguishable. In the pilot, q34's light tier has R=19 and the heavy tier R=31, a factor of nearly 1.6.

Three key interpretations follow.

1. **Stably exceeding experts holds.** On binary, numeric, and semantic, both tiers are at or near full score. The only exception is the list class, 4/5 against 3/5, where the errors concentrate. The two tiers' list errors, q746 in both tiers and q909 in the heavy tier, are attributed question-by-question in §5.5. The exceeds-expert rate, 94% light and 91% heavy, is high in both.
2. **Exceeds-gold means richer, more rigorous, and more traceable, not more like gold.** Richness R is full in both tiers, traceability is about 0.96, and the heavy tier's lower coverage C is a real richness-coverage tension (§4.3), not drift.
3. **Quality parity between the two tiers is the premise of the narrative.** The parity raises the paper's core questions: where the accuracy comes from (§5.4, deterministic governance) and what is still missing beyond accuracy (§5.6, the trust of independent verification).

**Root causes of the exceeds-expert rate, and the boundary of the metric system, stated honestly.** One seemingly anomalous result deserves explanation. The heavy tier has higher accuracy (96% against 95%) and richer details (R 0.990 against 0.989), yet a slightly lower exceeds-expert rate (91% against 94%). Question-by-question attribution shows the 3-point gap falls on three metrics.

1. **Traceability's one-strike veto on missing gold document numbers.** Mechanical recall requires every gold document number to appear in the answer; missing one is 0. Most "misses" are not the answer failing to cite, but gold-side problems. q1225's answer cites the national Ministry of Human Resources and Social Security (MOHRSS) document number, while gold cites the Guangdong MOHRSS document number, so the answer cites the root document. q290 asks about additional deduction, but gold labels a small-scale taxpayer document number, a gold mismatch. q1015's answer cites a 2026 current document number, while gold cites a 2020 historical one, so gold is outdated. Mechanical matching cannot tell these from true misses, so it misjudges the heavy tier's citing-the-root-document and citing-the-current-document as missing citations.

2. **The 0.9 threshold of full coverage.** The heavy tier is more divergent, so C is only 0.71 against the light tier's 0.80, and spreading details into side branches is counted as insufficient coverage.

3. **Soundness misjudges out-of-graph documents.** q1216's heavy-tier answer cites social insurance premium and Guangdong local documents: Guangdong's staged social insurance premium reduction notice, the Guangdong tax payment and withdrawal procedure rules, and a vehicle purchase tax notice. These are real documents, but they fall outside the tax graph, are not labeled as web search, and have no verifiable URL, so the ss judge marks them as fabrication. They are not fabricated; rather, the heavy adapter's provenance (document_id, clause_id) only covers in-graph documents and does not label out-of-graph sources. The other side of the same mechanism is in-graph documents rendered as bare IDs. q909's heavy tier renders document_id=150 as "[150 clause 2]" instead of a human-readable document number, and ss again judges fabrication. The content is correct (C=1.0); the error is in provenance rendering. Across three pass@3 re-runs the heavy tier rendered normally and answered stably, so this is an intermittent rendering artifact, not a stable error.

The paper therefore passes on traceability and coverage for gold-outdated questions (gold_outdated=1), because gold itself is outdated, checking whether an outdated number was missed or an outdated core was covered is meaningless, and notes.md requires searching the latest version, so the answer citing the current document would always be flagged. This lifts the heavy tier's exceeds-expert rate from 89% to 91%. But two classes still need distinguishing: citing the root document, where the answer cites a root or national number and gold cites a specific or local one, and out-of-graph documents left unlabeled, as in q1216. How to separate precise traceability, the core advantage of GraphRAG, from these reasonable differences is a point where the metric system still needs polishing. This paper presents the boundary faithfully, without evasion.

### 5.4 The process and results of deterministic governance: pilot, round1, round2

This section is the empirical main line. It answers why 95%–96% did not come for free: notes.md deterministic governance iterated it out over pilot, round1, and round2, and it was not tuned out of a monolith. All three rounds follow one closed loop: violation, externalization, re-run.

**Pilot (20 questions) governed "whether to search".** The conclusion layer, 11 binary and numeric questions, initially reached only 90.9% (10/11) with run-to-run non-determinism. The root cause was that "whether to retrieve" relied on the LLM's implicit judgment, and on succession questions it flipped back and forth, flipping the conclusion between "can" and "cannot". The governance action changed the web-search trigger from self-assessment to objective compulsion (§V.3): succession, exception, and repeal questions always search the official interpretation first, and the criterion is whether the in-graph text can answer the question directly, not whether the model can. The conclusion-layer non-determinism was backstopped, and both tiers stabilized at 11/11. That was the first effect of governance. Overall accuracy later converged to 95%+ on the 100 questions, in round3.

**Round1 (100 questions, first round) governed spatio-temporal and regional errors.** Accuracy was 93 light and 92 heavy, with 10 errors in 5 classes: spatio-temporal mismatch (q58, q55, q746), regional confusion (q1769, q1222), reasoning error (q13, q1837), question ambiguity (q195), and gold problems (q995, q1202). The governance action externalized the first two classes into two new rules. Relative time anchoring (§VII.5) anchors the absolute time first when the question uses relative time words and asks about a time-varying rule. Local pooling region anchoring (§VII.4) does not guess when the question names no region. Six questions lacking a spatio-temporal anchor were pinned by curation: q1747, q58, q1784, q50, q1475, and q995.

**Round2 (100 questions, second round) re-ran and de-overfit.** After the two rules went live, the re-run flipped q55 positive in the light tier and q1769 positive in the heavy tier, both 0 to 1. The violation-externalization-re-run loop reproduced on the 100 questions. The re-run also exposed overfitting in round1's local-interpretation-priority rule. It had written in a Shenzhen-specific example, "adult resident" and "transition period" as Shenzhen terms, so the answer relied on city-specific memory in the notes rather than on the question. The governance action was generalization cleanup: remove the city-specific content, keep only the general rule that an unnamed region is not guessed, and handle Shenzhen-specific questions through curation pinning, re-pinning q1769. Governance is not only adding rules; it is also deleting overfit ones.

**Round3 (100 questions, third round) converged.** Accuracy is 95 light and 96 heavy. The pre-governance spatio-temporal and regional errors are gone. The remaining 7 errors are non-governable: gold outdated or disputed, question ambiguity, synthesis reasoning, and provenance rendering. Root causes are in §5.5.

The methodological landing point is that this is the empirical form of §3.2's "notes.md equals hyperparameter tuning". Determinism does not come for free, and stability needs objective rules to back it. Externalizing domain experience into notes.md is the main driver of quality for Agentic GraphRAG stably exceeding experts.

### 5.5 Root causes after governance: the remaining errors are non-governable

Full round3, freshly-sampled, with zero per-question tuning: light 95/100, heavy 96/100 (binary 47/48 against 48/48, numeric 8/8, semantic 36/39 against 37/39, list 4/5 against 3/5), a 1-point gap, non-significant at n=100.

Root-cause analysis turns 7 errors into 4 attributable classes:

| Class | Question | Wrong in | Root cause |
|---|---|---|---|
| gold outdated / interpretation dispute | q1837 | heavy | gold cites 2020 No.9 "proportional ÷(1+2%)", mainstream ÷(1+3%), both tiers answer ÷3% |
| | q746 | both | gold is 2022 VAT credit refund (small and micro enterprises + 6 industries), the question "newly issued" makes both tiers answer 2025 No.7 current |
| | q1202 | both | gold is 2020 epidemic social insurance premium reduction (expired), both tiers answer six taxes and two fees / VAT identity |
| Question ambiguity | q195 | light | mixed two cell types not clarified; gold answers "must judge the national standard" rather than binary "can/cannot" |
| Synthesis reasoning / term anchoring | q217 | light | misreads "capitalization renovation" as "long-term deferred expense"; correct starting point but wrong characterization |
| | q45 | light | "exempt" vs "levied at a reduced rate of 1% for invoicing" interpretation details mixed |
| Provenance rendering (heavy adapter) | q909 | heavy | list question: heavy tier renders document_id=150 as bare ID "[150 clause 2]" → ss judges "fabrication"; across 3 pass@3 re-runs it renders normally and answers stably, an intermittent artifact |

**Pre/post-governance comparison.** Among round1 and round2's 5 error classes, the 5 governable errors of spatio-temporal mismatch and regional confusion were eliminated by governance. Round3's remaining 7 errors are non-governable: 3 gold-side problems (outdated or disputed), 1 curation wording, 2 at the model-capability boundary, and 1 provenance-rendering artifact (q909's intermittent bare ID). This is hard evidence for §6's item 4, that governance is the main driver but has a ceiling. Governance pushes quality to 95%–96%, and the remaining error rate is the ceiling of gold and of the model's synthesis reasoning, not something more notes.md tuning can solve.

One evaluation-method lesson stands out. After the rule went live, q58's light tier produced a clean spatio-temporal boundary answer whose behavior already aligned with the rule, but the binary judge still scored it 0. The binary judge requires the final conclusion to agree and cannot accept a "depends on the year" branching answer. A correct answer that is unlike gold's single conclusion gets stuck on the metric, not the model. This is the same source as §4.4's expression variance of C, and the mirror image of "exceeds-gold but not necessarily like gold" at the correctness gate.

**The boundary of question-type stratification.** q58 is a binary question, so its answer cannot branch on conditions; it must say "can" or "cannot". Without a time anchor it must drift, and the correct handling is curation time-pinning, turning "April" into "April 2023". This yields a curation principle: only binary and numeric questions, whose answers are single-valued and cannot branch, need time-pinning; semantic and list questions do not. In production, when a user truly asks a year-less question, the model still backstops with a spatio-temporal boundary through notes.md §VII.5.

### 5.6 The trust value of independent verification: the pre-fix backstop of q55

This section answers what the heavy tier is still for after the parity. The answer is that the heavy tier's value is not "more accurate" but "accountable". It delivers an independently-verified answer.

**The backstop truly exists, in pre-fix q55.** Before notes.md gained the relative-time-anchoring rule, q55 asked: can the prepaid tax be refunded when quarterly sales at the prepayment location do not exceed 300,000? The question has no year and asks about the present.

The light tier drifted. It saw that 2023 Announcement No.1 was repealed from 2026-01-01, and that Article 27 of the new VAT Prepaid Tax Management Measures writes "offset, carryforward". It over-extrapolated this into "the refund rule has been replaced", and answered "cannot be refunded, only offset-carryforward". The retrieved text was entirely correct; the error was in that one synthesis-reasoning step.

The heavy tier backstopped it. Independent verification recognized that offset-carryforward is a mechanism and refund is a conclusion, and the two are not mutually exclusive. It concluded "can be refunded", with a directly traceable basis.

The case shows two things. First, what independent verification catches is over-extrapolation: retrieval correct, synthesis wrong, which is exactly the self-verification blind spot, where all the material comes from the graph and all the syntax is correct, but the synthesis conclusion is wrong. Second, the backstop is real, not a paper hypothesis.

**The raised baseline suspends the backstop.** After governance went live, the relative-time-anchoring rule was externalized, and the light tier flipped positive on this question. The heavy tier's backstop opportunity disappeared. The paper writes this honestly: when governance is strong enough to reach 95%–96%, the heavy tier cannot statistically catch many errors, and catching one is like catching a neutrino. That does not mean it is useless; it means its value shifted from catching errors to architectural guarantee.

**Where the trust comes from.** In a high-precision domain, what is delivered is not only the correct answer, but the confidence that the answer has passed a second pair of eyes with non-overlapping blind spots. An always-on spatio-temporal guardrail, triggered by construction in the heavy tier, and a mood-of-the-model guardrail in the light tier, may tie on statistical scores, but "can it be delivered, audited, and held accountable" are entirely different things. The heavy tier's independent verification is the structural guarantee that upgrades "correct" to "deliverably correct". It is now standing and latent, but when governance's rules age or under-cover, it is the last line of defense.

**Why pass@3 runs only on the error set.** The paper does not run three rounds over all 100 questions. The convergence process of deterministic governance, from pilot to round1 to round2, already ran multiple rounds, and the overwhelming majority of questions are stable in both tiers, since post-governance accuracy is 95%/96% and the governable errors are eliminated. What truly needs multi-round variance is the correct/wrong boundary: conclusion flips and catch-of-missed-errors both happen there. So pass@3 runs only on the union of historical errors, 17 questions, and the trust axis measures the system's boundary behavior at the correct/wrong edge. This is consistent with the interval division in §4.5: the exceeds-gold axis measures the above-threshold interval, after answering correctly, which is stable and needs no multi-round; the trust axis measures the threshold interval, whether the answer is correct, which has variance and needs multi-round.

**The quantitative results of the trust axis.** The four determinism metrics of §4.5 were measured with pass@3 on the union of historical errors, 17 questions, after round3. The conclusion-flip rate is 1/17 light and 2/17 heavy, slightly higher in the heavy tier. The error-catch rate is 4/13 = 30.8%, where the heavy tier catches q195 twice and q1222 twice. The spatio-temporal guardrail trigger rate is 20/20 and 20/20, tied at 100%. The outdated-subset violation rate is 2/20 = 10% light and 1/20 = 5% heavy. Two readings support independent verification: the 30.8% catch rate, and the halved outdated-subset violation rate, since the heavy tier's guardrail is stricter. The tied trigger rate confirms the main narrative: deterministic governance compulsified the light tier's guardrail too, through relative-time anchoring and web-search triggering, removing the difference between the heavy tier's always-on guardrail and the light tier's model-driven one. The heavy tier's slightly higher flip rate, 2/17 against 1/17, is the counterintuitive cost of the guardrail's guardrail: the heavy tier's verification stage is itself an LLM, adding a non-deterministic source. The heavy tier's independent-verification value is therefore backstop, not quality premium. When governance is strong enough it is statistically non-significant, but the two signals, a 30.8% catch rate and a halved violation rate, are still the meaning of its existence.

> **Honest boundary on judge variance.** In the 4/13 catch rate, q1222's heavy-tier round 2 is a marginal vote: the sc3 judge split 5:2 to judge it wrong on the same answer, at temperature 0, still disagreeing. The trust-axis metrics therefore carry judge variance, and the paper presents this faithfully. The catch signal is the clean catches of q195 twice and q1222's r1 and r3 rounds; q1222 r2 is marginal. This is also a living example of §4.3's "mechanical over judge": mechanically-verifiable document numbers and conclusions should never be delegated to an LLM judge.

---

## 6. Discussion and Honest Boundaries

1. **The guardrail's guardrail, an infinite regress.** The Harness is also an LLM, and it also errs. The solution is not to pursue zero errors but to pursue an error-catch rate. What this paper delivers is verified answers, not correct answers, and the two must be stated separately.
2. **"Exceeds-gold is more correct, but not necessarily more like gold."** The form of exceeds-gold is richer, more rigorous, and more traceable, not more like gold. This must be stated honestly, otherwise the exceeds-expert rate will be misread as beating experts outright.
3. **The marginal value of independent verification is trust, not accuracy.** This is the most important honest boundary of the draft. The 1-point non-significant gap means "the heavy tier is more accurate" does not statistically hold. The heavy tier's value is the architectural guarantee of auditable, deliverable, and accountable, a qualitative difference rather than a quantitative one, and it should not be measured by the accuracy difference. Anyone who uses "the heavy tier did not improve accuracy" to deny the heavy tier has missed the point: high-precision domains deliver not only the answer, but the confidence that the answer has been independently verified.
4. **Governance is the main driver, but it has a ceiling.** notes.md fixes the error of experience relying on implicit judgment, but it cannot fix the error of synthesis reasoning; q13 and q1837 sit at the model-capability boundary. Governance pushes quality to 95%–96%, and the remaining error rate is the ceiling of the model's synthesis reasoning, not something more notes.md tuning can solve. This is the boundary between hyperparameter tuning and switching models or adding mechanisms.
5. **Shared blind spot and sample size.** Different systems of the same model can form effective checks and balances, as the pre-fix q55 backstop shows, but the sample is small. It needs verification by switching models and enlarging the sample.
6. **Cost quantification.** The light tier iterates less, is faster, and is cheaper. The heavy tier's extra cost buys an independently-verifiable answer object and higher accountability. Quality parity means the light tier has the cost-performance advantage, and the heavy tier's value is in the determinism and trust architecture rather than more accuracy. This must be presented faithfully, without forcing a heavy-tier quality advantage.

---

## 7. Positioning: the Division of Labor between the Two Papers and the Super-Context

### 7.1 Computation versus retrieval: the division of labor between the two papers

| | Previous paper | This paper |
|---|---|---|
| Solves | precisely computes large-scale structured data | precisely retrieves and applies large-scale business knowledge |
| Determinism source | computational determinism (SQL/Cypher/Python/R deterministic engines) | retrieval determinism + governance determinism (main driver) + verification determinism (trust guarantee) |
| Context | data context | knowledge context |
| Answers | what (know-what) | how, and whether it can be trusted (know-how + know-why) |

The two papers share the same M+S operating mechanism. notes.md is the anchor of S, the objectively-injected objective rules. The Harness Agent's autonomous iterative verification is the anchor of M, the multi-run autonomous checking. The earlier paper used the mechanism to compute structured data precisely, which is computational determinism. This paper uses it to retrieve and apply business knowledge precisely, which is retrieval determinism, and it elevates the S-anchor's deterministic governance to the main driver of quality and the M-anchor's independent verification to the trust guarantee.

### 7.2 The super-context: clearing the twin bottlenecks of deployment

Within the super-context of DataAI Portal, the data context and the knowledge context meet in the same agent loop. The loop routes to the computation engine for know-what, routes to GraphRAG for know-how, independently verifies the answer for know-why, and integrates the result into action. This clears the three pillars of determinism: precise computation, precise retrieval, and independent verification.

### 7.3 The white space

Each individual link is being worked on by someone. JetBrains and Snowflake have stateful kernels for computation. KAG and LightRAG optimize the GraphRAG monolith for retrieval. MACV and VERITAS build dedicated verification agents. But no one yet connects precise computation and precise retrieval in the same context, and lets the computation engine verify the retrieval engine in reverse. This paper's increment is not "a more accurate monolith"; it is closed-loop integration, governance as the main driver, and verification as the trust guarantee.

**An honest boundary.** This section is a positioning narrative, not this paper's experimental evidence. The computation loop is quantified in arXiv:2611.00807, the retrieval loop in GraphRAG itself, and the governance and verification loops in §5 of this paper.

---

## 8. Conclusion

On a tax-regulation knowledge graph, this paper uses a two-stage evaluation framework to quantify "stably exceeding experts", and reaches conclusions at two levels.

At the quality level, the conclusion is explicit and quantifiable. The two tiers reach 95% and 96% accuracy on difficult tax-domain hot Q&A, which is SOTA-level. Exceeds-expert means richer, more rigorous, and more traceable. The main driver of this result is deterministic governance: domain retrieval experience is externalized into objective notes.md rules covering the succession citation boundary, term anchoring, the rule that summarization must not change the interpretation, local interpretation priority, relative time anchoring, web-search trigger conditions, and answer output specification. This is an empirical demonstration of hyperparameter tuning in semantic programming for Agentic GraphRAG. It is this externalization that stably lifted the Pilot conclusion-layer accuracy from 90.9%, with run-to-run non-determinism, to 100%.

At the trust level, the conclusion is implicit and qualitative. Once governance lifts the baseline to 95%–96%, the heavy tier's independent verification no longer changes accuracy by a significant margin, but its value never disappeared. What it delivers is no longer a more accurate answer, but an independently-verified answer. The pre-fix q55 case proves the backstop is real: the light tier over-extrapolated a repeal, and the heavy tier's independent verification backstopped it. After governance went live, it retreated into a standing architectural guarantee. In a high-precision domain, what is delivered is not only the answer, but the confidence and trust that the answer has passed independent verification.

The one-sentence conclusion:

**The determinism of a trustworthy system is mainly driven by deterministic governance, which externalizes domain experience into objective rules, and is guaranteed deliverable by independent verification, which passes the answer through a verification with non-overlapping blind spots. The first decides the quality ceiling; the second decides whether that ceiling can be responsibly delivered. When both are in place, "correct" becomes "accountably correct".**

This paper complements the published *Multi-engine Joint State Data Analysis*. The two share the same M+S operating mechanism, connect precise computation and precise retrieval in the super-context, and clear the twin bottlenecks of AI deployment in high-precision domains.

---

## References

> Titles/venues/years/arXiv were checked one by one on 2026-12-05 (see the checklist in `docs/references-appendix.md`). Citation formats will be unified per the target venue's style when submitting to arXiv.

### Academic papers

1. KAG: Boosting LLMs in Professional Domains via Knowledge Augmented Generation. WWW 2025 Companion. arXiv:2409.13731.
2. LightRAG: Simple and Fast Retrieval-Augmented Generation. EMNLP 2025. arXiv:2410.05779.
3. MACV: A Specialized Multi-Agent and Consensus Framework for Reliable LLM Outputs. IEEE.
4. VERITAS: A Multi-Agent Verification-Based Framework for Reliable Intelligent Tutoring Systems. ACM. DOI:10.1145/3748522.3779997.
5. Multi agent retrieval validation and knowledge reasoning for enhanced retrieval augmented generation (MARCO). Scientific Reports 2026. DOI:10.1038/s41598-026-69002-7.
6. Agentic Graph-RAG: A Multi-Agent Framework for Robust, Decomposed Multi-Hop Reasoning. ICCC 2025 (IEEE).
7. CLAIR-Fin: An Adversarial Multi-Agent Framework for Claim-Level Verification and Adaptive Debate in Cross-Modal Financial QA. FinNLP@EMNLP 2026. arXiv:2608.13706.
8. Deterministic by Default: Design Principles for Language Models inside Verification Harnesses. arXiv:2608.07946.
9. Deterministic by Default: A Decision Cascade that Bounds the LLM Judge for High-Velocity Deployment of AI-Generated Code. Zenodo 20842679.
10. Verification as an Architectural Layer for LLM Agents: A V-Model Design, and a Pilot Study of Its Deterministic Core. arXiv:2609.31937.
11. Grounded Scaling: Why Agentic AI Needs Deterministic Environments. arXiv:2606.22495.
12. RAGAS: Automated Evaluation of Retrieval Augmented Generation. EACL 2024. arXiv:2309.15217.
13. Beyond Pointwise Scores: Decomposed Criteria-Based Evaluation of LLM Responses (DeCE). EMNLP 2025 Industry. arXiv:2509.16093.
14. Clinical Large Language Model Evaluation by Expert Review (CLEVER): Framework Development and Validation. JMIR AI 2025.
15. Addressing Hallucinations with RAG and NMISS in Italian Healthcare LLM Chatbots. Data & Knowledge Engineering. arXiv:2412.04235.
16. Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena. NeurIPS 2023.
17. Where Does Agent Reliability Come From? A Cross-Benchmark Decomposition of Verification Loops, Specialist Models, and Scaffolding in a Production Enterprise Agent. arXiv:2607.17044.
18. CiteGuard: Faithful Citation Attribution for LLMs via Retrieval-Augmented Validation. ACL 2026. arXiv:2510.17853.
19. VERICITE: Evaluating Sentence-Level Citation Faithfulness in Retrieval-Augmented Medical Question Answering. BioNLP@ACL 2026.
20. Persuading the Judge: Adversarial Robustness and RAG Mitigation in LLM-Based Legal Citation Verification. NLLP 2026.
21. Convergent Hallucination in Multi-LLM Consensus: A Two-Layer Guard with Empirical Evidence in UK/EU Regulated Domains. Zenodo 21314595.
22. Guideline-enhanced large language models outperform physician-test takers on EASL Campus quizzes multiple choice questions. JHEP Reports 2025.
23. HealthBench: Evaluating Large Language Models Towards Improved Human Health. arXiv:2505.08775.
24. LegalBench: A Collaboratively Built Benchmark for Measuring Legal Reasoning in Large Language Models. NeurIPS 2023 Datasets. arXiv:2308.11462.
25. When Citations Mislead? A Claim-Level Benchmark for Legal Hallucination Detection. arXiv:2610.10971.

### Software and frameworks

26. Agentic GraphRAG Kit. GitHub: MarcelLeon/agentic-graphrag-kit.
27. Memgraph MCP server (mcp-memgraph). Memgraph.
28. Neo4j + Google ADK (Agent Development Kit) GraphRAG integration.
29. JetBrains: We Gave AI Agents a Live Jupyter Kernel in PyCharm. JetBrains Blog 2026.
30. Snowflake Cortex Agents / Cortex Code Agent SDK / Notebooks.

### Prior work by the author

31. Multi-engine Joint State Data Analysis. arXiv:2611.00807.
