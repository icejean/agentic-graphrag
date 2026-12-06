"""重拆被 P1.5 分类 bug 误判的文档（用「只查 <p> 的旧分类」识别）。

split-only：跳过 pro 质检（质检是噪声且不参与构边），只做 flash 拆分+落库，速度快 2-3 倍。
"""
import sys
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from bs4 import BeautifulSoup

sys.path.insert(0, '.')
sys.stdout.reconfigure(line_buffering=True)
import pymysql
import config
import llm_split as LS
import llm_run

CN = '一二三四五六七八九十百零'


def _norm(t):
    return re.sub(r'\s+', '', t)


def classify_p_only(html):
    """只查 <p> 的旧分类（复现 P1.5 的原始 bug，用于识别误判文档）。"""
    soup = BeautifulSoup(html or '', 'html.parser')
    arc = soup.select_one('.arc_cont') or soup
    hc = ha = hn = False
    for p in arc.find_all('p'):
        raw = p.get_text(' ')
        if not raw.strip():
            continue
        t = _norm(raw.lstrip('\r\n\t '))
        if re.match(rf'^第[{CN}]+章', t):
            hc = True
        elif re.match(rf'^第[{CN}]+条', t):
            ha = True
        elif re.match(rf'^[{CN}]+、', t):
            hn = True
    if hc and ha and hn:
        return '混合'
    if hc and ha:
        return '章条型'
    if hc and hn:
        return '混合'
    if ha:
        return '条型'
    if hn:
        return '一二三型'
    return '无层级'


def split_only(did, retries=2):
    """拆分+落库，跳过质检。"""
    conn = pymysql.connect(**config.mysql_conn_kwargs(), autocommit=True)
    try:
        cur = conn.cursor()
        cur.execute('SELECT structure_type, content_html FROM documents WHERE id=%s', (did,))
        st, html = cur.fetchone()
        text = LS.clean_html(html)
        clauses = None
        for attempt in range(retries):
            try:
                resp = LS.call_llm(LS.SPLIT_PROMPT.format(text=text), model='deepseek-v4-flash')
                clauses = LS.parse_json_array(resp)
                if clauses is None:
                    raise ValueError('JSON 解析失败')
                clauses = llm_run.flatten_nodes(clauses)
                break
            except Exception:
                if attempt == retries - 1:
                    return did, 'split-fail'
                time.sleep(2)
        # 落库（两段式 id_map，parent_id 本地序号→全局）
        cur.execute('DELETE FROM clauses_llm WHERE document_id=%s', (did,))
        id_map = {}
        for c in clauses:
            cur.execute('INSERT INTO clauses_llm (document_id, depth, seq, content, parent_id) '
                        'VALUES (%s,%s,%s,%s,NULL)', (did, c.get('depth'), c.get('seq'), c.get('content')))
            id_map[c['id']] = cur.lastrowid
        for c in clauses:
            if c.get('parent_id') is not None:
                cur.execute('UPDATE clauses_llm SET parent_id=%s WHERE id=%s',
                            (id_map[c['parent_id']], id_map[c['id']]))
        cur.execute('INSERT INTO llm_split_status (document_id, status, node_count) VALUES (%s,%s,%s) '
                    'ON DUPLICATE KEY UPDATE status=%s, node_count=%s',
                    (did, 'done', len(clauses), 'done', len(clauses)))
        return did, 'ok'
    finally:
        conn.close()


def main():
    conn = pymysql.connect(**config.mysql_conn_kwargs())
    cur = conn.cursor()
    cur.execute("SELECT id, structure_type, content_html FROM documents WHERE structure_type != '无层级'")
    rows = cur.fetchall()
    cur.close(); conn.close()
    ids = [did for did, st, html in rows if classify_p_only(html) == '无层级']
    total = len(ids)
    print(f"[resplit] 待重拆 {total} 份，workers=6")
    ok = fail = 0
    with ThreadPoolExecutor(max_workers=6) as pool:
        futs = [pool.submit(split_only, did) for did in ids]
        for i, f in enumerate(as_completed(futs), 1):
            did, status = f.result()
            if status == 'ok':
                ok += 1
            else:
                fail += 1
            if i % 50 == 0:
                print(f"[resplit] {i}/{total} ok={ok} fail={fail}")
    print(f"[resplit-done] ok={ok} fail={fail}")


if __name__ == '__main__':
    main()
