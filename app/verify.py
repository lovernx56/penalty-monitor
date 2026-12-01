# -*- coding: utf-8 -*-
"""与官方公开口径交叉核对。

用途：向使用者证明平台数据的可信度。
注意：平台按文书类型分列统计，官方通报的"处罚决定 N 份"口径更宽，
      核对时使用"严格口径"（行政处罚 + 市场禁入）子集。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from db import get_conn, init_db

# 官方公开口径（来源：证监会年度执法通报 / 中证协转载）
# 2025年：查办案件701起，作出处罚决定661份，罚没154.74亿元，市场禁入142人
OFFICIAL = {
    2025: {"cases": 701, "decisions": 661, "amount_yi": 154.74, "bans": 142},
}


def main():
    init_db()
    c = get_conn()
    total = c.execute("SELECT COUNT(*) c FROM cases").fetchone()["c"]
    print("=" * 68)
    print(f"数据交叉核对    库内总量 {total} 条")
    print("=" * 68)

    for year, off in OFFICIAL.items():
        print(f"\n【{year} 年 · 官方通报口径】")
        print(f"  官方：查办案件 {off['cases']} 起，处罚决定 {off['decisions']} 份，"
              f"罚没 {off['amount_yi']} 亿元，市场禁入 {off['bans']} 人")

        r = c.execute(
            "SELECT COUNT(*) n, ROUND(SUM(COALESCE(amount,0))/100000000.0,2) yi "
            "FROM cases WHERE year=? AND category IN ('行政处罚','市场禁入')",
            (year,)).fetchone()
        strict_n = r["n"] or 0
        strict_yi = r["yi"] or 0

        r2 = c.execute(
            "SELECT COUNT(*) n, ROUND(SUM(COALESCE(amount,0))/100000000.0,2) yi "
            "FROM cases WHERE year=?", (year,)).fetchone()
        all_n = r2["n"] or 0
        all_yi = r2["yi"] or 0

        bans = c.execute(
            "SELECT COUNT(*) n FROM cases WHERE year=? AND "
            "(category='市场禁入' OR ban_involved=1)",
            (year,)).fetchone()["n"]

        print(f"  平台严格口径（行政处罚+市场禁入）：{strict_n} 份，罚没 {strict_yi} 亿元")
        print(f"  平台全部文书：{all_n} 份，罚没 {all_yi} 亿元")
        print(f"  平台市场禁入（含 2024 起并入行政处罚决定书的文书）：{bans} 条")

        print("  核对结论：")
        print(f"    · 严格口径/官方处罚决定 = {strict_n}/{off['decisions']}"
              f" = {strict_n/off['decisions']*100:.1f}%"
              if off.get("decisions") else "")
        if off.get("amount_yi"):
            ratio = strict_yi / off["amount_yi"] * 100 if off["amount_yi"] else 0
            print(f"    · 严格口径罚没/官方罚没 = {strict_yi}/{off['amount_yi']}"
                  f" = {ratio:.1f}%")
        print("    · 说明：平台仅收录「可公开检索的处罚决定书」，")
        print("      不含未公开文书、以调解/整改结案件，故少于官方全量口径。")

    # 数据完整性
    print("\n" + "=" * 68)
    print("【数据完整性自检】")
    checks = [
        ("总量", total, True),
        ("发布日期缺失", c.execute(
            "SELECT COUNT(*) c FROM cases WHERE publish_date IS NULL OR "
            "publish_date=''").fetchone()["c"], False),
        ("年份缺失", c.execute(
            "SELECT COUNT(*) c FROM cases WHERE year IS NULL").fetchone()["c"], False),
        ("正文缺失", c.execute(
            "SELECT COUNT(*) c FROM cases WHERE content IS NULL OR "
            "LENGTH(content)<50").fetchone()["c"], False),
        ("机构名缺失", c.execute(
            "SELECT COUNT(*) c FROM cases WHERE entity IS NULL OR "
            "entity=''").fetchone()["c"], True),
    ]
    for name, val, ok in checks:
        flag = "正常" if (val > 0 if ok else val == 0) else "需关注"
        print(f"  {name:12s} {val:>7d}   {flag}")
    print("=" * 68)
    c.close()


if __name__ == "__main__":
    main()
