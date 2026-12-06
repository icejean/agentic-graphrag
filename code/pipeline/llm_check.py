"""LLM 质检切分结果：把原文 + 切分 JSON 发给 DeepSeek，检查切分是否正确。

用法：python3 llm_check.py <document_id> [--model deepseek-v4-pro]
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
import clause_parser as CP

_OPENCLAW = '/home/ubuntu/.openclaw/openclaw.json'


def _load_deepseek():
    d = json.load(open(_OPENCLAW))
    return d['models']['providers']['deepseek']


def clean_html(html):
    """HTML → 纯文本（含表格转 markdown）。统一从 clause_parser 导入。"""
    from clause_parser import clean_html as _ch
    return _ch(html)


def call_llm(prompt, model='deepseek-v4-flash'):
    cfg = _load_deepseek()
    url = cfg['baseUrl'].rstrip('/') + '/v1/chat/completions'
    body = {
        'model': model,
        'messages': [{'role': 'user', 'content': prompt}],
    }
    if 'v4' in model:
        body['reasoning_effort'] = 'none'   # 关 CoT，加速
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers={
        'Content-Type': 'application/json',
        'Authorization': 'Bearer ' + cfg['apiKey'],
    })
    with urllib.request.urlopen(req, timeout=300) as r:
        resp = json.loads(r.read().decode())
    return resp['choices'][0]['message']['content']


def build_prompt(text, clauses):
    cj = json.dumps(
        [{'#': i, 'depth': c.get('depth', c.get('level')), 'seq': c.get('seq'), 'content': c.get('content')}
         for i, c in enumerate(clauses)],
        ensure_ascii=False, indent=1)
    return f'''你是中文法规文档结构化切分的质检员。下面给出一份法规文档的原文，以及程序对它做的分层切分结果。

【切分约定】每个节点有「深度 depth」（整数，嵌套层级），文件直接子级=1，子级=父级+1。**不要用「章/节/条/款/项」的固定名称去套，只要 depth 的嵌套关系正确即可**。

【原文】（每段一行）
{text}

【切分结果】JSON 数组，元素 {{#: 节点序号, depth: 深度, seq: 编号, content: 内容}}：
{cj}

请检查切分是否正确，重点看：
1. depth 层级关系错误（某节点该是父级却切成平级/子级，或反之）
2. 边界错误（某段文本该属上一节点却切进下一节点）
3. 重叠或遗漏（有内容被重复切、或漏切）
4. 尾部处理（附件/落款是否合并正确）

只回复一个 JSON，不要其他任何文字：
- 正确：{{"ok": true}}
- 有错：{{"ok": false, "problems": [{{"node": 节点序号或null, "issue": "一句话描述"}}]}}'''


def parse_llm_response(resp):
    """从 LLM 回复里提取 JSON。"""
    m = re.search(r'\{.*\}', resp, re.S)
    if not m:
        return {'ok': None, 'raw': resp}
    try:
        return json.loads(m.group(0))
    except Exception:
        return {'ok': None, 'raw': resp}


def check_document(did, model='deepseek-v4-flash'):
    conn = pymysql.connect(**config.mysql_conn_kwargs())
    cur = conn.cursor()
    cur.execute('SELECT article_id, structure_type, content_html FROM documents WHERE id=%s', (did,))
    aid, st, html = cur.fetchone()
    cur.close(); conn.close()
    text = clean_html(html)
    clauses = CP.parse(html, st)
    resp = call_llm(build_prompt(text, clauses), model=model)
    return aid, st, len(clauses), parse_llm_response(resp)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('document_id', type=int)
    ap.add_argument('--model', default='deepseek-v4-flash')
    args = ap.parse_args()
    aid, st, n, result = check_document(args.document_id, model=args.model)
    print(f'=== document_id={args.document_id} [{aid}] [{st}] {n} 节点 ===')
    print(json.dumps(result, ensure_ascii=False, indent=2))
