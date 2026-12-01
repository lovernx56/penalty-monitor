# -*- coding: utf-8 -*-
"""清洗正文中的 HTML 实体。

部分数据源的正文含未转义的 &ensp; / &nbsp; 等，会污染摘要与全文检索展示。
本脚本就地修正 content 字段，并同步重算摘要。
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from db import get_conn, init_db, now
from parser import extract_summary


def clean_text(t):
    if not t or "&" not in t:
        return t
    import html as _html
    t = _html.unescape(t)
    t = re.sub(r"&[a-zA-Z]{2,8};", " ", t)
    t = re.sub(r"[ \t\u3000]{2,}", " ", t)
    return t


def main():
    init_db()
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, content FROM cases WHERE content LIKE '%&%'").fetchall()
    print(f"待清洗 {len(rows)} 条")
    n = 0
    for r in rows:
        c = clean_text(r["content"])
        if c != r["content"]:
            conn.execute("UPDATE cases SET content=?, summary=?, updated_at=? WHERE id=?",
                         (c, extract_summary(c), now(), r["id"]))
            n += 1
        if n % 2000 == 0 and n:
            conn.commit()
            print(f"  已清洗 {n}")
    conn.commit()
    left = conn.execute(
        "SELECT COUNT(*) c FROM cases WHERE content LIKE '%&ensp;%' "
        "OR content LIKE '%&nbsp;%' OR content LIKE '%&emsp;%'").fetchone()["c"]
    print(f"完成：清洗 {n} 条，残留实体 {left} 条")
    conn.close()


if __name__ == "__main__":
    main()
