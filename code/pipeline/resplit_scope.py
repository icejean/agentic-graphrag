"""重新拆分被误降级的 12 部税务相邻法律。

Jean 2026-11-21 更正：公司法/票据法/劳动合同法/合伙企业法/个人独资/企业破产法×2/
残保/反垄断/反不正当竞争/外商投资/电商 同属税务相邻，应全拆（此前误降级删了节点）。
复用 llm_run.process_one（拆分 flash + 质检 pro + 落库一体），恢复 clauses_llm。
"""
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, '.')
import llm_run

RESPLIT_IDS = [
    1939,  # 公司法
    1945,  # 反垄断法
    1962,  # 反不正当竞争法
    1965,  # 外商投资法
    1971,  # 残疾人保障法
    1973,  # 电子商务法
    1983,  # 劳动合同法
    1992,  # 合伙企业法
    1993,  # 企业破产法
    1996,  # 票据法
    2002,  # 个人独资企业法
    2006,  # 企业破产法（试行）
]


def main():
    print(f"[resplit] {len(RESPLIT_IDS)} 份，workers=3")
    ok = prob = fail = 0
    with ThreadPoolExecutor(max_workers=3) as pool:
        futs = [pool.submit(llm_run.process_one, did) for did in RESPLIT_IDS]
        for f in as_completed(futs):
            did, st, status, n, _ = f.result()
            if status == 'ok':
                ok += 1
            elif status == 'problems':
                prob += 1
            else:
                fail += 1
            print(f"  doc{did} [{st}] {status} (n={n})")
    print(f"[resplit-done] ok={ok} problems={prob} fail={fail}")


if __name__ == '__main__':
    main()
