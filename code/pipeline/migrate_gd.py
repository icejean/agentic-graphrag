"""广东增量 schema 迁移：documents + interpretations 加 source/region/level/in_graph + 改唯一键。

幂等：先查 information_schema 判断列/索引是否已存在，已存在则跳过；存量回填靠 WHERE source='fgk' 兜底。
用法：
  python3 migrate_gd.py --dry-run   # 只打印将执行的 DDL，不落库（默认）
  python3 migrate_gd.py --apply     # 执行
"""
import sys
import pymysql

sys.path.insert(0, '.')
import config

# 表 -> [(列名, 类型, 位置)]。source 默认 fgk、level 默认 全国，便于存量回填；广东新插入必须显式传。
COLS = {
    'documents': [
        ("source",   "VARCHAR(32) NOT NULL DEFAULT 'fgk'", "AFTER `article_id`"),
        ("region",   "VARCHAR(64) NULL",                    "AFTER `channel_name`"),
        ("level",    "VARCHAR(16) NOT NULL DEFAULT '全国'", "AFTER `region`"),
        ("in_graph", "TINYINT(1) NOT NULL DEFAULT 0",       "AFTER `structure_type`"),
    ],
    'interpretations': [
        ("source",   "VARCHAR(32) NOT NULL DEFAULT 'fgk'",  "AFTER `article_id`"),
        ("region",   "VARCHAR(64) NULL",                    "AFTER `channel_code`"),
        ("level",    "VARCHAR(16) NOT NULL DEFAULT '全国'", "AFTER `region`"),
        ("in_graph", "TINYINT(1) NOT NULL DEFAULT 0",       "AFTER `content_html`"),
    ],
}

# 表 -> (旧唯一键名, 新唯一键名)。article_id → (source, article_id)
UNIQUE_KEY = {
    'documents':       ('article_id', 'uq_doc_src_aid'),
    'interpretations': ('article_id', 'uq_interp_src_aid'),
}


def _columns(cur, table):
    cur.execute("""SELECT COLUMN_NAME FROM information_schema.COLUMNS
                   WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s""", (config.DB_NAME, table))
    return {r[0] for r in cur.fetchall()}


def _has_index(cur, table, idx):
    cur.execute("""SELECT 1 FROM information_schema.STATISTICS
                   WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s AND INDEX_NAME=%s LIMIT 1""",
                (config.DB_NAME, table, idx))
    return cur.fetchone() is not None


def plan(cur):
    """返回将要执行的 DDL 列表（幂等：只补缺失项）。"""
    stmts = []
    for table, cols in COLS.items():
        existing = _columns(cur, table)
        for name, dtype, pos in cols:
            if name not in existing:
                stmts.append(f"ALTER TABLE `{table}` ADD COLUMN `{name}` {dtype} {pos}")

    for table, (old_idx, new_idx) in UNIQUE_KEY.items():
        has_old = _has_index(cur, table, old_idx)
        has_new = _has_index(cur, table, new_idx)
        if has_old and not has_new:
            stmts.append(f"ALTER TABLE `{table}` DROP INDEX `{old_idx}`, "
                         f"ADD UNIQUE KEY `{new_idx}` (`source`, `article_id`)")
        elif has_old and has_new:
            # 异常态（新旧唯一键并存），不自动处理，交 Jean 拍板
            print(f"[warn] {table} 同时存在 {old_idx} 与 {new_idx}，需人工确认")

    # 存量回填（新加的 source/level 有默认值，但 in_graph 需置 1；WHERE source='fgk' 只动全国存量）
    stmts.append("UPDATE documents SET source='fgk', level='全国', in_graph=1 WHERE source='fgk'")
    stmts.append("UPDATE interpretations SET source='fgk', level='全国', in_graph=1 WHERE source='fgk'")
    return stmts


def main(apply=False):
    conn = pymysql.connect(**config.mysql_conn_kwargs(), autocommit=True)
    cur = conn.cursor()
    stmts = plan(cur)
    for s in stmts:
        print(('EXEC ' if apply else 'DRY  ') + s)
        if apply:
            cur.execute(s)
    cur.close(); conn.close()
    print(f"[migrate] {'执行' if apply else 'dry-run'} {len(stmts)} 条 DDL 完成")


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--dry-run', action='store_true', help='显式 dry-run（默认行为）')
    args = ap.parse_args()
    main(apply=args.apply)
