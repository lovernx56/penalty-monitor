# -*- coding: utf-8 -*-
"""采集编排：抓取 → 解析 → 落库 → 统计 → 生成每日培训。"""
import json
import os
import sys
import time
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import crawler
import sources
from db import get_conn, init_db, now, migrate, purge_out_of_range
from parser import enrich
from entity_detect import is_target
from stats import build_stats, save_digest
from training import generate_training

# 增量模式下每个栏目翻页上限。每日新增文书通常不超过数十条，
# 翻 15 页（300 条）足以覆盖，并能把单次增量耗时从 20 分钟压到 3 分钟内。
INCREMENT_PAGES = 15
# 地方局增量：36 家 × 3 栏目 = 108 次请求，每家日更量远小于证监会，
# 翻 3 页（60 条）足够覆盖，显著降低总耗时。
INCREMENT_PAGES_LOCAL = 3


def log_crawl(conn, source, target, fetched, inserted, updated, status, message=""):
    conn.execute(
        "INSERT INTO crawl_log (run_date, source, target, fetched, inserted, updated,"
        " status, message, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (date.today().isoformat(), source, target, fetched, inserted, updated,
         status, message[:500], now()))
    conn.commit()


def upsert_case(conn, rec):
    """写入或更新一条案例。返回 (inserted, updated)。"""
    pub = rec.get("publish_date") or ""
    rec["year"] = int(pub[:4]) if len(pub) >= 4 and pub[:4].isdigit() else None
    # 标签同时存分隔符形式（供 LIKE）与 JSON 形式（供 json_each 聚合）
    kw = rec.get("keyword") or ""
    laws = rec.get("laws") or ""
    rec["keyword_json"] = json.dumps([t for t in kw.split("|") if t], ensure_ascii=False)
    rec["laws_json"] = json.dumps([t for t in laws.split("|") if t], ensure_ascii=False)
    rec["is_target"] = 1 if is_target(rec.get("entity_type")) else 0
    rec["related"] = rec.get("related") or ""
    rec["level"] = rec.get("level") or ""

    cur = conn.execute(
        "SELECT id FROM cases WHERE source=? AND source_key=?",
        (rec["source"], rec["source_key"]))
    row = cur.fetchone()
    exists = row is not None

    fields = ["source", "source_label", "source_key", "url", "title", "doc_no",
              "category", "publish_date", "year", "entity", "entity_type",
              "people", "amount", "amount_text", "laws", "summary", "content",
              "keyword", "keyword_json", "laws_json", "ban_involved", "is_target",
              "related", "level", "updated_at"]
    values = [rec.get(k) for k in fields[:-1]] + [now()]
    if exists:
        conn.execute(
            f"UPDATE cases SET {','.join(f'{f}=?' for f in fields)} WHERE id=?",
            values + [row["id"]])
        return 0, 1
    conn.execute(
        f"INSERT INTO cases ({','.join(fields)}, created_at) "
        f"VALUES ({','.join(['?']*len(fields))},?)",
        values + [now()])
    return 1, 0


def run(full=False, start_year=None, skip_local=False):
    """主采集流程。

    full=False 时只取最近若干页（增量更新，每日 8 点跑）；
    full=True 时回溯全部历史（首次建库用）。
    """
    init_db()
    migrate()
    conn = get_conn()
    start_year = start_year or sources.HISTORY_START_YEAR
    t0 = time.time()
    stats = {"fetched": 0, "inserted": 0, "updated": 0, "failed": 0}
    # 增量模式：每个栏目只翻最近若干页（每日新文书通常不超过数十条）
    # 全量模式：None = 翻完站点声明的全部页
    page_limit = None if full else INCREMENT_PAGES
    # 地方局请求量大但单家日更量小，用更小的翻页上限
    local_limit = None if full else INCREMENT_PAGES_LOCAL

    print("=" * 66)
    print(f"[{now()}] 开始采集  历史起始年={start_year}  模式={'全量' if full else '增量'}"
          f"  每栏目页数={'全部' if page_limit is None else page_limit}")
    print("=" * 66)

    # ---------- 1. 证监会主站 ----------
    for key, conf in sources.CSRC.items():
        print(f"  > 证监会 {conf['name']}")
        try:
            recs = crawler.fetch_csrc_channel(
                conf["cid"], "csrc", "中国证监会", conf["kind"], start_year,
                max_pages=page_limit)
            i, u, f = save_records(conn, recs)
            stats["fetched"] += len(recs); stats["inserted"] += i
            stats["updated"] += u; stats["failed"] += f
            log_crawl(conn, "csrc", conf["name"], len(recs), i, u, "ok")
            print(f"    抓取{len(recs)} 新增{i} 更新{u} 失败{f}")
        except Exception as e:
            log_crawl(conn, "csrc", conf["name"], 0, 0, 0, "error", str(e))
            print(f"    失败: {e}")

    # ---------- 2. 地方证监局 ----------
    if not skip_local:
        print("  > 地方证监局（36 家）")
        channels = crawler.discover_local_channels()
        for sub, info in channels.items():
            cn = info.get("cn", sub)
            for kind, cat in (("penalty", "行政处罚"), ("ban", "市场禁入"),
                              ("measure", "监管措施")):
                cid = info.get(kind)
                if not cid:
                    continue
                try:
                    recs = crawler.fetch_csrc_channel(
                        cid, f"csrc-local-{sub}", f"{cn}证监局", cat, start_year,
                        max_pages=local_limit)
                    if not recs:
                        continue
                    i, u, f = save_records(conn, recs)
                    stats["fetched"] += len(recs); stats["inserted"] += i
                    stats["updated"] += u; stats["failed"] += f
                    log_crawl(conn, f"csrc-local-{sub}", cat, len(recs), i, u, "ok")
                except Exception as e:
                    log_crawl(conn, f"csrc-local-{sub}", cat, 0, 0, 0, "error", str(e))
                    print(f"    {cn} {cat} 失败: {e}")

    # ---------- 3. 中期协 ----------
    print("  > 中国期货业协会 纪律处分")
    try:
        recs = crawler.fetch_cfachina()
        i, u, f = save_records(conn, recs)
        stats["fetched"] += len(recs); stats["inserted"] += i
        stats["updated"] += u; stats["failed"] += f
        log_crawl(conn, "cfachina", "纪律处分", len(recs), i, u, "ok")
        print(f"    抓取{len(recs)} 新增{i} 更新{u} 失败{f}")
    except Exception as e:
        log_crawl(conn, "cfachina", "纪律处分", 0, 0, 0, "error", str(e))

    conn.commit()

    # ---------- 4. 清理越界记录（历史库以 start_year 为界）----------
    purged = purge_out_of_range(start_year)
    if purged:
        print(f"  > 清除起始年之前记录 {purged} 条")

    # ---------- 5. 统计 + 每日培训 ----------
    total_cases = conn.execute("SELECT COUNT(*) c FROM cases").fetchone()["c"]
    print(f"  > 库内总量 {total_cases} 条，用时 {time.time()-t0:.0f}s")

    st = build_stats(conn, start_year)
    training = generate_training(conn, st)
    save_digest(conn, st, stats["inserted"], training)

    print("=" * 66)
    print(f"完成：抓取{stats['fetched']} 新增{stats['inserted']} 更新{stats['updated']} "
          f"失败{stats['failed']} 总量{total_cases} 用时{time.time()-t0:.0f}s")
    print("=" * 66)
    conn.close()
    return stats


def save_records(conn, recs):
    inserted = updated = failed = 0
    errs = []
    for raw in recs:
        try:
            rec = enrich(dict(raw))
            i, u = upsert_case(conn, rec)
            inserted += i; updated += u
        except Exception as e:
            failed += 1
            if len(errs) < 5:
                errs.append(f"{raw.get('source_key')}: {type(e).__name__} {e}")
    conn.commit()
    if failed:
        print(f"    ! {failed} 条处理失败，示例：{errs[0] if errs else ''}")
    return inserted, updated, failed


if __name__ == "__main__":
    full = "--full" in sys.argv
    skip_local = "--skip-local" in sys.argv
    yr = None
    for a in sys.argv:
        if a.startswith("--year="):
            yr = int(a.split("=")[1])
    run(full=full, start_year=yr, skip_local=skip_local)
