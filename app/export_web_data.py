# -*- coding: utf-8 -*-
"""导出 Web 数据集（按年分片 + manifest）。

为什么要分片：
    目标案例 6000+ 条，一次性提交 20MB 会让每次 git diff 都很大。
    按年分片后，每天更新只改动"今年"和"去年"两个文件，
    git 增量稳定在 2-3 MB，GitHub Pages 重新部署也快。

产出：
    web/data/manifest.json          —— 索引：各年分片、筛选项、当日简报
    web/data/cases-<year>.jsonl     —— 分年案例（每行一条 JSON）
    web/data/brief-<date>.json      —— 当日简报（每日一份，供历史回溯）
"""
import json
import os
import sys
from datetime import date, datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from db import get_conn, init_db

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(BASE, "web")
DATA_OUT = os.path.join(WEB, "data")
T = "is_target = 1"

CASE_FIELDS = ("title", "url", "publish_date", "year", "category", "entity",
               "entity_type", "level", "amount", "amount_text", "people",
               "doc_no", "laws", "summary", "keyword", "source_label",
               "content", "id")


def export():
    init_db()
    c = get_conn()
    os.makedirs(DATA_OUT, exist_ok=True)

    # 清理旧分片
    for f in os.listdir(DATA_OUT):
        if f.startswith("cases-") and f.endswith(".jsonl"):
            os.remove(os.path.join(DATA_OUT, f))

    years = {}
    total = 0
    total_bytes = 0
    for r in c.execute(f"SELECT DISTINCT year FROM cases WHERE {T} AND year IS NOT NULL "
                       "ORDER BY year"):
        y = r["year"]
        fn = f"cases-{y}.jsonl"
        path = os.path.join(DATA_OUT, fn)
        n = 0
        with open(path, "w", encoding="utf-8") as f:
            for row in c.execute(
                    f"SELECT {','.join(CASE_FIELDS)} FROM cases "
                    f"WHERE {T} AND year=? ORDER BY publish_date DESC, id DESC", (y,)):
                d = {k: row[k] for k in CASE_FIELDS}
                # laws 是 '|A|B' 分隔，转成数组便于前端筛选
                d["laws"] = [t for t in (d.get("laws") or "").split("|") if t]
                d["keyword"] = [t for t in (d.get("keyword") or "").split("|") if t]
                f.write(json.dumps(d, ensure_ascii=False) + "\n")
                n += 1
        size = os.path.getsize(path)
        years[str(y)] = {"file": f"data/{fn}", "count": n, "bytes": size}
        total += n
        total_bytes += size

    # ---- 筛选项 ----
    # 口径与上限必须与服务端 /api/facets(scope=target) 完全一致，
    # 否则静态部署与本地服务端的下拉项会不一致。
    facets = {
        "years": sorted([int(k) for k in years.keys()], reverse=True),
        "categories": [r["category"] for r in c.execute(
            f"SELECT DISTINCT category FROM cases WHERE {T} AND category<>'' ORDER BY category")],
        "entity_types": [r["entity_type"] for r in c.execute(
            f"SELECT DISTINCT entity_type FROM cases WHERE {T} AND entity_type<>'' "
            "ORDER BY entity_type")],
        "levels": [r["level"] for r in c.execute(
            f"SELECT DISTINCT level FROM cases WHERE {T} AND level IS NOT NULL AND level<>'' "
            "ORDER BY level")],
        "sources": [r["source_label"] for r in c.execute(
            f"SELECT DISTINCT source_label FROM cases WHERE {T} ORDER BY source_label")],
        "laws": [r["law"] for r in c.execute(
            f"SELECT DISTINCT t.value law FROM cases c, json_each(c.laws_json) t "
            f"WHERE {T} ORDER BY t.value")][:60],
        "themes": [r["theme"] for r in c.execute(
            f"SELECT DISTINCT t.value theme FROM cases c, json_each(c.keyword_json) t "
            f"WHERE t.value NOT LIKE '《%' AND {T} ORDER BY t.value")][:60],
        "entities": [r["entity"] for r in c.execute(
            f"SELECT DISTINCT entity FROM cases WHERE {T} AND entity<>'' "
            "ORDER BY entity LIMIT 500")],
    }

    # ---- 统计与简报 ----
    cur_year = date.today().year
    overview = {
        "total": total,
        "ytd": c.execute(f"SELECT COUNT(*) c FROM cases WHERE {T} AND year=?",
                         (cur_year,)).fetchone()[0],
        "ytd_amount": c.execute(
            f"SELECT ROUND(SUM(COALESCE(amount,0))/10000.0,2) a FROM cases "
            f"WHERE {T} AND year=?", (cur_year,)).fetchone()[0] or 0,
        "futures": c.execute(f"SELECT COUNT(*) c FROM cases WHERE {T} "
                             "AND entity_type='期货公司'").fetchone()[0],
        "security": c.execute(f"SELECT COUNT(*) c FROM cases WHERE {T} "
                              "AND entity_type='证券公司'").fetchone()[0],
        "branch": c.execute(f"SELECT COUNT(*) c FROM cases WHERE {T} "
                            "AND level='分支机构'").fetchone()[0],
        "executive": c.execute(f"SELECT COUNT(*) c FROM cases WHERE {T} "
                               "AND level='负责人'").fetchone()[0],
        "staff": c.execute(f"SELECT COUNT(*) c FROM cases WHERE {T} "
                           "AND level='员工'").fetchone()[0],
        "entities": c.execute(f"SELECT COUNT(DISTINCT entity) c FROM cases "
                              f"WHERE {T} AND entity<>''").fetchone()[0],
        "last_update": c.execute("SELECT MAX(publish_date) d FROM cases").fetchone()[0],
        "current_year": cur_year,
        "history_start": int(min(years.keys())) if years else cur_year,
    }

    # 每日简报（近 60 天）
    briefs = []
    for r in c.execute("SELECT digest_date, new_cases, training FROM daily_digest "
                       "ORDER BY digest_date DESC LIMIT 60"):
        fn = f"brief-{r['digest_date']}.json"
        with open(os.path.join(DATA_OUT, fn), "w", encoding="utf-8") as f:
            json.dump({"digest_date": r["digest_date"], "new_cases": r["new_cases"],
                       "training": r["training"]}, f, ensure_ascii=False)
        briefs.append({"digest_date": r["digest_date"], "new_cases": r["new_cases"],
                       "file": f"data/{fn}"})

    manifest = {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "total": total,
        "data_bytes": total_bytes,
        "years": years,
        "facets": facets,
        "overview": overview,
        "briefs": briefs,
    }
    with open(os.path.join(DATA_OUT, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)

    c.close()
    return manifest


if __name__ == "__main__":
    m = export()
    print(f"导出完成：{m['total']} 条，分 {len(m['years'])} 个年度分片，"
          f"数据 {m['data_bytes']/1024/1024:.1f} MB")
    print(f"manifest: web/data/manifest.json")
    for y, v in sorted(m["years"].items(), reverse=True):
        print(f"  {y}: {v['count']:5d} 条  {v['bytes']/1024:.0f} KB")
