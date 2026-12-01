# -*- coding: utf-8 -*-
"""重解析：对库内已有记录套用最新解析规则。

解析规则迭代后必须跑一次，否则新旧记录口径不一致，统计会失真。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from db import get_conn, init_db, migrate, now
from parser import enrich
from entity_detect import is_target


def main(batch=800):
    init_db()
    migrate()
    conn = get_conn()
    total = conn.execute("SELECT COUNT(*) c FROM cases").fetchone()["c"]
    done = 0
    changed = 0
    last_id = 0
    while done < total:
        rows = conn.execute(
            "SELECT id, title, content, category, source, source_label, "
            "source_key, publish_date FROM cases WHERE id > ? ORDER BY id LIMIT ?",
            (last_id, batch)).fetchall()
        if not rows:
            break
        for r in rows:
            last_id = r["id"]
            rec = enrich({
                "title": r["title"], "content": r["content"],
                "category": r["category"], "source": r["source"],
                "source_label": r["source_label"], "source_key": r["source_key"],
                "publish_date": r["publish_date"],
            })
            conn.execute(
                "UPDATE cases SET entity=?, entity_type=?, amount=?, amount_text=?, "
                "people=?, laws=?, laws_json=?, summary=?, doc_no=?, category=?, "
                "keyword=?, keyword_json=?, ban_involved=?, is_target=?, related=?, level=?, updated_at=? WHERE id=?",
                (rec["entity"], rec["entity_type"], rec["amount"], rec["amount_text"],
                 rec["people"], rec["laws"],
                 json.dumps([t for t in rec["laws"].split("|") if t], ensure_ascii=False),
                 rec["summary"], rec["doc_no"], rec["category"], rec["keyword"],
                 json.dumps([t for t in rec["keyword"].split("|") if t], ensure_ascii=False),
                 rec.get("ban_involved", 0),
                 1 if is_target(rec.get("entity_type")) else 0,
                 rec.get("related", ""), rec.get("level", ""), now(), r["id"]))
            changed += 1
        conn.commit()
        done += len(rows)
        print(f"  重解析进度 {done}/{total}")
    conn.commit()
    print(f"完成：重解析 {changed} 条")
    conn.close()


if __name__ == "__main__":
    main()
