"""修复 clauses_llm.parent_id：本地 0 基序号 → 全局 id。

根因（llm_run.py flatten_nodes）：parent_id 存的是文档内展开的本地序号（0 基），
而 clauses_llm.id 是全局自增 PK，导致 72% 节点 parent_id 悬空。

修法：不依赖现有（错误的）parent_id，只用 depth + 插入序（id 升序 = 前序展开）重建。
文档内按 id 升序遍历 = 前序；父节点 = 栈中最近的 depth-1 节点（合法树性质）。

幂等：可重复跑，结果不变（只读 depth + 序，不读旧 parent_id）。
"""
import sys
from collections import defaultdict
import pymysql

sys.path.insert(0, '.')
import config


def rebuild_parents(rows):
    """rows: [(id, document_id, depth)] 已按 document_id, id 排序。
    返回 [(new_parent_id, id)]。栈在文档边界处重置（新文档=新树）。"""
    updates = []
    stack = []  # [(depth, global_id)]
    last_did = None
    for gid, did, depth in rows:
        if did != last_did:
            stack = []          # 换文档：清栈，新树的根 depth=1
            last_did = did
        while stack and stack[-1][0] >= depth:
            stack.pop()
        parent = stack[-1][1] if stack else None
        stack.append((depth, gid))
        updates.append((parent, gid))
    return updates


def main():
    conn = pymysql.connect(**config.mysql_conn_kwargs(), autocommit=False)
    cur = conn.cursor()

    cur.execute("SELECT id, document_id, depth, parent_id FROM clauses_llm ORDER BY document_id, id")
    rows = cur.fetchall()
    total = len(rows)
    print(f"[fix] 共 {total} 节点")

    updates = rebuild_parents([(r[0], r[1], r[2]) for r in rows])

    # 统计：修多少、根多少
    n_changed = 0
    n_root = 0
    for (old_parent_id, _), (new_parent, _) in zip(
            [(r[3], r[0]) for r in rows], updates):
        if new_parent != old_parent_id:
            n_changed += 1
        if new_parent is None:
            n_root += 1
    print(f"[fix] 需更新 parent_id 的节点: {n_changed}，根节点(parent=NULL): {n_root}")

    cur.executemany("UPDATE clauses_llm SET parent_id=%s WHERE id=%s", updates)
    conn.commit()
    print("[fix] 已提交")

    # 校验
    cur.execute("SELECT COUNT(*) FROM clauses_llm c "
                "WHERE c.parent_id IS NOT NULL "
                "AND c.parent_id NOT IN (SELECT id FROM clauses_llm)")
    dangling = cur.fetchone()[0]
    cur.execute("""SELECT COUNT(*) FROM clauses_llm c
                   JOIN clauses_llm p ON p.id = c.parent_id
                   WHERE c.depth != p.depth + 1""")
    depth_mismatch = cur.fetchone()[0]
    print(f"[verify] 悬空 parent_id: {dangling}，depth≠parent.depth+1: {depth_mismatch}")
    assert dangling == 0 and depth_mismatch == 0, "校验失败，未提交回滚？"

    cur.close()
    conn.close()
    print("[fix-done]")


if __name__ == '__main__':
    main()
