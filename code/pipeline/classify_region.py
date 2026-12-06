#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""classify_region.py — 扫描广东问答，用 DeepSeek 标注地域口径 region。

把 source='guangdong' 的问答分成：
  - 全国     ：答案依据全国性法规，全国统一适用（财税文件、税务总局公告、《增值税法》等）
  - 广东省   ：答案依据广东省级规定或全省统一地方口径（广东契税税率、粤税通、广东社保/征管口径）
  - 深圳市   ：答案依据深圳（计划单列市，独立税收立法权）地方规定

region=NULL 表示「未分类」，只扫 NULL 可断点续跑；全国写成显式 '全国'（不用 NULL 占位，
否则与「未分类」混淆无法幂等）。

用法（graphrag conda 环境）：
  python3 classify_region.py --limit 10   # 试跑
  python3 classify_region.py              # 全量（只扫 region IS NULL）
  python3 classify_region.py --reset      # 清空 guangdong 的 region 重扫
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
    """直接走 DeepSeek OpenAI-compatible 接口（同 classify_qa_type.py），urllib 无 socksio 坑。"""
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


PROMPT = """你是税收问答的「地域口径」分类器。判断这个问答的答案，依据的是全国性法规还是广东地方性法规。

分类：
- 全国：答案依据全国人大/国务院/财政部/税务总局等全国性法规，全国统一适用（如《增值税法》、财税〔〕号文、国家税务总局公告）。→ 输出「全国」
- 广东省：答案依据广东省人大/省政府/省税务局等省级规定，或广东全省统一的地方口径（如广东契税适用税率、粤税通、广东社保/征管口径）。→ 输出「广东省」
- 深圳市：答案依据深圳（计划单列市，有独立税收立法权）的地方规定。→ 输出「深圳市」

若答案既涉及全国又涉及地方，看最终结论依据哪个口径；地方口径占主导就标地方。

只输出三个标签之一（全国/广东省/深圳市），不要解释、不要标点、不要引号、不要换行。

问题：{question}
答案节选：{answer}"""


def normalize(label):
    l = (label or '').strip().strip('`"\'。.，,')
    if '深圳' in l:
        return '深圳市'
    if '广东' in l:
        return '广东省'
    return '全国'  # 兜底按全国（保守）


def classify_one(question, answer):
    return normalize(call_llm(PROMPT.format(question=question, answer=(answer or '')[:400])))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=0, help='只扫前 N 题（试跑）')
    ap.add_argument('--source', type=str, default='guangdong', help='source 过滤（默认 guangdong；深圳 --source shenzhen）')
    ap.add_argument('--reset', action='store_true', help='清空指定 source 的 region 重扫')
    args = ap.parse_args()

    conn = pymysql.connect(**config.mysql_conn_kwargs())
    cur = conn.cursor()

    if args.reset:
        cur.execute("UPDATE qa_gold SET region=NULL WHERE source=%s", (args.source,))
        conn.commit()
        print(f'已清空 {args.source} region')

    sql = "SELECT id, question, answer FROM qa_gold WHERE source=%s AND region IS NULL ORDER BY id"
    if args.limit:
        sql += ' LIMIT %s'
        cur.execute(sql, (args.source, args.limit))
    else:
        cur.execute(sql, (args.source,))
    rows = cur.fetchall()

    print(f'待分类 {len(rows)} 题（model={_MODEL}）', flush=True)
    t0 = time.time()
    stats = {}
    for i, (qid, question, answer) in enumerate(rows, 1):
        try:
            label = classify_one(question, answer)
        except Exception as e:
            print(f'  [{qid}] 失败: {e}', flush=True)
            continue
        cur.execute('UPDATE qa_gold SET region=%s WHERE id=%s', (label, qid))
        conn.commit()
        stats[label] = stats.get(label, 0) + 1
        if i % 20 == 0:
            print(f'  已处理 {i}/{len(rows)}（{time.time()-t0:.0f}s）累计 {stats}', flush=True)

    print(f'完成 {len(rows)} 题，耗时 {time.time()-t0:.0f}s', flush=True)
    print(f'分布: {stats}', flush=True)
    conn.close()


if __name__ == '__main__':
    main()
