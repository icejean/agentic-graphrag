"""把单一 associations 表拆成 4 张表（关联文件/解读/指引/问答），各自单一 FK 目标。

关联文件 → documents（自引用）；关联问答 → qa_gold；解读/指引 → 未爬外部内容（无 FK）。
"""
import json
import sys
import pymysql

sys.path.insert(0, '.')
import config

DDL = {
    'related_files': """
        CREATE TABLE related_files (
          id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
          document_id BIGINT UNSIGNED NOT NULL,
          related_document_id BIGINT UNSIGNED,
          title TEXT, url VARCHAR(512), article_id VARCHAR(64),
          aging VARCHAR(32), effectlevel VARCHAR(32), writtentext TEXT,
          raw JSON,
          UNIQUE KEY uq_relfile (document_id, article_id),
          KEY idx_relfile_doc (document_id), KEY idx_relfile_target (related_document_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    'related_interpretations': """
        CREATE TABLE related_interpretations (
          id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
          document_id BIGINT UNSIGNED NOT NULL,
          title TEXT, url VARCHAR(512), article_id VARCHAR(64),
          raw JSON,
          UNIQUE KEY uq_relinterp (document_id, article_id),
          KEY idx_relinterp_doc (document_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    'related_guidance': """
        CREATE TABLE related_guidance (
          id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
          document_id BIGINT UNSIGNED NOT NULL,
          title TEXT, url VARCHAR(512), article_id VARCHAR(64),
          aging VARCHAR(32), effectlevel VARCHAR(32), writtentext TEXT,
          raw JSON,
          UNIQUE KEY uq_relguid (document_id, article_id),
          KEY idx_relguid_doc (document_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
    'related_qa': """
        CREATE TABLE related_qa (
          id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
          document_id BIGINT UNSIGNED NOT NULL,
          qa_id BIGINT UNSIGNED,
          question TEXT, url VARCHAR(512), article_id VARCHAR(64),
          aging VARCHAR(32), effectlevel VARCHAR(32), writtentext TEXT,
          raw JSON,
          UNIQUE KEY uq_relqa (document_id, article_id),
          KEY idx_relqa_doc (document_id), KEY idx_relqa_qa (qa_id)
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci
    """,
}

TYPE_TO_TABLE = {
    'policyDocument': 'related_files',
    'policyInterpretation': 'related_interpretations',
    'policyQA': 'related_qa',
    'policyGuidance': 'related_guidance',
}


def main():
    conn = pymysql.connect(**config.mysql_conn_kwargs(), autocommit=True)
    cur = conn.cursor()
    for name, ddl in DDL.items():
        cur.execute(f'DROP TABLE IF EXISTS {name}')
        cur.execute(ddl)
    print('4 张表已建')

    # 映射
    doc_by_aid = {}
    cur.execute('SELECT article_id, id FROM documents')
    for aid, did in cur.fetchall():
        doc_by_aid[aid] = did
    qa_by_assoc = {}
    cur.execute('SELECT assoc_id, id FROM qa_gold')
    for aid, qid in cur.fetchall():
        qa_by_assoc[aid] = qid

    cur.execute('SELECT id, document_id, relation_type, title, url, article_id, raw FROM associations')
    rows = cur.fetchall()
    cnt = {}
    for assoc_id, doc_id, rt, title, url, article_id, raw in rows:
        d = json.loads(raw) if raw else {}
        table = TYPE_TO_TABLE.get(rt)
        if table is None:
            continue
        if rt == 'policyDocument':
            cur.execute(
                f'INSERT INTO {table} (document_id, related_document_id, title, url, article_id, aging, effectlevel, writtentext, raw) '
                f'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                (doc_id, doc_by_aid.get(article_id), title, url, article_id,
                 d.get('aging'), d.get('effectlevel'), d.get('writtentext'), raw))
        elif rt == 'policyQA':
            cur.execute(
                f'INSERT INTO {table} (document_id, qa_id, question, url, article_id, aging, effectlevel, writtentext, raw) '
                f'VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                (doc_id, qa_by_assoc.get(assoc_id), title, url, article_id,
                 d.get('aging'), d.get('effectlevel'), d.get('writtentext'), raw))
        elif rt == 'policyInterpretation':  # 解读只有 title/url，无 aging 等
            cur.execute(
                f'INSERT INTO {table} (document_id, title, url, article_id, raw) '
                f'VALUES (%s,%s,%s,%s,%s)',
                (doc_id, title, url, article_id, raw))
        else:  # policyGuidance 指引
            cur.execute(
                f'INSERT INTO {table} (document_id, title, url, article_id, aging, effectlevel, writtentext, raw) '
                f'VALUES (%s,%s,%s,%s,%s,%s,%s,%s)',
                (doc_id, title, url, article_id,
                 d.get('aging'), d.get('effectlevel'), d.get('writtentext'), raw))
        cnt[rt] = cnt.get(rt, 0) + 1

    print('迁移完成，各类型计数：')
    for rt, c in sorted(cnt.items()):
        print(f'  {rt}: {c}')
    # 校验
    print()
    print('校验（各表计数 vs 原 relation_type 计数）：')
    for rt, table in TYPE_TO_TABLE.items():
        cur.execute(f'SELECT COUNT(*) FROM {table}')
        new = cur.fetchone()[0]
        cur.execute('SELECT COUNT(*) FROM associations WHERE relation_type=%s', (rt,))
        old = cur.fetchone()[0]
        verdict = 'OK' if new == old else 'MISMATCH'
        print(f'  {rt}: 新表={new} 原={old} {verdict}')
    # 校验 FK 解析率
    cur.execute('SELECT COUNT(*) FROM related_files WHERE related_document_id IS NOT NULL')
    print(f'  related_files 有 FK(related_document_id) 的: {cur.fetchone()[0]}')
    cur.execute('SELECT COUNT(*) FROM related_qa WHERE qa_id IS NOT NULL')
    print(f'  related_qa 有 FK(qa_id) 的: {cur.fetchone()[0]}')

    cur.close(); conn.close()


if __name__ == '__main__':
    main()
