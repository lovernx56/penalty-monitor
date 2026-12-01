# -*- coding: utf-8 -*-
"""为已有记录补写 keyword_json / laws_json（数据库结构演进用）。"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from db import get_conn, init_db, migrate


def main():
    init_db()
    migrate()
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, keyword, laws FROM cases "
        "WHERE keyword_json IS NULL OR laws_json IS NULL").fetchall()
    print(f"待补写 {len(rows)} 条")
    for r in rows:
        kw = r["keyword"] or ""
        laws = r["laws"] or ""
        conn.execute(
            "UPDATE cases SET keyword_json=?, laws_json=? WHERE id=?",
            (json.dumps([t for t in kw.split("|") if t], ensure_ascii=False),
             json.dumps([t for t in laws.split("|") if t], ensure_ascii=False),
             r["id"]))
    conn.commit()
    left = conn.execute(
        "SELECT COUNT(*) c FROM cases WHERE keyword_json IS NULL").fetchone()["c"]
    print(f"完成，剩余未补写 {left} 条")
    conn.close()


if __name__ == "__main__":
    main()
