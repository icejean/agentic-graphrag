"""LLM 拆分：把法规原文发给 DeepSeek，按规则拆成 章/节/条/款/项/附件/落款 节点。

用法：python3 llm_split.py <document_id> [--model deepseek-v4-pro]
"""
import argparse
import json
import re
import sys
import urllib.request

import pymysql
from bs4 import BeautifulSoup

sys.path.insert(0, '.')
import config

_OPENCLAW = '/home/ubuntu/.openclaw/openclaw.json'

SPLIT_PROMPT = '''你是中文法规文档结构化拆分的专家。请把下面的法规文档原文，按语义拆分成**嵌套的树形 JSON**，用 children 字段直接表达层级从属关系。

【输出格式】JSON 数组，每个元素一个节点：
{{"seq": "编号（第X章/第X条/一、/（一），无编号填 null）", "content": "本节点自身文本", "children": [子节点数组，无子节点填 []]}}

【拆分规则】
1. 按语义分段：每个语义单元一个节点，可合并多个自然段（落款=发文单位+日期、附件=附件列表、一个条款的多段正文）
2. **用 children 嵌套表达从属**：子节点放进父节点的 children 数组，不要用「depth 数字」表达层级
3. 无重叠：父节点 content 只含自己的文本（标题 + 子节点之前的引导语，不含子节点文本）；子节点的完整文本在子节点的 content 里
4. 发文对象、引言、正文条款、施行日期、落款、附件 都直接作为文件的子节点（顶层），不要造「正文」「通知」等中间层包裹节点；只有明确从属关系（如「第X条」下的「（一）」「一、」下的正文）才用 children 嵌套

【原文】（每段一行）
{text}

请只输出 JSON 数组，不要任何其他文字。'''


def load_deepseek():
    d = json.load(open(_OPENCLAW))
    return d['models']['providers']['deepseek']


def clean_html(html):
    """content_html → 纯文本（含表格转 markdown）。统一从 clause_parser 导入。"""
    from clause_parser import clean_html as _ch
    return _ch(html)


def call_llm(prompt, model='deepseek-v4-flash'):
    cfg = load_deepseek()
    url = cfg['baseUrl'].rstrip('/') + '/v1/chat/completions'
    body = {'model': model, 'messages': [{'role': 'user', 'content': prompt}], 'max_tokens': 64000}
    # 拆分不开 CoT（让模型推理）；flash 默认 reason=True
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={
        'Content-Type': 'application/json',
        'Authorization': 'Bearer ' + cfg['apiKey'],
    })
    with urllib.request.urlopen(req, timeout=600) as r:
        resp = json.loads(r.read().decode())
    return resp['choices'][0]['message']['content']


def parse_json_array(resp):
    m = re.search(r'\[.*\]', resp, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except Exception:
        return None


def split_document(did, model='deepseek-v4-flash'):
    conn = pymysql.connect(**config.mysql_conn_kwargs())
    cur = conn.cursor()
    cur.execute('SELECT article_id, structure_type, content_html FROM documents WHERE id=%s', (did,))
    aid, st, html = cur.fetchone()
    cur.close(); conn.close()
    text = clean_html(html)
    resp = call_llm(SPLIT_PROMPT.format(text=text), model=model)
    clauses = parse_json_array(resp)
    return aid, st, text, clauses, resp


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('document_id', type=int)
    ap.add_argument('--model', default='deepseek-v4-flash')
    args = ap.parse_args()
    aid, st, text, clauses, resp = split_document(args.document_id, model=args.model)
    print(f'=== document_id={args.document_id} [{aid}] [{st}] ===')
    if clauses is None:
        print('【解析失败，原始回复】')
        print(resp[:800])
    else:
        print(f'【LLM 拆出 {len(clauses)} 个节点】')
        for c in clauses:
            print(f'  [{c.get("level")}] seq={c.get("seq")!r} {str(c.get("content"))[:50]}')
