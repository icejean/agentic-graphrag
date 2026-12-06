"""税收法规 KG 构边：MySQL(tax_regulation 库) → Neo4j(tax_regulation 数据源)。

节点（统一 ITEM 设计，Jean 定）：
  __TAX_DOCUMENT__ 文件级（article_id/title/channel/structure_type/document_id）
  __TAX_ITEM__     条款级统一标签（clause_id/seq/content/depth=level/document_id）
  均带 domain='tax_regulation' 锁域。

边：
  BELONGSTO（子→父）：ITEM→ITEM(parent_id 层级) + ITEM→DOCUMENT(顶层)
  CITES（源→目标）：inline_refs 四组合 文档→文档/条→文档/文档→条/条→条

用法：
  python3 build_graph.py [--apply]                       # dry-run（不带 --apply 只打印统计）
  python3 build_graph.py --apply --incremental           # 增量：只 MERGE in_graph=0 的新文件，不删已入图数据
  python3 build_graph.py --apply --force                 # 全量重建（DETACH DELETE 整个图，需显式 --force）
  python3 build_graph.py --delete <document_id>...       # 逐份删子图：护栏(被引用拒绝)+级联删孤儿解读/指引+置 in_graph=0
"""
import sys
import json
import re
from collections import defaultdict
import pymysql
from neo4j import GraphDatabase
from bs4 import BeautifulSoup

sys.path.insert(0, '.')
import config

DOMAIN = 'tax_regulation'
_DS = json.load(open('/home/ubuntu/.openclaw/workspace/.datasources.json'))
_NEO = next(x for x in _DS['datasources'] if x['name'] == 'tax_regulation')


def clean_html(html):
    """content_html → 纯文本（含表格转 markdown）。统一从 clause_parser 导入。"""
    from clause_parser import clean_html as _ch
    return _ch(html)


def read_mysql(incremental=False):
    conn = pymysql.connect(**config.mysql_conn_kwargs())
    cur = conn.cursor()
    doc_where = " WHERE in_graph=0" if incremental else ""
    sub = " AND document_id IN (SELECT id FROM documents WHERE in_graph=0)" if incremental else ""
    # 解读/指引关联边：新解读/指引挂旧文档（document_id 已 in_graph=1）时，
    # 须按 interpretation_id/guidance_id 也捞，否则新解读只建节点不建边。
    rel_interp_sub = (" AND (document_id IN (SELECT id FROM documents WHERE in_graph=0) "
                      "OR interpretation_id IN (SELECT id FROM interpretations WHERE in_graph=0))") if incremental else ""
    rel_guid_sub = (" AND (document_id IN (SELECT id FROM documents WHERE in_graph=0) "
                    "OR guidance_id IN (SELECT id FROM guidance WHERE in_graph=0))") if incremental else ""
    ent_where = " WHERE in_graph=0" if incremental else ""
    # 文档：incremental 只读新增（in_graph=0）
    cur.execute(f"SELECT id, article_id, title, channel_code, channel_name, structure_type, "
                f"effect_level, issue_date, publish_date, source, region, level FROM documents{doc_where}")
    docs = {r[0]: r for r in cur.fetchall()}          # id -> row
    docs = {k: (v[0], v[1], v[2], v[3], v[4], v[5], (v[6] or '').strip() or None, v[7], v[8], v[9], v[10], v[11]) for k, v in docs.items()}
    # target 解析需要全量文档（被引目标可能是已入图文件）
    cur.execute("SELECT id, article_id FROM documents WHERE article_id IS NOT NULL")
    aid2doc = {r[1]: r[0] for r in cur.fetchall()}
    cur.execute(f"SELECT id, document_id, depth, seq, content, parent_id FROM clauses_llm "
                f"WHERE 1=1{sub} ORDER BY document_id, id")
    items = cur.fetchall()                            # (id, document_id, depth, seq, content, parent_id)
    cur.execute(f"SELECT id, document_id, source_clause_id, target_article_id, target_clause_id FROM inline_refs "
                f"WHERE 1=1{sub}")
    refs = cur.fetchall()                             # (id, document_id, source_clause_id, target_article_id, target_clause_id)
    # 其它实体（解读/指引；content_html → 纯文本 content，供 MCP 富信封检索返回关联解读/指引全文）
    cur.execute(f"SELECT id, article_id, title, channel_code, url, content_html, source, region, level FROM interpretations{ent_where}")
    interps = cur.fetchall()
    g_where = " WHERE in_graph=0" if incremental else ""
    cur.execute(f"SELECT id, article_id, title, channel_code, url, content_html FROM guidance{g_where}")
    guidances = cur.fetchall()
    interps = [(r[0], r[1], r[2], r[3], r[4], clean_html(r[5]), r[6], r[7], r[8]) for r in interps]
    guidances = [(r[0], r[1], r[2], r[3], r[4], clean_html(r[5])) for r in guidances]
    # 关联边（文件/解读/指引；问答是 gold 不进图）
    cur.execute(f"SELECT document_id, related_document_id FROM related_files WHERE 1=1{sub}")
    rel_files = cur.fetchall()
    cur.execute(f"SELECT document_id, interpretation_id FROM related_interpretations WHERE 1=1{rel_interp_sub}")
    rel_interps = cur.fetchall()
    cur.execute(f"SELECT document_id, guidance_id FROM related_guidance WHERE 1=1{rel_guid_sub}")
    rel_guidances = cur.fetchall()
    # 附件（只存名字+URL，不下载）——随 in_graph 过滤：增量只处理 in_graph=0 文档的附件，
    # 全量重建读全表。存量文档的附件已在上次回填时入图，无需重复读（也避免软删除文档的孤儿附件复活）。
    att_where = " WHERE d.in_graph=0" if incremental else ""
    cur.execute(f"SELECT a.id, a.document_id, a.filename, a.url, a.file_type, "
                f"d.source, d.region, d.level FROM attachments a JOIN documents d ON a.document_id=d.id{att_where}")
    attachments = cur.fetchall()
    # 无层级文档全文（建「整篇 ITEM」节点，统一向量索引）
    whole_where = "structure_type='无层级'" + (" AND in_graph=0" if incremental else "")
    cur.execute(f"SELECT id, content_html FROM documents WHERE {whole_where}")
    whole_html = {r[0]: r[1] for r in cur.fetchall()}
    cur.close(); conn.close()
    return docs, items, refs, aid2doc, interps, guidances, rel_files, rel_interps, rel_guidances, whole_html, attachments


def main(apply=False, incremental=False, delete_ids=None, force=False):
    # 逐份删子图（独立于读 MySQL；需显式指定才执行）
    if delete_ids:
        _delete_subgraphs(delete_ids)
        return

    docs, items, refs, aid2doc, interps, guidances, rel_files, rel_interps, rel_guidances, whole_html, attachments = \
        read_mysql(incremental=incremental)
    # 全部文档都建 DOC 节点（语料完整口径：有 clause 的、被引的、引用的、三无无层级全进）
    doc_rows = list(docs.values())
    # 无层级文档建「整篇 ITEM」节点：content=全文，clause_id=-document_id(负数区分于拆分条)，depth=1，seq=NULL，seq_no=0
    whole_rows = []
    for did, html in whole_html.items():
        content = clean_html(html)
        if content.strip():
            whole_rows.append([-did, did, 1, None, content, 0])
    # 给每个拆分 clause 加 seq_no（文件内流水序 = flatten 前序 = 文档顺序，重组文本用）
    items_seq = []
    cur_did = None
    sn = 0
    for r in items:
        if r[1] != cur_did:
            cur_did = r[1]
            sn = 0
        items_seq.append((r[0], r[1], r[2], r[3], r[4], sn))
        sn += 1

    # 节点统计
    n_doc = len(doc_rows)
    n_item = len(items)
    belong_top = sum(1 for r in items if r[5] is None)            # ITEM→DOCUMENT
    belong_inner = sum(1 for r in items if r[5] is not None)      # ITEM→ITEM
    cite_rows = []
    for rid, did, src_cid, taid, tgt_cid in refs:
        if src_cid is not None:
            src = ('ITEM', src_cid)
        else:
            src = ('DOC', did)
        if tgt_cid is not None:
            tgt = ('ITEM', tgt_cid)
        elif taid in aid2doc:
            tgt = ('DOC', aid2doc[taid])
        else:
            continue
        cite_rows.append((src, tgt))
    n_cite = len(cite_rows)

    print(f"[graph] 文档节点 {n_doc}，ITEM 节点 {n_item}+整篇 {len(whole_rows)}，解读节点 {len(interps)}，指引节点 {len(guidances)}")
    print(f"  BELONGSTO: 顶层 {belong_top} + 层级 {belong_inner}")
    print(f"  CITES: {n_cite}（文档→文档 {sum(1 for s,t in cite_rows if s[0]=='DOC' and t[0]=='DOC')}"
          f" / 条→文档 {sum(1 for s,t in cite_rows if s[0]=='ITEM' and t[0]=='DOC')}"
          f" / 文档→条 {sum(1 for s,t in cite_rows if s[0]=='DOC' and t[0]=='ITEM')}"
          f" / 条→条 {sum(1 for s,t in cite_rows if s[0]=='ITEM' and t[0]=='ITEM')}）")
    print(f"  RELATED(文档→文档) {len(rel_files)} / HAS_INTERPRETATION {len(rel_interps)} / HAS_GUIDANCE {len(rel_guidances)} / HAS_ATTACHMENT {len(attachments)}")

    if not apply:
        print("[graph] dry-run，加 --apply 落库")
        return

    # 全量重建（DETACH DELETE 整个图）需显式 --force，防误删已入图资产
    if not incremental and not force:
        print("[graph] 全量重建会 DETACH DELETE 整个图（含已入图资产），需显式 --force 才执行。中止。")
        return

    drv = GraphDatabase.driver(_NEO['url'], auth=(_NEO['username'], _NEO['password']))
    # 建约束（幂等 IF NOT EXISTS，两模式都建）
    with drv.session() as s:
        if not incremental:
            # 全量重建：清旧（分批，单事务几十万命令会超限）。
            # ★增量模式【绝不】执行此步——已入图数据（全国 5025 份）一字不动。
            while True:
                c = s.run(f"MATCH (n) WHERE n.domain='{DOMAIN}' WITH n LIMIT 20000 "
                          f"DETACH DELETE n RETURN count(n) AS c").single()['c']
                if c == 0:
                    break
        s.run("CREATE CONSTRAINT __tax_item_id IF NOT EXISTS FOR (n:__TAX_ITEM__) REQUIRE n.clause_id IS UNIQUE")
        s.run("CREATE CONSTRAINT __tax_doc_id IF NOT EXISTS FOR (d:__TAX_DOCUMENT__) REQUIRE d.document_id IS UNIQUE")
        s.run("CREATE CONSTRAINT __tax_interp_id IF NOT EXISTS FOR (n:__TAX_INTERPRETATION__) REQUIRE n.interpretation_id IS UNIQUE")
        s.run("CREATE CONSTRAINT __tax_guid_id IF NOT EXISTS FOR (n:__TAX_GUIDANCE__) REQUIRE n.guidance_id IS UNIQUE")
        s.run("CREATE CONSTRAINT __tax_att_id IF NOT EXISTS FOR (a:__TAX_ATTACHMENT__) REQUIRE a.attachment_id IS UNIQUE")
    # 批量加载节点（MERGE 幂等：全量重建后=DETACH DELETE 已清空→等价 CREATE；增量=只加新、不删旧）
    def chunk(rows, k):
        for i in range(0, len(rows), k):
            yield rows[i:i + k]
    with drv.session() as s:
        for c in chunk(doc_rows, 2000):
            s.run("UNWIND $rows AS r MERGE (d:__TAX_DOCUMENT__ {document_id:r[0]}) "
                  "SET d.article_id=r[1], d.title=r[2], d.channel_code=r[3], d.channel_name=r[4], "
                  "d.structure_type=r[5], d.effect_level=r[6], d.issue_date=r[7], d.publish_date=r[8], "
                  "d.source=r[9], d.region=r[10], d.level=r[11], d.domain=$dom",
                  rows=c, dom=DOMAIN)
        for c in chunk(items_seq, 5000):
            s.run("UNWIND $rows AS r MERGE (n:__TAX_ITEM__ {clause_id:r[0]}) "
                  "SET n.document_id=r[1], n.depth=r[2], n.seq=r[3], n.content=r[4], n.seq_no=r[5], n.domain=$dom",
                  rows=c, dom=DOMAIN)
        for c in chunk(whole_rows, 5000):
            s.run("UNWIND $rows AS r MERGE (n:__TAX_ITEM__ {clause_id:r[0]}) "
                  "SET n.document_id=r[1], n.depth=r[2], n.seq=r[3], n.content=r[4], n.seq_no=r[5], n.domain=$dom",
                  rows=c, dom=DOMAIN)
        for c in chunk(interps, 2000):
            s.run("UNWIND $rows AS r MERGE (n:__TAX_INTERPRETATION__ {interpretation_id:r[0]}) "
                  "SET n.article_id=r[1], n.title=r[2], n.channel_code=r[3], n.url=r[4], n.content=r[5], "
                  "n.source=r[6], n.region=r[7], n.level=r[8], n.domain=$dom",
                  rows=c, dom=DOMAIN)
        for c in chunk(guidances, 2000):
            s.run("UNWIND $rows AS r MERGE (n:__TAX_GUIDANCE__ {guidance_id:r[0]}) "
                  "SET n.article_id=r[1], n.title=r[2], n.channel_code=r[3], n.url=r[4], n.content=r[5], n.domain=$dom",
                  rows=c, dom=DOMAIN)
        for c in chunk(attachments, 5000):
            s.run("UNWIND $rows AS r MERGE (a:__TAX_ATTACHMENT__ {attachment_id:r[0]}) "
                  "SET a.document_id=r[1], a.filename=r[2], a.url=r[3], a.file_type=r[4], "
                  "a.source=r[5], a.region=r[6], a.level=r[7], a.domain=$dom",
                  rows=c, dom=DOMAIN)
        # 虚拟根节点（整图连通）
        s.run("MERGE (r:__TAX_REGULATION__ {name:'税收法规', domain:$dom})", dom=DOMAIN)
    # 批量加载 BELONGSTO
    with drv.session() as s:
        tops = [[r[0], r[1]] for r in items if r[5] is None]
        for c in chunk(tops, 5000):
            s.run("UNWIND $rows AS r MATCH (n:__TAX_ITEM__ {clause_id:r[0]}) "
                  "MATCH (d:__TAX_DOCUMENT__ {document_id:r[1]}) MERGE (n)-[:BELONGSTO]->(d)", rows=c)
        for c in chunk([[r[0], r[1]] for r in whole_rows], 5000):
            s.run("UNWIND $rows AS r MATCH (n:__TAX_ITEM__ {clause_id:r[0]}) "
                  "MATCH (d:__TAX_DOCUMENT__ {document_id:r[1]}) MERGE (n)-[:BELONGSTO]->(d)", rows=c)
        inners = [[r[0], r[5]] for r in items if r[5] is not None]
        for c in chunk(inners, 5000):
            s.run("UNWIND $rows AS r MATCH (c:__TAX_ITEM__ {clause_id:r[0]}) "
                  "MATCH (p:__TAX_ITEM__ {clause_id:r[1]}) MERGE (c)-[:BELONGSTO]->(p)", rows=c)
        # 文档 → 虚拟根（整图连成连通子图）
        for c in chunk([[d[0]] for d in doc_rows], 5000):
            s.run("UNWIND $rows AS r MATCH (d:__TAX_DOCUMENT__ {document_id:r[0]}), "
                  "(root:__TAX_REGULATION__ {domain:$dom}) MERGE (d)-[:BELONGSTO]->(root)", rows=c, dom=DOMAIN)
    # 批量加载 CITES（4 种组合分开，各自走索引 MATCH，避免 OR 扫描）
    with drv.session() as s:
        dd = [[s_id, t_id] for (sk, s_id), (tk, t_id) in cite_rows if sk == 'DOC' and tk == 'DOC']
        di = [[s_id, t_id] for (sk, s_id), (tk, t_id) in cite_rows if sk == 'DOC' and tk == 'ITEM']
        id_ = [[s_id, t_id] for (sk, s_id), (tk, t_id) in cite_rows if sk == 'ITEM' and tk == 'DOC']
        ii = [[s_id, t_id] for (sk, s_id), (tk, t_id) in cite_rows if sk == 'ITEM' and tk == 'ITEM']
        for c in chunk(dd, 3000):
            s.run("UNWIND $rows AS r MATCH (a:__TAX_DOCUMENT__ {document_id:r[0]}), "
                  "(b:__TAX_DOCUMENT__ {document_id:r[1]}) MERGE (a)-[:CITES]->(b)", rows=c)
        for c in chunk(di, 3000):
            s.run("UNWIND $rows AS r MATCH (a:__TAX_DOCUMENT__ {document_id:r[0]}), "
                  "(b:__TAX_ITEM__ {clause_id:r[1]}) MERGE (a)-[:CITES]->(b)", rows=c)
        for c in chunk(id_, 3000):
            s.run("UNWIND $rows AS r MATCH (a:__TAX_ITEM__ {clause_id:r[0]}), "
                  "(b:__TAX_DOCUMENT__ {document_id:r[1]}) MERGE (a)-[:CITES]->(b)", rows=c)
        for c in chunk(ii, 3000):
            s.run("UNWIND $rows AS r MATCH (a:__TAX_ITEM__ {clause_id:r[0]}), "
                  "(b:__TAX_ITEM__ {clause_id:r[1]}) MERGE (a)-[:CITES]->(b)", rows=c)
    # 批量加载关联边（文件/解读/指引；问答是 gold 不进图）
    with drv.session() as s:
        for c in chunk(rel_files, 3000):
            s.run("UNWIND $rows AS r MATCH (a:__TAX_DOCUMENT__ {document_id:r[0]}), "
                  "(b:__TAX_DOCUMENT__ {document_id:r[1]}) MERGE (a)-[:RELATED]->(b)", rows=c)
        for c in chunk(rel_interps, 3000):
            s.run("UNWIND $rows AS r MATCH (a:__TAX_DOCUMENT__ {document_id:r[0]}), "
                  "(b:__TAX_INTERPRETATION__ {interpretation_id:r[1]}) MERGE (a)-[:HAS_INTERPRETATION]->(b)", rows=c)
        for c in chunk(rel_guidances, 3000):
            s.run("UNWIND $rows AS r MATCH (a:__TAX_DOCUMENT__ {document_id:r[0]}), "
                  "(b:__TAX_GUIDANCE__ {guidance_id:r[1]}) MERGE (a)-[:HAS_GUIDANCE]->(b)", rows=c)
        for c in chunk(attachments, 5000):
            s.run("UNWIND $rows AS r MATCH (d:__TAX_DOCUMENT__ {document_id:r[1]}), "
                  "(a:__TAX_ATTACHMENT__ {attachment_id:r[0]}) MERGE (d)-[:HAS_ATTACHMENT]->(a)", rows=c)
    # 增量：入图成功后置 in_graph=1（只动本次合并的 in_graph=0 文档/解读）
    if incremental:
        conn = pymysql.connect(**config.mysql_conn_kwargs(), autocommit=True)
        cur = conn.cursor()
        cur.execute("UPDATE documents SET in_graph=1 WHERE in_graph=0")
        ndoc = cur.rowcount
        cur.execute("UPDATE interpretations SET in_graph=1 WHERE in_graph=0")
        ninterp = cur.rowcount
        cur.execute("UPDATE guidance SET in_graph=1 WHERE in_graph=0")
        nguid = cur.rowcount
        cur.close(); conn.close()
        print(f"[graph] 增量入图成功，置 in_graph=1：文档 {ndoc}、解读 {ninterp}、指引 {nguid}")
    # 验证
    with drv.session() as s:
        nd = s.run("MATCH (n:__TAX_DOCUMENT__) RETURN count(n)").single()[0]
        ni = s.run("MATCH (n:__TAX_ITEM__) RETURN count(n)").single()[0]
        ninterp = s.run("MATCH (n:__TAX_INTERPRETATION__) RETURN count(n)").single()[0]
        nguid = s.run("MATCH (n:__TAX_GUIDANCE__) RETURN count(n)").single()[0]
        nb = s.run("MATCH ()-[r:BELONGSTO]->() RETURN count(r)").single()[0]
        nc = s.run("MATCH ()-[r:CITES]->() RETURN count(r)").single()[0]
        nr = s.run("MATCH ()-[r:RELATED]->() RETURN count(r)").single()[0]
        nri = s.run("MATCH ()-[r:HAS_INTERPRETATION]->() RETURN count(r)").single()[0]
        nrg = s.run("MATCH ()-[r:HAS_GUIDANCE]->() RETURN count(r)").single()[0]
        natt = s.run("MATCH (n:__TAX_ATTACHMENT__) RETURN count(n)").single()[0]
        nha = s.run("MATCH ()-[r:HAS_ATTACHMENT]->() RETURN count(r)").single()[0]
        nr_root = s.run("MATCH (n:__TAX_REGULATION__) RETURN count(n)").single()[0]
        print(f"[verify] 根 {nr_root} 文档 {nd} ITEM {ni} 解读 {ninterp} 指引 {nguid} 附件 {natt}")
        print(f"  BELONGSTO {nb} CITES {nc} RELATED {nr} HAS_INTERPRETATION {nri} HAS_GUIDANCE {nrg} HAS_ATTACHMENT {nha}")
    drv.close()
    print("[graph-done]")


def _delete_subgraphs(document_ids):
    """逐份删子图：护栏(被引用拒绝) + 级联删孤儿解读/指引 + 置 in_graph=0。

    1. 护栏：有别的文件（不在删除清单内）通过 CITES/RELATED 指向该文件 → 拒绝删除，只能走增量 MERGE 更新。
    2. 级联：该文件关联的解读/指引节点，若「除删除清单外」无别的文档关联 → 一并删（孤儿清理）。
    3. 删：__TAX_ITEM__{document_id} + __TAX_DOCUMENT__{document_id}（DETACH DELETE）。
    4. 置 MySQL in_graph=0（documents + 被删孤儿 interpretations/guidance），记录「已从图删除」；
       数据行（content/clauses_llm/inline_refs/attachments）不动，由重爬负责。
    """
    drv = GraphDatabase.driver(_NEO['url'], auth=(_NEO['username'], _NEO['password']))
    ids = list(document_ids)
    deleted_docs, deleted_interps, deleted_guids = [], [], []
    with drv.session() as s:
        for did in ids:
            # 1. 护栏：入向 CITES|RELATED（排除删除清单内的源，避免自引用/批量互引误拦）
            n_ref = s.run(
                "MATCH (s)-[r:CITES|RELATED]->(t) "
                "WHERE t.document_id=$x AND NOT (s.document_id IN $ids) "
                "RETURN count(r) AS c", x=did, ids=ids).single()['c']
            if n_ref > 0:
                print(f"[delete] doc{did}: 有 {n_ref} 条入向引用(CITES/RELATED)，拒绝删除；请走增量 MERGE 更新")
                continue
            # 2. 级联删孤儿解读/指引（除删除清单外无别的文档关联才删）
            orphan_interp = s.run(
                "MATCH (d:__TAX_DOCUMENT__ {document_id:$x})-[:HAS_INTERPRETATION]->(i:__TAX_INTERPRETATION__) "
                "WHERE NOT EXISTS { MATCH (d2:__TAX_DOCUMENT__)-[:HAS_INTERPRETATION]->(i) WHERE NOT (d2.document_id IN $ids) } "
                "RETURN i.interpretation_id", x=did, ids=ids).values()
            orphan_guid = s.run(
                "MATCH (d:__TAX_DOCUMENT__ {document_id:$x})-[:HAS_GUIDANCE]->(g:__TAX_GUIDANCE__) "
                "WHERE NOT EXISTS { MATCH (d2:__TAX_DOCUMENT__)-[:HAS_GUIDANCE]->(g) WHERE NOT (d2.document_id IN $ids) } "
                "RETURN g.guidance_id", x=did, ids=ids).values()
            for (iid,) in orphan_interp:
                s.run("MATCH (i:__TAX_INTERPRETATION__ {interpretation_id:$y}) DETACH DELETE i", y=iid)
                deleted_interps.append(iid)
            for (gid,) in orphan_guid:
                s.run("MATCH (g:__TAX_GUIDANCE__ {guidance_id:$y}) DETACH DELETE g", y=gid)
                deleted_guids.append(gid)
            # 3. 删 X 子图（ITEM + ATTACHMENT + DOC）
            n_item = s.run("MATCH (n:__TAX_ITEM__ {document_id:$x}) DETACH DELETE n RETURN count(n)", x=did).single()[0]
            n_att = s.run("MATCH (a:__TAX_ATTACHMENT__ {document_id:$x}) DETACH DELETE a RETURN count(a)", x=did).single()[0]
            n_doc = s.run("MATCH (d:__TAX_DOCUMENT__ {document_id:$x}) DETACH DELETE d RETURN count(d)", x=did).single()[0]
            deleted_docs.append(did)
            print(f"[delete] doc{did}: 删 ITEM {n_item} + 附件 {n_att} + DOC {n_doc}，孤儿解读 {len(orphan_interp)}、孤儿指引 {len(orphan_guid)}")
    drv.close()
    # 4. 置 MySQL in_graph=0（记录「已从图删除」；数据行不动，重爬负责）
    conn = pymysql.connect(**config.mysql_conn_kwargs(), autocommit=True)
    cur = conn.cursor()
    for did in deleted_docs:
        cur.execute("UPDATE documents SET in_graph=0 WHERE id=%s", (did,))
    for iid in deleted_interps:
        cur.execute("UPDATE interpretations SET in_graph=0 WHERE id=%s", (iid,))
    for gid in deleted_guids:
        cur.execute("UPDATE guidance SET in_graph=0 WHERE id=%s", (gid,))
    cur.close(); conn.close()
    print(f"[delete] 完成：删文档 {len(deleted_docs)} 份、孤儿解读 {len(deleted_interps)} 个、孤儿指引 {len(deleted_guids)} 个，已置 in_graph=0")


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--incremental', action='store_true', help='只 MERGE in_graph=0 的新文件，不删已入图数据')
    ap.add_argument('--force', action='store_true', help='全量重建确认（DETACH DELETE 整个图，需显式）')
    ap.add_argument('--delete', nargs='+', type=int, default=None, metavar='DID',
                    help='逐份删子图（需 Jean 显式同意才执行）')
    args = ap.parse_args()
    main(apply=args.apply, incremental=args.incremental, delete_ids=args.delete, force=args.force)
