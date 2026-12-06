"""深圳热点问答(rdwd)爬虫：静态列表 → 详情正文 → 拆问答 → LLM 精判 suitable → 落 qa_gold(source='shenzhen')。

来源：shenzhen.chinatax.gov.cn「政策文件 > 热点问答」栏目。
列表：静态分页 /sztax/zcwj/rdwd/common_list.shtml（第1页）+ common_list_{2..N}.shtml，
      createPageHTML(...,pageSize,...,total) 判停/算总页数；无 total 时靠 404 判停。
详情：/sztax/zcwj/rdwd/{YYYYMM}/{32位uuid}.shtml，正文 <UCAPCONTENT>。

正文形态（复用 gd_rdwd_crawler 的 split_qa，另剥问句「问：」前缀）：
  1. 每周聚合页「12366每周咨询热点（周区间）」：编号「1.问：…？答：…」多问答 → 拆成单条 Q/A
  2. 单条轻问答（标题=问句，正文多直接引条文转贴）→ 整篇当一条 Q/A（question=标题）
  3. 图片长图 → 跳过

入库前 LLM 精判 suitable（只判内容形态，不判 region/answer_type）：
  suitable=true  → qa_gold（source='shenzhen'，region/answer_type 留 NULL 待 classify_region/classify_qa_type 事后补）
  suitable=false → sz_rdwd_rejected.jsonl（留档，标准变了可重判不重爬）

幂等：按文章 uuid 判重（已进 qa_gold 的跳过），全量可重跑补新增。

用法（graphrag conda 环境）：
  python3 sz_rdwd_crawler.py --list-only             # 只枚举文章清单
  python3 sz_rdwd_crawler.py --dry-run --limit 5     # 全流程但不落库（验证拆分+精判）
  python3 sz_rdwd_crawler.py --limit 20              # 试爬 20 篇（真实入库）
  python3 sz_rdwd_crawler.py                         # 全量
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

import pymysql

sys.path.insert(0, '.')
sys.stdout.reconfigure(line_buffering=True)
import config

BASE = "https://shenzhen.chinatax.gov.cn"
RDWD_LIST = BASE + "/sztax/zcwj/rdwd/"
SOURCE = "shenzhen"
UA = {"User-Agent": config.UA}
REJECTED = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sz_rdwd_rejected.jsonl")

# 问题段识别（复用 gd）：编号「1.xxx？」/「一、xxx？」 或 「问：xxx」
Q_NUM = re.compile(r"^(\d{1,2})[\.、．]\s*(.+[？?])$")
Q_CN_NUM = re.compile(r"^([一二三四五六七八九十]+)[、．]\s*(.+[？?])$")
Q_WEN = re.compile(r"^问\s*[:：]\s*(.+)$")
A_DA = re.compile(r"^答\s*[:：]\s*(.+)$", re.S)

# 列表项：<li><h4><i></i><a href title>标题</a><span class="time">日期</span></h4></li>
ITEM = re.compile(
    r'<li><h4>.*?<a href="([^"]+)"\s+title="([^"]*)"[^>]*>.*?</a>'
    r'.*?<span class="time">([^<]*)</span>.*?</h4></li>',
    re.S)
DETAIL_HREF = re.compile(r'/([0-9a-f]{32})\.shtml$')


def is_foreign_title(title):
    """非中文标题（多语种翻译件：英/俄/日/法等），中文 KG 的 gold 不要。

    可靠信号：俄文西里尔、日文假名、无汉字（纯拉丁）。不靠拉丁字母计数——
    中文标题里嵌「APP/WEB/A107012/C表/D级」是合法的，不能误杀。
    """
    if re.search(r'[Ѐ-ӿ]', title):
        return True   # 俄（西里尔）
    if re.search(r'[぀-ヿ]', title):
        return True   # 日（假名，混在汉字里也能抓）
    if not re.search(r'[一-鿿]', title):
        return True   # 无汉字（英/法纯拉丁）
    return False


def http_get(url, timeout=30):
    req = urllib.request.Request(url, headers=UA)
    for attempt in range(config.RETRY_TIMES):
        try:
            return urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise  # 404 抛给 list_all 判停
            if attempt == config.RETRY_TIMES - 1:
                raise
            time.sleep(config.RETRY_BACKOFF * (attempt + 1))
        except Exception as e:
            if attempt == config.RETRY_TIMES - 1:
                raise
            time.sleep(config.RETRY_BACKOFF * (attempt + 1))
    raise RuntimeError("unreachable")


def list_all():
    """枚举全部文章：page1=common_list.shtml，pageN=common_list_{N}.shtml，404 判停。"""
    items, page, total = [], 1, None
    while True:
        url = RDWD_LIST + ("common_list.shtml" if page == 1 else f"common_list_{page}.shtml")
        try:
            html = http_get(url)
        except urllib.error.HTTPError:
            break  # 翻页到底
        if page == 1:
            m = re.search(r"createPageHTML\([^)]*,(\d+)\)", html)
            if m:
                total = int(m.group(1))
        found = parse_list(html)
        if not found:
            break
        items.extend(found)
        if total is not None and len(items) >= total:
            break
        page += 1
        time.sleep(config.REQUEST_DELAY)
    return items


def parse_list(html):
    """从列表 HTML 抽 (url, title, uuid, pubdate)。"""
    out = []
    for href, title, date in ITEM.findall(html):
        m = DETAIL_HREF.search(href)
        if not m:
            continue
        out.append({
            "uuid": m.group(1),
            "title": title.strip(),
            "url": href if href.startswith("http") else BASE + href,
            "pubdate": date.strip(),
        })
    return out


def parse_detail(html):
    """同 gd_rdwd_crawler：UCAPCONTENT → (paragraphs, content_images)。"""
    m = re.search(r"<UCAPCONTENT>(.*?)</UCAPCONTENT>", html, flags=re.S)
    if not m:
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
    """同 gd，另剥掉问句里的「问：」前缀。"""
    qa, cur_q, cur_a = [], None, []
    for p in paras:
        m = Q_NUM.match(p) or Q_CN_NUM.match(p)
        if m:
            if cur_q is not None:
                qa.append((cur_q, "\n".join(cur_a).strip()))
            cur_q = re.sub(r"^问\s*[:：]\s*", "", m.group(2)).strip()
            cur_a = []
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


# ---------- LLM 精判 ----------

_OPENCLAW = '/home/ubuntu/.openclaw/openclaw.json'
_MODEL = 'deepseek-v4-flash'


def _load_deepseek():
    return json.load(open(_OPENCLAW))['models']['providers']['deepseek']


def call_llm(prompt, retries=3):
    cfg = _load_deepseek()
    url = cfg['baseUrl'].rstrip('/') + '/v1/chat/completions'
    body = {'model': _MODEL, 'messages': [{'role': 'user', 'content': prompt}]}
    if 'v4' in _MODEL:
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


JUDGE_PROMPT = """你是税收政策问答的质量分类器。判断这条问答是否适合作为评测 gold（用于检验知识图谱检索+回答能力）。

不适合（false）：
- 答案是「直接转贴条文」——把某份法规/公告/办法的条文逐字贴出，没有把规定转译、归纳、适用到所问的具体情境；
- 或只是列出条文编号（「见XX公告第X条」）而无实质回答。

适合（true）：
- 答案在引用条文之外，做了复述/归纳/适用/判断，能独立回答「问的是什么」（含「因此 / 需区分情形 / 若…则 / 应…」这类综合结论）。

只输出 true 或 false，不要解释、不要标点、不要引号、不要换行。

问题：{question}
答案：{answer}"""


def judge_suitable(question, answer):
    out = call_llm(JUDGE_PROMPT.format(question=question, answer=(answer or '')[:800]))
    low = (out or '').strip().strip('`"\'\n。.，,').lower()
    if low in ('true', '是', '适合', '合适', 'yes', '1', '适合做gold'):
        return True
    if low in ('false', '否', '不适合', '不合适', 'no', '0', '不适合做gold'):
        return False
    return None


# ---------- 落库 ----------

def ensure_table(cur):
    cur.execute("""
        CREATE TABLE IF NOT EXISTS qa_gold (
          id                 BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
          assoc_id           BIGINT UNSIGNED DEFAULT NULL UNIQUE,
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
    sid = f"{item['uuid']}#{idx}"   # 一篇多问答 → 按序 #0/#1/... 保证唯一
    cur.execute("""
        INSERT INTO qa_gold (source, source_item_id, question, answer, answer_url, raw)
        VALUES (%s,%s,%s,%s,%s,%s)
    """, (SOURCE, sid, question, answer, item["url"], json.dumps(raw, ensure_ascii=False)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--list-only", action="store_true", help="只枚举文章清单")
    ap.add_argument("--limit", type=int, default=None, help="试爬 N 篇")
    ap.add_argument("--dry-run", action="store_true", help="全流程但不落库（验证拆分+精判）")
    args = ap.parse_args()

    items = list_all()
    raw_total = len(items)
    foreign = [i for i in items if is_foreign_title(i["title"])]
    items = [i for i in items if not is_foreign_title(i["title"])]
    print(f"[list] 共 {raw_total} 篇（排除非中文翻译件 {len(foreign)} → 处理 {len(items)}）")
    if args.limit:
        items = items[:args.limit]
    if args.list_only:
        for it in items:
            print(f"  {it['pubdate']}  {it['uuid'][:8]}  {it['title'][:50]}")
        return

    conn = pymysql.connect(**config.mysql_conn_kwargs(), autocommit=True)
    cur = conn.cursor()
    ensure_table(cur)
    cur.execute("SELECT source_item_id FROM qa_gold WHERE source=%s", (SOURCE,))
    done = {r[0].split("#")[0] for r in cur.fetchall()}   # 按文章 uuid 判重
    # 已拒绝的（JSONL）也计入 done，避免部分失败重跑时对整篇被拒的文章重复追加
    if os.path.exists(REJECTED):
        with open(REJECTED, encoding="utf-8") as f:
            for line in f:
                try:
                    done.add(json.loads(line.strip())["source_item_id"].split("#")[0])
                except Exception:
                    pass

    n_ok = n_rej = n_img = n_fail = 0
    for it in items:
        if it["uuid"] in done:
            continue
        try:
            html = http_get(it["url"])
            paras, content_imgs = parse_detail(html)
            qa = split_qa(paras)
            body_text = "\n".join(paras)
            if content_imgs and not qa:
                n_img += 1
                print(f"[skip-img] {it['uuid'][:8]} 《{it['title'][:24]}》 {len(content_imgs)} 图")
                continue
            elif qa:
                candidates = qa
            elif body_text:
                candidates = [(it["title"], body_text)]
            else:
                continue  # 空正文
            for idx, (q, a) in enumerate(candidates):
                verdict = judge_suitable(q, a)
                if args.dry_run:
                    print(f"[dry] {it['uuid'][:8]}#{idx} suitable={verdict}  《{q[:32]}》")
                    continue
                raw = {"uuid": it["uuid"], "title": it["title"], "pubdate": it["pubdate"],
                       "idx": idx, "question": q, "answer": a}
                if verdict is True:
                    insert_qa(cur, it, q, a, raw, idx)
                    n_ok += 1
                else:
                    with open(REJECTED, "a", encoding="utf-8") as f:
                        f.write(json.dumps({
                            "source_item_id": f"{it['uuid']}#{idx}",
                            "question": q, "answer": a, "title": it["title"],
                            "url": it["url"], "pubdate": it["pubdate"],
                            "reason": "unsuitable" if verdict is False else "unparseable",
                        }, ensure_ascii=False) + "\n")
                    n_rej += 1
                time.sleep(0.1)
        except Exception as e:
            n_fail += 1
            print(f"  [fail] {it['uuid']}: {str(e)[:100]}")
        time.sleep(config.REQUEST_DELAY)

    cur.close(); conn.close()
    print(f"[done] 入库={n_ok} 拒绝={n_rej} 图片跳过={n_img} 失败={n_fail}")


if __name__ == '__main__':
    main()
