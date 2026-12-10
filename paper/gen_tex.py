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
# 摘要也过一遍 pandoc，做特殊字符转义（% & _ 等）和引号转换（" → ``/''）
abstract = subprocess.run(['pandoc', '-f', 'markdown', '-t', 'latex'],
                          input=abstract, capture_output=True, text=True).stdout.strip()

# 2. 去掉标题行、Abstract 段、References 段（用 BibTeX 替代）
body = re.sub(r'^# .+\n\n', '', md, count=1)
body = re.sub(r'## Abstract\n\n.*?(?=\n## )', '', body, count=1, flags=re.DOTALL)
body = re.sub(r'\n## References\n\n.*$', '', body, flags=re.DOTALL)

# 3. 章节降级 + 去号：## 1. → #（\section），### 1.1 → ##（\subsection）
body = re.sub(r'^## \d+\.\s*', '# ', body, flags=re.MULTILINE)
body = re.sub(r'^### \d+\.\d+\.?\s*', '## ', body, flags=re.MULTILINE)

# 4. 引用替换（正文 prose + §2.1 表格的代表工作列）
cites = [
    ("*Deterministic by Default* (2026)", r"*Deterministic by Default* \cite{dbb-principles}"),
    ("*Where Does Agent Reliability Come From* (2026)", r"*Where Does Agent Reliability Come From* \cite{agent-reliability}"),
    ("transfer law of *Deterministic by Default*", r"transfer law of *Deterministic by Default* \cite{dbb-principles}"),
    ("*Deterministic by Default* holds", r"*Deterministic by Default* \cite{dbb-principles} holds"),
    ("Its sibling work uses", r"Its sibling work \cite{dbb-cascade} uses"),
    ("(CiteGuard, VERICITE)", r"(CiteGuard \cite{citeguard}, VERICITE \cite{vericite})"),
    ("*Persuading the Judge*", r"*Persuading the Judge* \cite{persuading-the-judge}"),
    ("*Convergent Hallucination*", r"*Convergent Hallucination* \cite{convergent-hallucination}"),
    ("*When Citations Mislead*", r"*When Citations Mislead* \cite{when-citations-mislead}"),
    ("NMISS and DeCE already mitigate", r"NMISS \cite{nmiss} and DeCE \cite{dece} already mitigate"),
    ("RAGAS's `answer_correctness`", r"RAGAS \cite{ragas}'s `answer_correctness`"),
    ("JetBrains and Snowflake have", r"JetBrains \cite{jetbrains-kernel} and Snowflake \cite{snowflake-cortex} have"),
    ("KAG and LightRAG optimize", r"KAG \cite{kag} and LightRAG \cite{lightrag} optimize"),
    ("MACV and VERITAS build", r"MACV \cite{macv} and VERITAS \cite{veritas} build"),
    ("KAG uses ontology constraints", r"KAG \cite{kag} uses ontology constraints"),
    ("GraphRAG is the mainstream attempt", r"GraphRAG \cite{graphrag} is the mainstream attempt"),
    ("LightRAG uses a two-layer index", r"LightRAG \cite{lightrag} uses a two-layer index"),
    ("author's book *GraphRAG in Practice*", r"author's book *GraphRAG in Practice* \cite{graphrag-in-practice}"),
    ("Those works build dedicated", r"Those works \cite{macv,veritas,marco,agentic-graphrag,clair-fin} build dedicated"),
    # §2.1 表格的代表工作列（保留名字 + 加引用）
    ("KAG, LightRAG", r"KAG \cite{kag}, LightRAG \cite{lightrag}"),
    ("Agentic GraphRAG Kit, Memgraph MCP, Neo4j ADK", r"Agentic GraphRAG Kit \cite{agentic-graphrag-kit}, Memgraph MCP \cite{memgraph-mcp}, Neo4j ADK \cite{neo4j-adk}"),
    ("MACV, VERITAS, MARCO, Agentic Graph-RAG, CLAIR-Fin", r"MACV \cite{macv}, VERITAS \cite{veritas}, MARCO \cite{marco}, Agentic Graph-RAG \cite{agentic-graphrag}, CLAIR-Fin \cite{clair-fin}"),
    ("*Deterministic by Default*, *Verification as Architectural Layer*, *Grounded Scaling*", r"*Deterministic by Default* \cite{dbb-principles}, *Verification as Architectural Layer* \cite{verification-architectural-layer}, *Grounded Scaling* \cite{grounded-scaling}"),
    ("RAGAS, DeCE, NMISS, LLM-as-judge", r"RAGAS \cite{ragas}, DeCE \cite{dece}, NMISS \cite{nmiss}, LLM-as-judge \cite{llm-as-judge}"),
    ("EASL, CLEVER, HealthBench, LegalBench", r"EASL \cite{easl}, CLEVER \cite{clever}, HealthBench \cite{healthbench}, LegalBench \cite{legalbench}"),
]
for old, new in cites:
    body = body.replace(old, new)

# Multi-engine 用正则一次处理（避免 (arXiv) 版与普通版双重 \cite）
body = re.sub(r'\*Multi-engine Joint State Data Analysis\*(?: \(arXiv:2611\.00807\))?',
              lambda m: '*Multi-engine Joint State Data Analysis* \\cite{multi-engine-joint-state}', body)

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
# (竖线已改用 markdown \lvert，无需后处理)
# ÷ 表达式整体进数学模式（÷(1+2%) 等）
tex = tex.replace('$\\div$(1+2\\%)', '$\\div(1+2\\%)$')
# (竖线已改用 markdown \lvert，无需后处理)
# §4.3 表列宽：5 个等宽 0.2000 改为 0.12/0.26/0.34/0.10/0.18（Metric/Meaning 加宽）
for _w in ['0.1200', '0.2600', '0.3400', '0.1000', '0.1800']:
    tex = tex.replace('\\real{0.2000}', '\\real{' + _w + '}', 1)

# §4.4 表列宽调整（Mechanism 列加宽）
_idx = tex.find('Divergence')
if _idx >= 0:
    _s = tex.rfind('\\begin{longtable}', 0, _idx)
    _e = tex.find('\\toprule', _s)
    _block = tex[_s:_e]
    for _w in ['0.2000', '0.2000', '0.1400', '0.4600']:
        _block = _block.replace('0.2500', _w, 1)
    tex = tex[: _s] + _block + tex[_e:]

# §4.5 表列宽调整（Definition 列加宽）
_idx = tex.find('Conclusion-flip')
if _idx >= 0:
    _s = tex.rfind('\\begin{longtable}', 0, _idx)
    _e = tex.find('\\toprule', _s)
    _block = tex[_s:_e]
    for _w in ['0.0500', '0.2200', '0.4300', '0.3000']:
        _block = _block.replace('0.2500', _w, 1)
    tex = tex[: _s] + _block + tex[_e:]

# §5.5 表列宽调整（Root cause 列大幅加宽）
_idx = tex.find('interpretation dispute')
if _idx >= 0:
    _s = tex.rfind('\\begin{longtable}', 0, _idx)
    _e = tex.find('\\toprule', _s)
    _block = tex[_s:_e]
    for _w in ['0.2200', '0.0800', '0.0800', '0.6200']:
        _block = _block.replace('0.2500', _w, 1)
    tex = tex[: _s] + _block + tex[_e:]

tex = tex.replace('$\\div$(1+3\\%)', '$\\div(1+3\\%)$')
tex = tex.replace('$\\div$3\\%', '$\\div 3\\%$')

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
