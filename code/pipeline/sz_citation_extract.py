"""深圳正文文件引用抽取 + 解析 → 合成 inline_refs（与全国/广东同构）。

背景：深圳正文无内联 <a> 超链接，但正文文本有《…》文件引用交待。本脚本从正文抽《X》，
按「标题精确匹配 + 文号匹配」解析到 documents 表，落 inline_refs，使深圳与全国/广东同构，
后续 fill_refs.py（条级回填）+ build_graph.py（CITES 边）统一复用、不给深圳开分支。

安全：
  - 只 INSERT 深圳文档的 inline_refs 行（document_id → source=shenzhen），绝不碰全国/广东行；
  - 原 content_html 只读不写。回退 = DELETE FROM inline_refs WHERE document_id IN (SELECT id FROM documents WHERE source='shenzhen')。

粒度：文档级（document→document 边，按 source→target 去重）。条级（第Y条→target clause）由 fill_refs.py 顺带做。

与 gd_citation_extract.py 差异：
  - 源文档 source='guangdong' → 'shenzhen'；
  - wh2（文号索引）仍从 guangdong 的 raw_meta.doc_number 建（深圳→广东 文号兜底）；
    深圳自身 doc_number 为空（列表 .fwh 空），故深圳→深圳/全国 主要靠标题精确匹配。

用法：
  python3 sz_citation_extract.py [--limit N] [--apply]   # 默认 dry-run
"""
import sys
import re
import json
import pymysql

sys.path.insert(0, '.')
import config
import clause_parser as CP


def norm(s):
    """空白归一 + 全角括号转半角（标题/文号匹配口径）。"""
    s = (s or '').replace(' ', '').replace('　', '').replace(chr(12288), '')
    return s.translate(str.maketrans('（）〔〕', '()[]'))


def parse_wh(text):
    """从《X》后随文本抽文号（〔YYYY〕N号 / [YYYY]N号 / 令第N号 / 第N号）。"""
    m = re.search(r'[〔\[（(]\s*\d{4}\s*[〕\]）)]\s*\d+\s*号', text or '')
    if m:
        return norm(m.group(0))
    m = re.search(r'令\s*第\s*\d+\s*号', text or '')
    if m:
        return norm(m.group(0))
    m = re.search(r'第\s*\d+\s*号', text or '')
    if m:
        return norm(m.group(0))
    return None


def main(limit=None, apply=False):
    conn = pymysql.connect(**config.mysql_conn_kwargs(), autocommit=apply)
    cur = conn.cursor()

    # 1. 索引：标题（全表，含全国 fgk）+ 文号（广东 raw_meta.doc_number，深圳无文号）
    cur.execute("SELECT article_id, title, source, url, raw_meta FROM documents WHERE article_id IS NOT NULL")
    title2 = {}   # norm(title) -> (article_id, url)
    wh2 = {}      # norm(doc_number) -> (article_id, url)  （仅 guangdong）
    for aid, title, src, url, rm in cur.fetchall():
        t = norm(title)
        if t and t not in title2:
            title2[t] = (aid, url)
        if src == 'guangdong' and rm:
            try:
                dn = norm(json.loads(rm).get('doc_number'))
                if dn and dn not in wh2:
                    wh2[dn] = (aid, url)
            except Exception:
                pass

    # 2. 深圳文档
    cur.execute("SELECT id, content_html FROM documents WHERE source='shenzhen' ORDER BY id")
    sz = cur.fetchall()
    if limit:
        sz = sz[:limit]
    print(f"[extract] 处理 {len(sz)} 份深圳文档（标题索引 {len(title2)} / 文号索引 {len(wh2)}）")

    # 3. 抽取 + 解析（resolve-first：标题精确 → 文号兜底）
    cur.execute("""SELECT r.document_id, r.target_article_id FROM inline_refs r
                   JOIN documents d ON r.document_id=d.id WHERE d.source='shenzhen'""")
    seen = set(cur.fetchall())    # (document_id, target_article_id) 已存在，跳过
    rows = []                     # (document_id, ref_text, ref_context, target_article_id, target_url)
    mentions = resolved_title = resolved_wh = 0
    for did, html in sz:
        for line in CP.text_lines(html):
            for m in re.finditer(r'《([^》]+)》', line):
                mentions += 1
                t = m.group(1)
                tn = norm(t)
                aid = url = None
                hit = title2.get(tn)
                if hit:
                    aid, url = hit
                    resolved_title += 1
                else:
                    wh = parse_wh(line[m.end():m.end() + 60])
                    if wh and wh in wh2:
                        aid, url = wh2[wh]
                        resolved_wh += 1
                if not aid or (did, aid) in seen:
                    continue
                seen.add((did, aid))
                rows.append((did, '《' + t + '》', line, aid, url))

    print(f"[extract] 《…》提及 {mentions}，命中 {len(rows)} 个 source→target（标题 {resolved_title} + 文号 {resolved_wh}）")

    if not apply:
        print("[extract] dry-run，加 --apply 才落 inline_refs")
        for did, rt, ctx, aid, url in rows[:8]:
            print(f"  doc{did}  {rt[:32]}  -> aid {aid}")
        return

    # 4. 落库
    for did, rt, ctx, aid, url in rows:
        cur.execute("""INSERT INTO inline_refs
                       (document_id, ref_text, ref_context, target_article_id, target_url)
                       VALUES (%s,%s,%s,%s,%s)""",
                    (did, rt, ctx, aid, url))
    cur.close(); conn.close()
    print(f"[extract] 已插入 {len(rows)} 条 inline_refs")


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=None)
    ap.add_argument('--apply', action='store_true')
    args = ap.parse_args()
    main(limit=args.limit, apply=args.apply)
