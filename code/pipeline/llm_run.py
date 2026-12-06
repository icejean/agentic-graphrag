"""LLM 拆分+质检+落库（spike 迭代与全量通用）。

用法：
  python3 llm_run.py --limit 100 --workers 6            # spike
  python3 llm_run.py --all --workers 4 --reset          # 全量（重跑，清旧结果）
"""
import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

import pymysql

sys.path.insert(0, '.')
sys.stdout.reconfigure(line_buffering=True)
import config
import llm_split as LS
import llm_check as LC

def ensure_tables(cur):
    cur.execute('''CREATE TABLE IF NOT EXISTS clauses_llm (
        id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
        document_id BIGINT UNSIGNED NOT NULL,
        depth INT, seq VARCHAR(64), content TEXT,
        parent_id BIGINT UNSIGNED NULL,
        KEY idx_llm_doc (document_id)) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4''')
    cur.execute('''CREATE TABLE IF NOT EXISTS llm_split_status (
        document_id BIGINT UNSIGNED PRIMARY KEY, status VARCHAR(16), node_count INT,
        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4''')
    cur.execute('''CREATE TABLE IF NOT EXISTS llm_check_status (
        document_id BIGINT UNSIGNED PRIMARY KEY, status VARCHAR(16), problems JSON,
        updated_at DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
    ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4''')


def flatten_nodes(nodes, parent_id=None, depth=1, result=None):
    """把 LLM 返回的嵌套 JSON 展平，补充 id / parent_id / depth（后处理）。

    id / parent_id 是文档内**本地 0 基序号**（前序展开序），只作中间表示；
    落库时由 process_one 经 id_map 映射回 clauses_llm 全局自增 id。
    """
    if result is None:
        result = []
    for n in nodes or []:
        nid = len(result)
        result.append({'id': nid, 'seq': n.get('seq'), 'content': n.get('content'),
                       'parent_id': parent_id, 'depth': depth})
        flatten_nodes(n.get('children'), parent_id=nid, depth=depth + 1, result=result)
    return result


def process_one(did, model_split='deepseek-v4-flash', model_check='deepseek-v4-pro', retries=2):
    conn = pymysql.connect(**config.mysql_conn_kwargs(), autocommit=True)
    try:
        cur = conn.cursor()
        cur.execute('SELECT structure_type, content_html FROM documents WHERE id=%s', (did,))
        st, html = cur.fetchone()
        text = LS.clean_html(html)
        # 拆分
        for attempt in range(retries):
            try:
                resp = LS.call_llm(LS.SPLIT_PROMPT.format(text=text), model=model_split)
                clauses = LS.parse_json_array(resp)
                if clauses is None:
                    raise ValueError('JSON 解析失败')
                clauses = flatten_nodes(clauses)
                break
            except Exception as e:
                if attempt == retries - 1:
                    cur.execute('INSERT INTO llm_split_status (document_id, status) VALUES (%s,%s) '
                                'ON DUPLICATE KEY UPDATE status=%s', (did, 'failed', 'failed'))
                    return (did, st, 'split-fail', 0, [])
                time.sleep(2)
        # 落拆分结果（parent_id 先置 NULL，再按 local→global 映射回填，避免存 flatten 本地序号）
        cur.execute('DELETE FROM clauses_llm WHERE document_id=%s', (did,))
        id_map = {}  # flatten 本地序号 -> clauses_llm 全局自增 id
        for c in clauses:
            cur.execute('INSERT INTO clauses_llm (document_id, depth, seq, content, parent_id) '
                        'VALUES (%s,%s,%s,%s,NULL)',
                        (did, c.get('depth'), c.get('seq'), c.get('content')))
            id_map[c['id']] = cur.lastrowid
        for c in clauses:
            if c.get('parent_id') is not None:
                cur.execute('UPDATE clauses_llm SET parent_id=%s WHERE id=%s',
                            (id_map[c['parent_id']], id_map[c['id']]))
        cur.execute('INSERT INTO llm_split_status (document_id, status, node_count) VALUES (%s,%s,%s) '
                    'ON DUPLICATE KEY UPDATE status=%s, node_count=%s',
                    (did, 'done', len(clauses), 'done', len(clauses)))
        # 质检
        result = None
        for attempt in range(retries):
            try:
                resp = LC.call_llm(LC.build_prompt(text, clauses), model=model_check)
                result = LC.parse_llm_response(resp)
                if result.get('ok') in (True, False):
                    break
                result = None
            except Exception:
                time.sleep(2)
        if result is None:
            cur.execute('INSERT INTO llm_check_status (document_id, status) VALUES (%s,%s) '
                        'ON DUPLICATE KEY UPDATE status=%s', (did, 'error', 'error'))
            return (did, st, 'check-fail', 0, [])
        if result.get('ok') is True:
            cur.execute('INSERT INTO llm_check_status (document_id, status, problems) VALUES (%s,%s,NULL) '
                        'ON DUPLICATE KEY UPDATE status=%s, problems=NULL', (did, 'ok', 'ok'))
            return (did, st, 'ok', 0, [])
        probs = result.get('problems', [])
        cur.execute('INSERT INTO llm_check_status (document_id, status, problems) VALUES (%s,%s,%s) '
                    'ON DUPLICATE KEY UPDATE status=%s, problems=%s',
                    (did, 'problems', json.dumps(probs, ensure_ascii=False),
                     'problems', json.dumps(probs, ensure_ascii=False)))
        return (did, st, 'problems', len(probs), probs)
    finally:
        conn.close()


def main(limit=None, workers=4, all_docs=False, reset=False, include_nolevel=False, only_new=False):
    conn = pymysql.connect(**config.mysql_conn_kwargs(), autocommit=True)
    cur = conn.cursor()
    ensure_tables(cur)
    if reset:
        cur.execute('TRUNCATE clauses_llm')
        cur.execute('TRUNCATE llm_split_status')
        cur.execute('TRUNCATE llm_check_status')
    sql = "SELECT id FROM documents d WHERE d.structure_type != '无层级'"
    if only_new:
        sql += (" AND d.id NOT IN (SELECT document_id FROM llm_split_status "
                "WHERE status IN ('done','excluded'))")
    if all_docs:
        cur.execute(sql)
        ids = [r[0] for r in cur.fetchall()]
    elif limit:
        # 优先挑之前有问题的（迭代场景）
        cur.execute(sql + " AND d.id IN (SELECT document_id FROM llm_check_status WHERE status='problems') ORDER BY d.id")
        ids = [r[0] for r in cur.fetchall()]
        if len(ids) < limit:
            cur.execute(sql + " AND d.id NOT IN (SELECT document_id FROM llm_check_status WHERE status='problems') ORDER BY d.id LIMIT %s",
                         (limit - len(ids),))
            ids += [r[0] for r in cur.fetchall()]
        ids = ids[:limit]
    else:
        cur.execute(sql)
        ids = [r[0] for r in cur.fetchall()]
    cur.close(); conn.close()

    total = len(ids)
    print(f'[run] {total} 份，workers={workers}')
    ok = prob = fail = 0
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(process_one, did) for did in ids]
        for i, f in enumerate(as_completed(futs), 1):
            did, st, status, n, _ = f.result()
            if status == 'ok':
                ok += 1
            elif status == 'problems':
                prob += 1
            else:
                fail += 1
            if i % 20 == 0:
                print(f'[run] {i}/{total} ok={ok} problems={prob} fail={fail} 用时{time.time()-t0:.0f}s')
    print(f'[run-done] ok={ok} problems={prob} fail={fail} 问题率={prob/max(1,total)*100:.1f}%')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=None)
    ap.add_argument('--all', action='store_true')
    ap.add_argument('--workers', type=int, default=4)
    ap.add_argument('--reset', action='store_true')
    ap.add_argument('--include-nolevel', action='store_true')
    ap.add_argument('--only-new', action='store_true', help='只拆未拆的（llm_split_status 无 done/excluded）')
    args = ap.parse_args()
    main(limit=args.limit, workers=args.workers, all_docs=args.all,
         reset=args.reset, include_nolevel=args.include_nolevel, only_new=args.only_new)
