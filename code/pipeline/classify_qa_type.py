#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""classify_qa_type.py — 扫描 qa_gold，用 DeepSeek 对每题标注题型 answer_type。

开放分类：给 4 个参考题型（二值判断/数值/语义解释/列举），但允许 LLM 返回其他标签；
先全量过一遍存原始标签，之后另做合并整理（合并成 canonical 值，见 consolidate 步骤）。

用法（graphrag conda 环境）：
  python3 classify_qa_type.py             # 全量扫描（只扫 answer_type IS NULL，可断点续跑）
  python3 classify_qa_type.py --limit 10  # 先试 10 题
  python3 classify_qa_type.py --reset     # 清空 answer_type 重扫
"""
import argparse
import json
import sys
import time
import urllib.request

import pymysql

sys.path.insert(0, '.')
import config

_OPENCLAW = '/home/ubuntu/.openclaw/openclaw.json'
_MODEL = 'deepseek-v4-flash'


def _load_deepseek():
    return json.load(open(_OPENCLAW))['models']['providers']['deepseek']


def call_llm(prompt, model=_MODEL, retries=3):
    """直接走 DeepSeek OpenAI-compatible 接口（同 llm_check.py），urllib 无 socksio 坑。"""
    cfg = _load_deepseek()
    url = cfg['baseUrl'].rstrip('/') + '/v1/chat/completions'
    body = {'model': model, 'messages': [{'role': 'user', 'content': prompt}]}
    if 'v4' in model:
        body['reasoning_effort'] = 'none'  # 关 CoT，加速
    data = json.dumps(body).encode()
    for i in range(retries):
        try:
            req = urllib.request.Request(url, data=data, headers={
                'Content-Type': 'application/json',
                'Authorization': 'Bearer ' + cfg['apiKey'],
            })
            with urllib.request.urlopen(req, timeout=300) as r:
                resp = json.loads(r.read().decode())
            return resp['choices'][0]['message']['content'].strip()
        except Exception as e:
            if i == retries - 1:
                raise
            time.sleep(2 * (i + 1))


PROMPT = """你是税收政策问答的题型分类器。判断下面这个问答的题型，返回一个简短标签（2-6个字）。

参考题型：
- 二值判断：最终结论二元对立（能/不能、是/否、可以/不可以、需要/不需要、包括/不包括）
- 数值：答案核心是具体数值/比例/数量/日期/税率等确定值
- 语义解释：解释原理、说明流程条件、阐述规定等开放性回答
- 列举：要求列出多个项目/情形/科目/清单

若不属于以上任何一类，返回你认为最贴切的简短标签（2-6个字）。

只输出标签本身，不要解释、不要标点、不要换行、不要引号。

问题：{question}
答案节选：{answer}"""


def classify_one(question, answer):
    return call_llm(PROMPT.format(question=question, answer=(answer or '')[:400]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0, help='只扫前 N 题（试跑）')
    ap.add_argument('--source', type=str, default=None, help='只扫指定 source（默认全表）')
    ap.add_argument('--reset', action='store_true', help='清空 answer_type 重扫')
    args = ap.parse_args()

    conn = pymysql.connect(**config.mysql_conn_kwargs())
    cur = conn.cursor()

    if args.reset:
        cur.execute('UPDATE qa_gold SET answer_type=NULL')
        conn.commit()
        print('已清空 answer_type')

    sql = 'SELECT id, question, answer FROM qa_gold WHERE answer_type IS NULL'
    params = []
    if args.source:
        sql += ' AND source=%s'
        params.append(args.source)
    sql += ' ORDER BY id'
    if args.limit:
        sql += ' LIMIT %s'
        params.append(args.limit)
    cur.execute(sql, params or None)
    rows = cur.fetchall()

    print(f'待分类 {len(rows)} 题（model={_MODEL}）', flush=True)
    t0 = time.time()
    for i, (qid, question, answer) in enumerate(rows, 1):
        try:
            label = classify_one(question, answer)
        except Exception as e:
            label = None
            print(f'  [{qid}] 分类失败: {e}', flush=True)
        if label:
            # 清洗：去掉 LLM 可能带的 markdown/引号/换行
            clean = label.strip().strip('`"\'\n。.，,')
            cur.execute('UPDATE qa_gold SET answer_type=%s WHERE id=%s', (clean[:32], qid))
            conn.commit()
        if i % 20 == 0:
            print(f'  已处理 {i}/{len(rows)}（{time.time()-t0:.0f}s）', flush=True)

    print(f'完成 {len(rows)} 题，耗时 {time.time()-t0:.0f}s', flush=True)
    conn.close()


if __name__ == '__main__':
    main()
