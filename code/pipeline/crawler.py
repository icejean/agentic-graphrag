"""税收法规库爬虫：列表 → 正文 → 关联 → 落库。

用法：
  python3 crawler.py --channel c100012 --limit 5       # 试爬 5 份
  python3 crawler.py --channel c100012                  # 全量爬该频道
  python3 crawler.py --article 5253359 c100012          # 单份调试

原则：P1 只存 raw，粒度/层级列不填；幂等（article_id 唯一，断点续爬）。
"""
import argparse
import json
import re
import sys
import time
import urllib.parse
import urllib.request

import pymysql

sys.path.insert(0, '.')
sys.stdout.reconfigure(line_buffering=True)  # 日志实时刷，避免重定向缓冲看不到进度
import config
import parser as P


# ---------- HTTP ----------

def _req(method, url, data=None, timeout=30):
    headers = {
        'User-Agent': config.UA,
        'Referer': config.FGK_BASE + '/',
        'X-Requested-With': 'XMLHttpRequest',
    }
    body = None
    if data is not None:
        body = urllib.parse.urlencode(data).encode()
        headers['Content-Type'] = 'application/x-www-form-urlencoded; charset=UTF-8'
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    last = None
    for attempt in range(config.RETRY_TIMES):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read().decode('utf-8', 'replace')
        except Exception as e:
            last = e
            time.sleep(config.RETRY_BACKOFF * (attempt + 1))
    raise last


def http_get(url, **kw):
    return _req('GET', url, **kw)


def http_post(url, data):
    return _req('POST', url, data=data)


# ---------- 列表 ----------

def list_files(channel_id, page, size=config.PAGE_SIZE):
    """返回 (total, items)。item 含 title/sub_title/channel/url/article_id。"""
    j = http_post(config.LIST_API, {
        'codeId': '', 'channelId': channel_id, 'page': page, 'size': size,
    })
    d = json.loads(j)
    data = d['results']['data']
    items = []
    for it in data['results']:
        url = it.get('url') or ''
        path = re.sub(r'^https?://[^/]+', '', url)
        items.append({
            'article_id': P._article_id_from_url(url),
            'title': it.get('title') or '',
            'sub_title': it.get('subTitleHtml') or '',
            'channel_code': re.search(r'/zcfgk/(c\d+)/', path).group(1) if re.search(r'/zcfgk/(c\d+)/', path) else None,
            'channel_name': it.get('channelName') or '',
            'url': config.FGK_BASE + path,
            'publish_date': it.get('publishedTimeStr') or '',
            'raw_meta': it,
        })
    return int(data['total']), items


def list_all_files(channel_id, limit=None):
    """分页取全部，返回 items 列表。"""
    total, page1 = list_files(channel_id, 1)
    items = list(page1)
    total_pages = (total + config.PAGE_SIZE - 1) // config.PAGE_SIZE
    print(f'[list] 频道 total={total}, 页数={total_pages}')
    for p in range(2, total_pages + 1):
        _, its = list_files(channel_id, p)
        items.extend(its)
        if limit and len(items) >= limit:
            break
        time.sleep(config.REQUEST_DELAY)
    return items[:limit] if limit else items


# ---------- 正文 + 关联 ----------

def fetch_content(url):
    """返回 parse_content 的 dict。"""
    html = http_get(url)
    return P.parse_content(html)


def fetch_associations(article_id):
    """返回 [{relation_type, title, url, article_id, raw}, ...]。"""
    j = http_post(config.ASSOC_API, {'id': article_id})
    d = json.loads(j)
    res = d.get('results', {}).get('data', {}).get('results', [])
    out = []
    if len(res) >= 2:
        g = res[1]
        for key in ('policyDocument', 'policyInterpretation', 'policyQA', 'policyGuidance'):
            for v in g.get(key) or []:
                url = v.get('url') or ''
                path = re.sub(r'^https?://[^/]+', '', url)
                out.append({
                    'relation_type': key,
                    'title': v.get('title') or '',
                    'url': (config.FGK_BASE + path) if path.startswith('/') else url,
                    'article_id': P._article_id_from_url(url),
                    'raw': v,
                })
    return out


# ---------- 落库 ----------

def _conn():
    return pymysql.connect(**config.mysql_conn_kwargs(), autocommit=True)


def upsert_document(cur, item):
    cur.execute(
        """INSERT INTO documents (article_id, title, sub_title, channel_code, channel_name,
           publish_date, url, raw_meta, in_graph)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,0)
           ON DUPLICATE KEY UPDATE title=VALUES(title), channel_name=VALUES(channel_name),
           publish_date=VALUES(publish_date), url=VALUES(url), raw_meta=VALUES(raw_meta)""",
        (item['article_id'], item['title'], item['sub_title'], item['channel_code'],
         item['channel_name'], item['publish_date'], item['url'], json.dumps(item['raw_meta'], ensure_ascii=False)))
    cur.execute("SELECT id FROM documents WHERE article_id=%s", (item['article_id'],))
    return cur.fetchone()[0]


def update_content(cur, doc_id, content):
    # 内容变化才重置 in_graph=0（触发增量重处理）；未变保持 in_graph 不动
    cur.execute("SELECT content_html FROM documents WHERE id=%s", (doc_id,))
    old_html = cur.fetchone()[0]
    reset = (old_html != content['content_html'])
    if reset:
        cur.execute("UPDATE documents SET effect_level=%s, issue_date=%s, content_html=%s, in_graph=0 WHERE id=%s",
                    (content['effect_level'], content['issue_date'], content['content_html'], doc_id))
    else:
        cur.execute("UPDATE documents SET effect_level=%s, issue_date=%s, content_html=%s WHERE id=%s",
                    (content['effect_level'], content['issue_date'], content['content_html'], doc_id))


def insert_inline_refs(cur, doc_id, refs):
    for r in refs:
        cur.execute(
            """INSERT IGNORE INTO inline_refs
               (document_id, ref_text, ref_context, target_url, target_article_id, position)
               VALUES (%s,%s,%s,%s,%s,%s)""",
            (doc_id, r['ref_text'], r['ref_context'], r['target_url'],
             r['target_article_id'], r['position']))


def insert_attachments(cur, doc_id, atts):
    for a in atts:
        cur.execute(
            """INSERT IGNORE INTO attachments (document_id, filename, url, file_type)
               VALUES (%s,%s,%s,%s)""",
            (doc_id, a['filename'], a['url'], a['file_type']))


def insert_associations(cur, doc_id, assocs):
    for a in assocs:
        cur.execute(
            """INSERT IGNORE INTO associations
               (document_id, relation_type, title, url, article_id, raw)
               VALUES (%s,%s,%s,%s,%s,%s)""",
            (doc_id, a['relation_type'], a['title'], a['url'],
             a['article_id'], json.dumps(a['raw'], ensure_ascii=False)))


def _already_crawled(cur, doc_id):
    cur.execute("SELECT content_html IS NOT NULL FROM documents WHERE id=%s", (doc_id,))
    return bool(cur.fetchone()[0])


# ---------- 主流程 ----------

def crawl_one(cur, article_id, channel_code):
    url = f"{config.FGK_BASE}/zcfgk/{channel_code}/c{article_id}/content.html"
    content = fetch_content(url)
    item = {
        'article_id': content['article_id'] or article_id,
        'title': '', 'sub_title': '', 'channel_code': channel_code,
        'channel_name': '', 'publish_date': '', 'url': url, 'raw_meta': {},
    }
    doc_id = upsert_document(cur, item)
    update_content(cur, doc_id, content)
    insert_inline_refs(cur, doc_id, content['inline_refs'])
    insert_attachments(cur, doc_id, content['attachments'])
    assocs = fetch_associations(item['article_id'])
    insert_associations(cur, doc_id, assocs)
    return doc_id, content, assocs


def crawl_channel(channel_code, limit=None, resume=True):
    channel_id = config.CHANNELS[channel_code]
    items = list_all_files(channel_id, limit=limit)
    conn = _conn()
    cur = conn.cursor()
    ok = skip = fail = 0
    fails = []
    for i, it in enumerate(items, 1):
        if not it['article_id']:
            continue
        try:
            doc_id = upsert_document(cur, it)
            if resume and _already_crawled(cur, doc_id):
                skip += 1
                continue
            content = fetch_content(it['url'])
            if content['article_id'] is None:
                content['article_id'] = it['article_id']
            update_content(cur, doc_id, content)
            insert_inline_refs(cur, doc_id, content['inline_refs'])
            insert_attachments(cur, doc_id, content['attachments'])
            assocs = fetch_associations(it['article_id'])
            insert_associations(cur, doc_id, assocs)
            ok += 1
        except Exception as e:
            fail += 1
            fails.append((it['article_id'], str(e)))
        if i % 10 == 0:
            print(f'[crawl] {i}/{len(items)} ok={ok} skip={skip} fail={fail}')
        time.sleep(config.REQUEST_DELAY)
    print(f'[done] ok={ok} skip={skip} fail={fail}')
    if fails:
        print('[fails]', fails[:20])
    cur.close(); conn.close()


def crawl_all():
    """爬所有子频道（跳过 c100006 聚合频道；已爬的靠 resume 跳过）。"""
    for code in config.CHANNELS:
        if code == 'c100006':
            continue
        print(f'\n===== 频道 {code} =====')
        crawl_channel(code)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--channel', default='c100012')
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--limit', type=int, default=None)
    ap.add_argument('--article', nargs=2, metavar=('ARTICLE_ID', 'CHANNEL'), default=None)
    ap.add_argument('--no-resume', action='store_true')
    args = ap.parse_args()

    if args.article:
        conn = _conn(); cur = conn.cursor()
        doc_id, content, assocs = crawl_one(cur, args.article[0], args.article[1])
        print('doc_id=', doc_id)
        print('effect_level=', content['effect_level'], '| issue_date=', content['issue_date'])
        print('inline_refs=', len(content['inline_refs']), '| attachments=', len(content['attachments']), '| assocs=', len(assocs))
        cur.close(); conn.close()
    elif args.all:
        crawl_all()
    else:
        crawl_channel(args.channel, limit=args.limit, resume=not args.no_resume)
