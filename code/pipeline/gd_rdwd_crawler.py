"""广东热点问答(rdwd)爬虫：列表枚举 → 详情正文 → 拆问答 → 落 qa_gold(source='guangdong')。

来源：guangdong.chinatax.gov.cn「政策文件 > 热点问答」栏目（channelCodeName=rdwd）。
列表走 AJAX 端点 /gdtaxejs/common/search/{channelId}（_isJson=true），详情是静态 .shtml。

正文三种形态：
  1. 文字多问答（编号「1.xxx？」+ 答案段）→ 拆成单条 Q/A 落 qa_gold
  2. 图片长图（正文是 <hash>/images/*.png，问答在图里）→ 跳过，不爬
  3. 单条轻问答（叙事式、无编号）→ 整篇当一条 Q/A（question=标题，answer=正文）

幂等：按 source_item_id(=manuscriptId) 唯一，已爬的跳过；全量可重跑补新增。

用法：
  python3 gd_rdwd_crawler.py --list-only              # 只枚举文章清单，不抓详情
  python3 gd_rdwd_crawler.py --limit 20               # 试爬 20 篇
  python3 gd_rdwd_crawler.py                          # 全量 448 篇
"""
import argparse
import json
import re
import sys
import time
import urllib.request

import pymysql

sys.path.insert(0, '.')
sys.stdout.reconfigure(line_buffering=True)
import config

BASE = "https://guangdong.chinatax.gov.cn"
RDWD_CHANNEL_ID = "6461eb9f951d43799d6818f0fc26bbfb"
LIST_API = f"{BASE}/gdtaxejs/common/search/{RDWD_CHANNEL_ID}"
SOURCE = "guangdong"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}

# 广东地方口径线索（仅作 raw.local_hint 提示，region 列暂 NULL，后续 LLM 分类）
LOCAL_MARKERS = [
    "粤税通", "广东", "深圳", "珠海", "广州", "东莞", "佛山", "中山", "惠州", "江门",
    "肇庆", "汕头", "湛江", "茂名", "梅州", "汕尾", "河源", "阳江", "清远", "潮州",
    "揭阳", "云浮", "韶关", "横琴", "本省", "我省", "本市", "各市", "省级", "市级",
]

# 问题段识别：编号「1.xxx？」/「一、xxx？」 或 「问：xxx」
Q_NUM = re.compile(r"^(\d{1,2})[\.、．]\s*(.+[？?])$")
Q_CN_NUM = re.compile(r"^([一二三四五六七八九十]+)[、．]\s*(.+[？?])$")
Q_WEN = re.compile(r"^问\s*[:：]\s*(.+)$")
A_DA = re.compile(r"^答\s*[:：]\s*(.+)$", re.S)


def http_get(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    for attempt in range(config.RETRY_TIMES):
        try:
            return urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "replace")
        except Exception as e:
            if attempt == config.RETRY_TIMES - 1:
                raise
            time.sleep(config.RETRY_BACKOFF)
    raise RuntimeError("unreachable")


def resolve_url(u):
    u = (u or "").strip()
    if u.startswith("http"):
        return u
    u = re.sub(r"^(\.\./|\./)+", "", u)          # 去 ../../ 相对前缀
    return (BASE + "/" + u) if not u.startswith("/") else (BASE + u)


def list_all():
    """枚举全部文章（AJAX 端点，pageSize=50 翻页）。"""
    items, page = [], 1
    while True:
        url = (f"{LIST_API}?_pageSize=50&page={page}&_isAgg=true&_isJson=true"
               f"&_template=index&_rangeTimeGte=&_channelName=")
        d = json.loads(http_get(url))
        results = (d.get("data") or {}).get("results") or []
        if not results:
            break
        for r in results:
            items.append({
                "manuscript_id": r.get("manuscriptId"),
                "title": r.get("title") or "",
                "url": resolve_url(r.get("url")),
                "published_time": r.get("publishedTimeStr") or "",
                "channel": r.get("channelCodeName"),
            })
        total = (d.get("data") or {}).get("total", 0)
        if page * 50 >= total:
            break
        page += 1
        time.sleep(config.REQUEST_DELAY)
    return items


def parse_detail(html):
    """提取正文正文容器，返回 (paragraphs, content_images)。

    正文在自定义标签 <UCAPCONTENT>...</UCAPCONTENT> 里；图片型正文是
    <img src="<32位hex>/images/*.png">（相对路径，无 content_ 前缀、无前导斜杠）。
    """
    m = re.search(r"<UCAPCONTENT>(.*?)</UCAPCONTENT>", html, flags=re.S)
    if not m:  # 回退到 content div
        m = re.search(r'<div[^>]*id=["\']zoomcon["\'][^>]*>(.*?)</div>', html, flags=re.S)
    body = m.group(1) if m else html
    content_imgs = [i for i in re.findall(r'<img[^>]*src=["\']([^"\']+)["\']', body)
                    if re.search(r"[a-f0-9]{32}/images/", i)]
    paras = []
    for p in re.findall(r"<p[^>]*>(.*?)</p>", body, flags=re.S):
        txt = re.sub(r"<[^>]+>", "", p).strip()
        txt = re.sub(r"\s+", " ", txt)
        if txt:
            paras.append(txt)
    return paras, content_imgs


def split_qa(paras):
    """把段落拆成 (question, answer) 对。问题=编号/问： 开头；其余并入当前答案。"""
    qa, cur_q, cur_a = [], None, []
    for p in paras:
        m = Q_NUM.match(p) or Q_CN_NUM.match(p)
        if m:
            if cur_q is not None:
                qa.append((cur_q, "\n".join(cur_a).strip()))
            cur_q, cur_a = m.group(2).strip(), []
            continue
        m = Q_WEN.match(p)
        if m:
            if cur_q is not None:
                qa.append((cur_q, "\n".join(cur_a).strip()))
            cur_q, cur_a = m.group(1).strip(), []
            continue
        if cur_q is not None:
            m2 = A_DA.match(p)
            cur_a.append(m2.group(1).strip() if m2 else p)
    if cur_q is not None:
        qa.append((cur_q, "\n".join(cur_a).strip()))
    return qa


def local_hint(text):
    return any(mk in text for mk in LOCAL_MARKERS)


def ensure_table(cur):
    cur.execute("""
        CREATE TABLE IF NOT EXISTS qa_gold (
          id                 BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
          assoc_id           BIGINT UNSIGNED DEFAULT NULL UNIQUE,  -- fgk 全国政策问答
          source_document_id BIGINT UNSIGNED,
          question           TEXT,
          answer             TEXT,
          source_regulation  TEXT,
          answer_url         VARCHAR(512),
          aging              VARCHAR(32),
          effect_level       VARCHAR(32),
          raw                JSON,
          created_at         DATETIME DEFAULT CURRENT_TIMESTAMP,
          answer_type        VARCHAR(32),
          source             VARCHAR(32) NOT NULL DEFAULT 'fgk',
          region             VARCHAR(64),
          source_item_id     VARCHAR(128) UNIQUE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """)


def insert_qa(cur, item, question, answer, raw, idx):
    sid = f"{item['manuscript_id']}#{idx}"   # 一篇多问答 → 按序 #0/#1/... 保证唯一
    cur.execute("""
        INSERT INTO qa_gold (source, source_item_id, question, answer, answer_url, raw)
        VALUES (%s,%s,%s,%s,%s,%s)
    """, (SOURCE, sid, question, answer, item["url"], json.dumps(raw, ensure_ascii=False)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list-only", action="store_true", help="只枚举文章清单")
    ap.add_argument("--limit", type=int, default=None, help="试爬 N 篇")
    args = ap.parse_args()

    items = list_all()
    print(f"[list] 共 {len(items)} 篇文章")
    if args.limit:
        items = items[:args.limit]
    if args.list_only:
        for it in items:
            print(f"  {it['published_time']}  {it['title'][:50]}  {it['manuscript_id']}")
        return

    conn = pymysql.connect(**config.mysql_conn_kwargs(), autocommit=True)
    cur = conn.cursor()
    ensure_table(cur)
    cur.execute("SELECT source_item_id FROM qa_gold WHERE source=%s", (SOURCE,))
    done = {r[0].split("#")[0] for r in cur.fetchall()}   # 去 #idx 后缀，按文章粒度判重

    n_text = n_img = n_single = n_fail = n_ext = 0
    for it in items:
        if "guangdong.chinatax.gov.cn" not in it["url"]:
            n_ext += 1   # 外链（微信公众号 12366 即问即答）暂不爬
            continue
        mid = it["manuscript_id"]
        if mid in done:
            continue
        try:
            html = http_get(it["url"])
            paras, content_imgs = parse_detail(html)
            qa = split_qa(paras)
            body_text = "\n".join(paras)
            if content_imgs and not qa:
                n_img += 1   # 图片型：跳过，不爬
                print(f"[skip-img] {mid[:8]} 《{it['title'][:24]}》 {len(content_imgs)} 图")
            elif qa:
                for idx, (q, a) in enumerate(qa):
                    raw = {
                        "manuscript_id": mid, "title": it["title"],
                        "published_time": it["published_time"], "channel": it["channel"],
                        "local_hint": local_hint(body_text), "idx": idx,
                    }
                    insert_qa(cur, it, q, a, {**raw, "question": q, "answer": a}, idx)
                n_text += len(qa)
                print(f"[qa] {mid[:8]} 《{it['title'][:24]}》 → {len(qa)} 对")
            elif body_text:
                raw = {
                    "manuscript_id": mid, "title": it["title"],
                    "published_time": it["published_time"], "channel": it["channel"],
                    "local_hint": local_hint(body_text), "single_qa": True,
                }
                insert_qa(cur, it, it["title"], body_text, raw, 0)
                n_single += 1
                print(f"[single] {mid[:8]} 《{it['title'][:24]}》 整篇 {len(body_text)} 字")
        except Exception as e:
            n_fail += 1
            print(f"  [fail] {mid}: {str(e)[:100]}")
        time.sleep(config.REQUEST_DELAY)

    cur.close(); conn.close()
    print(f"[done] 文字Q&A={n_text} 对 | 图片型跳过={n_img} 篇 | 单条轻问答={n_single} 篇 | 外链跳过={n_ext} | 失败={n_fail}")


if __name__ == "__main__":
    main()
