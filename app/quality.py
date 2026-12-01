# -*- coding: utf-8 -*-
"""数据质量核查。

输出各维度完整率与异常项，用于人工抽检前的自查。
任何"识别率"低于阈值的维度都需要复核规则。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from db import get_conn, init_db


def pct(a, b):
    return f"{a/b*100:.1f}%" if b else "—"


def main():
    init_db()
    c = get_conn()
    total = c.execute("SELECT COUNT(*) c FROM cases").fetchone()["c"]
    print("=" * 66)
    print(f"数据质量核查报告    总量 {total} 条")
    print("=" * 66)

    def q(sql, args=()):
        return c.execute(sql, args).fetchone()

    # ---- 基础完整率 ----
    print("\n【字段完整率】")
    for field, label in [("title", "标题"), ("url", "原文链接"),
                         ("publish_date", "发布日期"), ("entity", "机构名"),
                         ("entity_type", "主体类型"), ("summary", "违法摘要"),
                         ("doc_no", "文号"), ("laws", "法律依据"),
                         ("people", "责任人"), ("amount", "罚没金额")]:
        n = q(f"SELECT COUNT(*) c FROM cases WHERE {field} IS NOT NULL "
              f"AND {field}<>'' AND {field}<>'其他'")["c"]
        print(f"  {label:8s} {n:6d} / {total}  {pct(n, total)}")

    # ---- 年份分布 ----
    print("\n【年度分布】")
    for r in c.execute(
            "SELECT year, COUNT(*) n, SUM(CASE WHEN entity_type IN "
            "('期货公司','证券公司') THEN 1 ELSE 0 END) fin "
            "FROM cases WHERE year IS NOT NULL GROUP BY year ORDER BY year"):
        print(f"  {r['year']}  全部 {r['n']:6d}   期货+证券 {r['fin']:5d}")

    # ---- 数据来源 ----
    print("\n【数据来源】")
    for r in c.execute(
            "SELECT source_label, COUNT(*) n FROM cases GROUP BY 1 ORDER BY n DESC LIMIT 45"):
        print(f"  {r['n']:6d}  {r['source_label']}")

    # ---- 异常：机构名可疑 ----
    print("\n【异常项：机构名疑似非机构】")
    bad = c.execute(
        "SELECT entity, COUNT(*) n FROM cases WHERE entity<>'' AND entity IS NOT NULL "
        "AND (entity LIKE '%规定%' OR entity LIKE '%办法%' OR entity LIKE '%制度%' "
        "OR entity LIKE '%条例%' OR entity LIKE '%准则%' OR entity LIKE '%及其%' "
        "OR entity LIKE '%档案%' OR LENGTH(entity)>22) "
        "GROUP BY entity ORDER BY n DESC LIMIT 15").fetchall()
    if bad:
        for r in bad:
            print(f"  {r['n']:5d}  {r['entity']}")
    else:
        print("  无")

    # ---- 异常：责任人可疑 ----
    print("\n【异常项：责任人疑似非姓名】")
    bad2 = c.execute(
        "SELECT people, COUNT(*) n FROM cases WHERE people IS NOT NULL AND people<>'' "
        "AND (people LIKE '%公司%' OR people LIKE '%证券%' OR people LIKE '%期货%' "
        "OR people LIKE '%经理%' OR people LIKE '%总监%' OR LENGTH(people)>40) "
        "GROUP BY people ORDER BY n DESC LIMIT 10").fetchall()
    if bad2:
        for r in bad2:
            print(f"  {r['n']:5d}  {r['people'][:60]}")
    else:
        print("  无")

    # ---- 异常：机构名未识别占比（期货/证券口径）----
    print("\n【口径检查】")
    fin = q("SELECT COUNT(*) c FROM cases WHERE entity_type IN "
            "('期货公司','证券公司')")["c"]
    fin_named = q("SELECT COUNT(*) c FROM cases WHERE entity_type IN "
                  "('期货公司','证券公司') AND entity<>'' AND entity IS NOT NULL")["c"]
    print(f"  期货+证券案例 {fin} 条，其中识别出机构名 {fin_named} 条（{pct(fin_named, fin)}）")
    other = q("SELECT COUNT(*) c FROM cases WHERE entity_type='其他'")["c"]
    print(f"  主体类型为「其他」{other} 条（{pct(other, total)}）")
    noyear = q("SELECT COUNT(*) c FROM cases WHERE year IS NULL")["c"]
    print(f"  缺发布日期 {noyear} 条（{pct(noyear, total)}）")

    # ---- 空正文 ----
    empty = q("SELECT COUNT(*) c FROM cases WHERE content IS NULL OR LENGTH(content)<50")["c"]
    print(f"  正文缺失/过短 {empty} 条（{pct(empty, total)}）")

    print("\n" + "=" * 66)
    c.close()


if __name__ == "__main__":
    main()
