"""爬取关联问答(policyQA)的答案正文，落 qa_gold 表 = gold 题库。

题面在 associations.title，答案正文在 c100024 政策问答页的「答：」之后。
幂等：按 assoc_id 唯一，已爬的跳过；全量爬完可重跑补新增的 QA。

用法：python3 crawl_qa.py [--limit N]
"""
import argparse
import json
import re
import sys
import time

import pymysql

sys.path.insert(0, '.')
sys.stdout.reconfigure(line_buffering=True)
import config
import crawler  # 复用 http_get


def ensure_table(cur):
    cur.execute("""
        CREATE TABLE IF NOT EXISTS qa_gold (
          id                 BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
          assoc_id           BIGINT UNSIGNED DEFAULT NULL UNIQUE,  -- 来源 associations.id（guangdong 为 NULL）
          source_document_id BIGINT UNSIGNED,                      -- 关联的源文件 documents.id
          question           TEXT,
          answer             TEXT,                                 -- 「答：」后正文
          source_regulation  TEXT,                                 -- writtentext（依据的法规文号）
          answer_url         VARCHAR(512),
          aging              VARCHAR(32),
          effect_level       VARCHAR(32),
          raw                JSON,
          created_at         DATETIME DEFAULT CURRENT_TIMESTAMP,
          answer_type        VARCHAR(32),                          -- 题型分类(LLM标注)
          source             VARCHAR(32) NOT NULL DEFAULT 'fgk',   -- 来源渠道: fgk=全国政策问答 / guangdong=广东热点问答
          region             VARCHAR(64),                          -- 地方口径: NULL=全国 / 广东省 / 深圳市 等
          source_item_id     VARCHAR(128) UNIQUE                   -- 来源站内条目唯一ID(guangdong=content hash)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """)


def parse_qa_answer(html):
    """从 c100024 政策问答页提取「答：」后的正文。"""
    import parser as P
    o = P.parse_content(html)
    ch = o['content_html'] or ''
    txt = re.sub(r'<[^>]+>', '\n', ch)
    txt = re.sub(r'\n\s*\n+', '\n', txt).strip()
    m = re.search(r'答\s*[:：]\s*', txt)
    if not m:
        return txt[:800]  # 没找到「答：」，退回整段
    ans = txt[m.end():]
    for mark in ('【打印】', '【下载】', '关联解读', '关联文件', '中国政府网', '国家税务总局各省级'):
        i = ans.find(mark)
        if i > 0:
            ans = ans[:i]
            break
    return ans.strip()


def crawl_qa(limit=None):
    conn = pymysql.connect(**config.mysql_conn_kwargs(), autocommit=True)
    cur = conn.cursor()
    ensure_table(cur)
    cur.execute("""
        SELECT a.id, a.document_id, a.title, a.url, a.raw
        FROM associations a
        WHERE a.relation_type='policyQA'
          AND a.id NOT IN (SELECT assoc_id FROM qa_gold)
        ORDER BY a.id
    """)
    rows = cur.fetchall()
    if limit:
        rows = rows[:limit]
    print(f'[qa] 待爬答案 {len(rows)} 条')
    ok = fail = 0
    for assoc_id, doc_id, question, url, raw in rows:
        try:
            html = crawler.http_get(url)
            ans = parse_qa_answer(html)
            d = json.loads(raw) if raw else {}
            cur.execute("""
                INSERT INTO qa_gold (assoc_id, source_document_id, question, answer,
                                     source_regulation, answer_url, aging, effect_level, raw)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """, (assoc_id, doc_id, question, ans, d.get('writtentext'), url,
                  d.get('aging'), d.get('effectlevel'), raw))
            ok += 1
        except Exception as e:
            fail += 1
            print(f'  [fail] assoc={assoc_id}: {e}')
        time.sleep(config.REQUEST_DELAY)
    print(f'[qa done] ok={ok} fail={fail}')
    cur.close(); conn.close()


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=None)
    args = ap.parse_args()
    crawl_qa(args.limit)
