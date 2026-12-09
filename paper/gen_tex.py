#!/usr/bin/env python3
"""从 graphrag-paper-draft-v3-en.md 生成 arXiv 投稿用 graphrag-paper.tex。

用法：在 paper/ 目录下运行  python3 gen_tex.py
产出：graphrag-paper.tex（依赖 refs.bib）
编译：pdflatex graphrag-paper && bibtex graphrag-paper && pdflatex graphrag-paper && pdflatex graphrag-paper
"""
import re, subprocess, os

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, 'graphrag-paper-draft-v3-en.md')
OUT = os.path.join(HERE, 'graphrag-paper.tex')

md = open(SRC, encoding='utf-8').read()

# 1. 标题 / 摘要
title = re.match(r'# (.+)\n', md).group(1).strip()
abs_m = re.search(r'## Abstract\n\n(.*?)\n\n---', md, re.DOTALL)
abstract = abs_m.group(1).strip()

# 2. 去掉标题行、Abstract 段、References 段（用 BibTeX 替代）
body = re.sub(r'^# .+\n\n', '', md, count=1)
body = re.sub(r'## Abstract\n\n.*?(?=\n## )', '', body, count=1, flags=re.DOTALL)
body = re.sub(r'\n## References\n\n.*$', '', body, flags=re.DOTALL)

# 3. 章节降级 + 去号：## 1. → #（\section），### 1.1 → ##（\subsection）
body = re.sub(r'^## \d+\.\s*', '# ', body, flags=re.MULTILINE)
body = re.sub(r'^### \d+\.\d+\.?\s*', '## ', body, flags=re.MULTILINE)

# 4. 引用替换（正文 prose + §2.1 表格的代表工作列）
cites = [
    ("*Deterministic by Default* (2026)", r"\cite{dbb-principles}"),
    ("*Where Does Agent Reliability Come From* (2026)", r"\cite{agent-reliability}"),
    ("transfer law of *Deterministic by Default*", r"transfer law of \cite{dbb-principles}"),
    ("*Deterministic by Default* holds", r"\cite{dbb-principles} holds"),
    ("Its sibling work uses", r"Its sibling work \cite{dbb-cascade} uses"),
    ("(CiteGuard, VERICITE)", r"\cite{citeguard,vericite}"),
    ("*Persuading the Judge*", r"\cite{persuading-the-judge}"),
    ("*Convergent Hallucination*", r"\cite{convergent-hallucination}"),
    ("*When Citations Mislead*", r"\cite{when-citations-mislead}"),
    ("NMISS and DeCE already mitigate", r"\cite{nmiss,dece} already mitigate"),
    ("RAGAS's `answer_correctness`", r"\cite{ragas}'s `answer_correctness`"),
    ("JetBrains and Snowflake have", r"\cite{jetbrains-kernel,snowflake-cortex} have"),
    ("KAG and LightRAG optimize", r"\cite{kag,lightrag} optimize"),
    ("MACV and VERITAS build", r"\cite{macv,veritas} build"),
    ("*Multi-engine Joint State Data Analysis* (arXiv:2611.00807)", r"\cite{multi-engine-joint-state}"),
    ("*Multi-engine Joint State Data Analysis*", r"\cite{multi-engine-joint-state}"),
    # §2.1 表格的代表工作列（逗号分隔，仅表格处出现）
    ("KAG, LightRAG", r"\cite{kag,lightrag}"),
    ("Agentic GraphRAG Kit, Memgraph MCP, Neo4j ADK", r"\cite{agentic-graphrag-kit,memgraph-mcp,neo4j-adk}"),
    ("MACV, VERITAS, MARCO, Agentic Graph-RAG, CLAIR-Fin", r"\cite{macv,veritas,marco,agentic-graphrag,clair-fin}"),
    ("Deterministic by Default, Verification as Architectural Layer, Grounded Scaling", r"\cite{dbb-principles,verification-architectural-layer,grounded-scaling}"),
    ("RAGAS, DeCE, NMISS, LLM-as-judge", r"\cite{ragas,dece,nmiss,llm-as-judge}"),
    ("EASL, CLEVER, HealthBench, LegalBench", r"\cite{easl,clever,healthbench,legalbench}"),
]
for old, new in cites:
    body = body.replace(old, new)

# 5. pandoc 结构转换
body_md = os.path.join(HERE, '.body.md')
body_tex = os.path.join(HERE, '.body.tex')
open(body_md, 'w', encoding='utf-8').write(body)
subprocess.run(['pandoc', body_md, '-f', 'markdown', '-t', 'latex', '-o', body_tex], check=True)
tex = open(body_tex, encoding='utf-8').read()

# 6. 清理 pandoc 的 hypertarget/label、横向线、标题换行
tex = re.sub(r'\\hypertarget\{[^}]*\}\{%\n', '', tex)
tex = re.sub(r'\\label\{[^}]*\}\}', '', tex)
tex = tex.replace('\\begin{center}\\rule{0.5\\linewidth}{0.5pt}\\end{center}', '')
tex = re.sub(r'\\section\{([^}]*)\}', lambda m: '\\section{' + m.group(1).replace('\n', ' ') + '}', tex)
tex = re.sub(r'\\subsection\{([^}]*)\}', lambda m: '\\subsection{' + m.group(1).replace('\n', ' ') + '}', tex)

# 7. Unicode 字符替换
for src, dst in [('§', '\\S\\ '), ('→', '$\\to$'), ('÷', '$\\div$'), ('×', '$\\times$'),
                 ('∧', '$\\wedge$'), ('≥', '$\\geq$'), ('≤', '$\\leq$'), ('≠', '$\\neq$'),
                 ('≈', '$\\approx$'), ('–', '--'), ('①', '\\textcircled{1}'), ('②', '\\textcircled{2}'),
                 ('③', '\\textcircled{3}'), ('④', '\\textcircled{4}')]:
    tex = tex.replace(src, dst)
tex = tex.replace('|S\\_g|', '$|S_g|$').replace('|S\\_a|', '$|S_a|$')

# 8. 组装完整 tex
preamble = r"""\documentclass[11pt]{article}
\usepackage[T1]{fontenc}
\usepackage[utf8]{inputenc}
\usepackage{amsmath,amssymb}
\usepackage{booktabs}
\usepackage{array}
\usepackage{longtable}
\usepackage{calc}
\usepackage{graphicx}
\usepackage{microtype}
\usepackage[margin=1in]{geometry}
\usepackage{enumitem}
\usepackage[hidelinks]{hyperref}
\usepackage{xurl}
\providecommand{\tightlist}{\setlength{\itemsep}{0pt}\setlength{\parskip}{0pt}}
\setlength{\parindent}{0pt}
\setlength{\parskip}{6pt plus 2pt minus 1pt}

"""

full = preamble
full += "\\title{" + title + "}\n"
full += "\\author{Jianfeng Ye\\thanks{Code and data available at \\url{https://github.com/icejean/agentic-graphrag}}\\\\ Zhuhai National Taxation Bureau, China}\n"
full += "\\date{}\n\n"
full += "\\begin{document}\n\\maketitle\n\n"
full += "\\begin{abstract}\n" + abstract + "\n\\end{abstract}\n\n"
full += tex
full += "\n\\bibliographystyle{unsrt}\n\\bibliography{refs}\n\n\\end{document}\n"

open(OUT, 'w', encoding='utf-8').write(full)
os.remove(body_md); os.remove(body_tex)
print(f"生成 {os.path.basename(OUT)}，{len(full.splitlines())} 行")
