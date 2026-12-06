"""深圳地方税收法规爬虫：POST 法规库列表 → 分页 → 正文+附件+内联解读 → 落库。

与 gd_crawler.py 差异：
  - 单频道（地方政策法规，channelId 固定），无导航树；
  - 列表 POST /sztaxapp/fgk/list（字段同广东 policy_list.jsp，pageSize=10）；
  - 详情 /sztax/zcwj/zcfgk/dfzcfgk/{YYYYMM}/{uuid}.shtml；
  - source='shenzhen'、region='深圳市'、level='市级'。

原则：幂等（source+article_id 唯一，断点续爬）；全国性文件不爬（总局 8866 跳过）。

用法：
  python3 sz_crawler.py --list-only    # 只枚举清单
  python3 sz_crawler.py --limit 5      # 试爬 5 份
  python3 sz_crawler.py                # 全量 67 篇
"""
import argparse
import http.cookiejar
import json
import re
import sys
import time
import urllib.parse
import urllib.request

import pymysql

sys.path.insert(0, '.')
sys.stdout.reconfigure(line_buffering=True)
import config
import sz_parser as S

SZ_BASE = "https://shenzhen.chinatax.gov.cn"
SZ_LIST = "https://shenzhen.chinatax.gov.cn/sztaxapp/fgk/list"
SOURCE = "shenzhen"
REGION = "深圳市"
LEVEL = "市级"
CHANNEL_NAME = "地方政策法规"
CHANNEL_ID = "7d7b5f11231f414692cb26468ee14751"

_OPENER = None


def _opener():
    global _OPENER
    if _OPENER is None:
        cj = http.cookiejar.CookieJar()
        _OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    return _OPENER


def _req(method, url, data=None, timeout=30):
    headers = {
        'User-Agent': config.UA,
        'Referer': SZ_LIST,
    }
    body = None
    if data is not None:
        body = urllib.parse.urlencode(data).encode()
        headers['Content-Type'] = 'application/x-www-form-urlencoded; charset=UTF-8'
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    last = None
    for attempt in range(config.RETRY_TIMES):
        try:
            with _opener().open(req, timeout=timeout) as r:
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

def list_page(page, size=10):
    return http_post(SZ_LIST, {
        'pageNo': page, 'pageSize': size, 'display': 'none', 'displayval': 'none',
        'taxType': '', 'channelId': CHANNEL_ID, 'showItem': '',
        'title': '', 'wordType': '', 'yearType': '', 'publishOrg': '',
        'beginDate': '', 'endDate': '', 'contentKey': '', 'pagination_input': page,
    })


def parse_list(html):
    """从列表 HTML 抽 total 和 items（li.clearfix → .title a / .fwh / .fwrq）。"""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, 'html.parser')
    total = None
    m = re.search(r'共\s*(\d+)\s*篇', html)
    if m:
        total = int(m.group(1))
    items = []
    for li in soup.select('li.clearfix'):
        a = li.select_one('span.title a')
        if not a:
            continue
        href = a.get('href')
        if not href:
            continue
        fwh = li.select_one('.fwh')
        fwrq = li.select_one('.fwrq')
        doc_number = ((fwh.get('title') or fwh.get_text(' ', strip=True)).strip() or None) if fwh else None
        items.append({
            'article_id': S.article_id_from_url(href),
            'title': a.get('title') or a.get_text(' ', strip=True),
            'url': urllib.parse.urljoin(SZ_BASE, href),
            'doc_number': doc_number,
            'publish_date': fwrq.get_text(' ', strip=True).strip() if fwrq else None,
            'channel_code': S.channel_code_from_path(href),
        })
    return total, items


# ---------- 落库 ----------

def _conn():
    return pymysql.connect(**config.mysql_conn_kwargs(), autocommit=True)


def upsert_document(cur, item):
    cur.execute(
        """INSERT INTO documents
           (source, article_id, title, channel_code, channel_name, region, level,
            publish_date, url, raw_meta, in_graph)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,0)
           ON DUPLICATE KEY UPDATE
             title=VALUES(title), channel_name=VALUES(channel_name), region=VALUES(region),
             level=VALUES(level), publish_date=VALUES(publish_date),
             url=VALUES(url), raw_meta=VALUES(raw_meta)""",
        (SOURCE, item['article_id'], item['title'], item['channel_code'],
         item['channel_name'], item['region'], item['level'],
         item['publish_date'], item['url'], json.dumps(item['raw_meta'], ensure_ascii=False)))
    cur.execute("SELECT id FROM documents WHERE source=%s AND article_id=%s",
                (SOURCE, item['article_id']))
    return cur.fetchone()[0]


def update_content(cur, doc_id, content):
    # 内容变化才重置 in_graph=0（触发增量重处理）；未变保持 in_graph 不动
    cur.execute("SELECT content_html FROM documents WHERE id=%s", (doc_id,))
    old_html = cur.fetchone()[0]
    reset = (old_html != content['content_html'])
    if reset:
        cur.execute("UPDATE documents SET effect_level=%s, content_html=%s, in_graph=0 WHERE id=%s",
                    (content['effect_level'], content['content_html'], doc_id))
    else:
        cur.execute("UPDATE documents SET effect_level=%s, content_html=%s WHERE id=%s",
                    (content['effect_level'], content['content_html'], doc_id))


def insert_attachments(cur, doc_id, atts):
    for a in atts:
        cur.execute("""INSERT IGNORE INTO attachments (document_id, filename, url, file_type)
                       VALUES (%s,%s,%s,%s)""",
                    (doc_id, a['filename'], a['url'], a['file_type']))


def upsert_interpretation(cur, interp):
    cur.execute(
        """INSERT INTO interpretations (source, article_id, title, channel_code, url, region, level, in_graph)
           VALUES (%s,%s,%s,%s,%s,%s,%s,0)
           ON DUPLICATE KEY UPDATE title=VALUES(title), url=VALUES(url),
             region=VALUES(region), level=VALUES(level)""",
        (SOURCE, interp['article_id'], interp['title'], 'zcjd',
         interp['url'], REGION, LEVEL))
    cur.execute("SELECT id FROM interpretations WHERE source=%s AND article_id=%s",
                (SOURCE, interp['article_id']))
    return cur.fetchone()[0]


def insert_related_interpretation(cur, doc_id, interp_id, interp):
    cur.execute("""INSERT IGNORE INTO related_interpretations
                   (document_id, title, url, article_id, interpretation_id)
                   VALUES (%s,%s,%s,%s,%s)""",
                (doc_id, interp['title'], interp['url'], interp['article_id'], interp_id))


def _already_crawled(cur, doc_id):
    cur.execute("SELECT content_html IS NOT NULL FROM documents WHERE id=%s", (doc_id,))
    return bool(cur.fetchone()[0])


# ---------- 主流程 ----------

def fetch_interpretations(cur, doc_id, content):
    """抓取文档内联「政策解读」，落 interpretations + related_interpretations。"""
    for interp in content['interpretations']:
        if not interp['article_id']:
            continue
        iid = upsert_interpretation(cur, interp)
        insert_related_interpretation(cur, doc_id, iid, interp)
        cur.execute("SELECT content_html FROM interpretations WHERE id=%s", (iid,))
        if cur.fetchone()[0] is None:
            try:
                ihtml = http_get(interp['url'])
                icontent = S.parse_content(ihtml, interp['url'], interp['article_id'])
                cur.execute("UPDATE interpretations SET content_html=%s WHERE id=%s",
                            (icontent['content_html'], iid))
            except Exception:
                pass  # 解读正文抓取失败不阻塞主文档


def crawl_item(cur, it):
    """单份文档：列表条目已 upsert，这里抓正文+附件+内联解读。"""
    doc_id = upsert_document(cur, it)
    if _already_crawled(cur, doc_id):
        return doc_id, 'skip'
    content = S.parse_content(http_get(it['url']), it['url'], it['article_id'])
    if content['article_id'] is None:
        content['article_id'] = it['article_id']
    update_content(cur, doc_id, content)
    insert_attachments(cur, doc_id, content['attachments'])
    fetch_interpretations(cur, doc_id, content)
    return doc_id, 'ok'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--list-only', action='store_true', help='只枚举清单')
    ap.add_argument('--limit', type=int, default=None, help='总条数上限（试爬用）')
    args = ap.parse_args()

    total, page1 = parse_list(list_page(1))
    if not total:
        print("[list] 列表为空或解析失败，中止")
        return
    total_pages = (total + 9) // 10
    print(f"[list] {CHANNEL_NAME} 共 {total} 篇 / {total_pages} 页")

    if args.list_only:
        for p in range(1, total_pages + 1):
            its = page1 if p == 1 else parse_list(list_page(p))[1]
            for it in its:
                print(f"  {it['publish_date']}  {it['article_id']}  {it['title'][:50]}")
        return

    conn = _conn()
    cur = conn.cursor()
    ok = skip = fail = 0
    remaining = args.limit
    for p in range(1, total_pages + 1):
        its = page1 if p == 1 else parse_list(list_page(p))[1]
        for it in its:
            if not it['article_id']:
                continue
            it.update({'channel_name': CHANNEL_NAME, 'region': REGION, 'level': LEVEL,
                       'raw_meta': {'category': CHANNEL_NAME, 'region': REGION,
                                    'doc_number': it.get('doc_number'), 'publish_date': it.get('publish_date'),
                                    'title': it.get('title'), 'url': it.get('url')}})
            try:
                _, st = crawl_item(cur, it)
                if st == 'ok':
                    ok += 1
                else:
                    skip += 1
            except Exception as e:
                fail += 1
                print(f"[fail] {it['article_id']} {e}")
            if remaining is not None and ok >= remaining:
                print(f"[stop] 已达 limit={remaining}")
                cur.close(); conn.close()
                return
            if (ok + skip + fail) % 10 == 0:
                print(f"[prog] {ok + skip + fail}/{total} ok={ok} skip={skip} fail={fail}", flush=True)
            time.sleep(config.REQUEST_DELAY)
        time.sleep(config.REQUEST_DELAY)
    cur.execute("SELECT COUNT(*) FROM documents WHERE source=%s", (SOURCE,))
    n_doc = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM interpretations WHERE source=%s", (SOURCE,))
    n_interp = cur.fetchone()[0]
    cur.close(); conn.close()
    print(f"[sz-done] 本批 ok={ok} skip={skip} fail={fail}；库里深圳文档 {n_doc}、解读 {n_interp}")


if __name__ == '__main__':
    main()
