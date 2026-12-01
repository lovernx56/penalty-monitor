# -*- coding: utf-8 -*-
"""补采正文：部分条目接口未返回 content，需回源抓取原文页。

对应现象：证监���监管措施栏目中个别文号（如"行政监管措施决定书〔2026〕47号"）
接口 content 为空，导致摘要为空、全文检索失效。
"""
import json
import os
import re
import sys
import time

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sources
from db import get_conn, init_db, now
from parser import enrich
from entity_detect import is_target

SESSION = requests.Session()
SESSION.headers.update(sources.HEADERS)

# 证监会正文页的正文容器
CONTENT_PAT = re.compile(
    r'<div[^>]*(?:id|class)="[^"]*(?:content|detail|TRS_Editor|xxgk_content)[^"]*"[^>]*>'
    r'(.*?)</div>\s*(?:<div|</div>)', re.S | re.I)
ALT_PAT = re.compile(r'<div[^>]*class="[^"]*detail-content[^"]*"[^>]*>(.*?)</div>', re.S | re.I)


def clean_html(html):
    if not html:
        return ""
    t = re.sub(r"<script[^>]*>.*?</script>", " ", html, flags=re.S | re.I)
    t = re.sub(r"<style[^>]*>.*?</style>", " ", t, flags=re.S | re.I)
    t = re.sub(r"<br\s*/?>|</p>|</tr>|</div>", "\n", t, flags=re.I)
    t = re.sub(r"<[^>]+>", "", t)
    t = t.replace("&nbsp;", " ").replace("&ensp;", " ").replace("&emsp;", " ")
    t = t.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">")
    t = re.sub(r"[ \t\xa0　]+", " ", t)
    t = re.sub(r"\n\s*\n+", "\n", t)
    return t.strip()


def fetch_content(url):
    try:
        r = SESSION.get(url, timeout=25)
        r.encoding = r.apparent_encoding or "utf-8"
    except Exception:
        return ""
    m = CONTENT_PAT.search(r.text) or ALT_PAT.search(r.text)
    if m:
        c = clean_html(m.group(1))
        if len(c) > 50:
            return c
    # 回退：取正文区最长文本块
    body = re.sub(r"<script[^>]*>.*?</script>", " ", r.text, flags=re.S | re.I)
    body = re.sub(r"<style[^>]*>.*?</style>", " ", body, flags=re.S | re.I)
    body = re.sub(r"<[^>]+>", "\n", body)
    body = clean_html(body)
    # 取最长的连续中文段落
    paras = [p for p in body.split("\n") if len(p) > 60]
    return max(paras, key=len) if paras else ""


def main(limit=0):
    init_db()
    conn = get_conn()
    rows = conn.execute(
        "SELECT id, url, title, source, source_label, source_key, category, "
        "publish_date FROM cases WHERE (content IS NULL OR LENGTH(content) < 50) "
        "AND url IS NOT NULL AND url<>''").fetchall()
    if limit:
        rows = rows[:limit]
    print(f"待补正文 {len(rows)} 条")
    ok = 0
    for i, r in enumerate(rows, 1):
        c = fetch_content(r["url"])
        if len(c) > 50:
            rec = enrich({
                "title": r["title"], "content": c, "category": r["category"],
                "source": r["source"], "source_label": r["source_label"],
                "source_key": r["source_key"], "publish_date": r["publish_date"],
            })
            conn.execute(
                "UPDATE cases SET content=?, summary=?, amount=?, amount_text=?, "
                "laws=?, laws_json=?, keyword=?, keyword_json=?, ban_involved=?, is_target=?, related=?, entity=?, "
                "entity_type=?, people=?, doc_no=?, category=?, updated_at=? WHERE id=?",
                (c, rec["summary"], rec["amount"], rec["amount_text"], rec["laws"],
                 json.dumps([t for t in rec["laws"].split("|") if t], ensure_ascii=False),
                 rec["keyword"],
                 json.dumps([t for t in rec["keyword"].split("|") if t], ensure_ascii=False),
                 rec.get("ban_involved", 0),
                 1 if is_target(rec.get("entity_type")) else 0,
                 rec.get("related", ""), rec.get("level", ""), rec["entity"], rec["entity_type"], rec["people"], rec["doc_no"],
                 rec["category"], now(), r["id"]))
            ok += 1
        if i % 50 == 0:
            conn.commit()
            print(f"  进度 {i}/{len(rows)}，成功 {ok}")
        time.sleep(0.2)
    conn.commit()
    left = conn.execute(
        "SELECT COUNT(*) c FROM cases WHERE content IS NULL OR LENGTH(content)<50"
    ).fetchone()["c"]
    print(f"完成：补写 {ok} 条，剩余 {left} 条")
    conn.close()


if __name__ == "__main__":
    lim = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    main(lim)
