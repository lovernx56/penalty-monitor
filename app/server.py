# -*- coding: utf-8 -*-
"""Web 服务：统计看板 + 高级搜索 + 历史库 + 每日培训。

单文件 FastAPI 应用，SQLite 直连，前端为静态 HTML。
"""
import json
import os
import re
import sys
from datetime import date, datetime

from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from db import DB_PATH, get_conn, init_db
from stats import build_stats
from training import generate_training

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB_DIR = os.path.join(BASE_DIR, "web")

app = FastAPI(title="期货/证券处罚监测平台", version="1.0")

HISTORY_START = 2017


# ==================== 工具 ====================
def conn():
    c = get_conn()
    return c


def rows(sql, args=()):
    c = conn()
    try:
        return [dict(r) for r in c.execute(sql, args).fetchall()]
    finally:
        c.close()


def row1(sql, args=()):
    r = rows(sql, args)
    return r[0] if r else None


# ==================== 统计看板 ====================
@app.get("/api/stats")
def api_stats(start_year: int = HISTORY_START):
    c = conn()
    try:
        st = build_stats(c, start_year)
        st["db_path"] = DB_PATH
        st["db_size_mb"] = round(os.path.getsize(DB_PATH) / 1024 / 1024, 2) \
            if os.path.exists(DB_PATH) else 0
        return st
    finally:
        c.close()


@app.get("/api/overview")
def api_overview():
    """顶部概览卡片（仅期货/证券主体口径）。"""
    cur_year = date.today().year
    T = "is_target = 1"
    return {
        "total": row1(f"SELECT COUNT(*) c FROM cases WHERE {T}")["c"],
        "all_total": row1("SELECT COUNT(*) c FROM cases")["c"],
        "ytd": row1(f"SELECT COUNT(*) c FROM cases WHERE {T} AND year=?",
                    (cur_year,))["c"],
        "ytd_amount": row1(
            f"SELECT ROUND(SUM(COALESCE(amount,0))/10000.0,2) a FROM cases "
            f"WHERE {T} AND year=?", (cur_year,))["a"] or 0,
        "fin_total": row1(f"SELECT COUNT(*) c FROM cases WHERE {T}")["c"],
        "fin_ytd": row1(
            f"SELECT COUNT(*) c FROM cases WHERE {T} AND year=?", (cur_year,))["c"],
        "entities": row1(
            f"SELECT COUNT(DISTINCT entity) c FROM cases WHERE {T} "
            "AND entity<>''")["c"],
        "futures": row1(
            f"SELECT COUNT(*) c FROM cases WHERE {T} AND entity_type='期货公司'"
        )["c"],
        "security": row1(
            f"SELECT COUNT(*) c FROM cases WHERE {T} AND entity_type='证券公司'"
        )["c"],
        "branch": row1(
            f"SELECT COUNT(*) c FROM cases WHERE {T} AND level='分支机构'")["c"],
        "executive": row1(
            f"SELECT COUNT(*) c FROM cases WHERE {T} AND level='负责人'")["c"],
        "staff": row1(
            f"SELECT COUNT(*) c FROM cases WHERE {T} AND level='员工'")["c"],
        "last_update": row1(
            "SELECT MAX(publish_date) d FROM cases")["d"],
        "history_start": HISTORY_START,
        "current_year": cur_year,
    }


# ==================== 高级搜索 ====================
@app.get("/api/search")
def api_search(
    q: str = Query("", description="关键词：标题/机构/责任人/正文全文"),
    match_mode: str = Query("and", description="多词匹配方式：and=全部命中 / or=任一命中"),
    scope: str = Query("target", description="范围：target=仅期货/证券公司 / all=全部主体"),
    year_from: int = None,
    year_to: int = None,
    date_from: str = None,
    date_to: str = None,
    category: str = None,
    entity_type: str = None,
    entity: str = None,
    level: str = None,
    people: str = None,
    source: str = None,
    law: str = None,
    theme: str = None,
    amount_min: float = None,
    amount_max: float = None,
    has_amount: bool = None,
    sort: str = "date_desc",
    page: int = 1,
    size: int = 20,
):
    """多维高级检索。

    scope=target（默认）只返回期货公司/证券公司主体的案例；
    scope=all 返回全部主体（上市公司、基金公司等）以便对照。
    关键词支持空格分词：多词默认 AND（全部命中），match_mode=or 时为任一命中。
    """
    where = []
    args = []
    if scope != "all":
        where.append("is_target = 1")
    if q:
        kw = f"%{q.strip()}%"
        fields = ("title LIKE ? OR content LIKE ? OR entity LIKE ? OR "
                  "people LIKE ? OR doc_no LIKE ? OR summary LIKE ? OR keyword LIKE ?")
        terms = [t for t in re.split(r"\s+", q.strip()) if t] or [q.strip()]
        if len(terms) == 1:
            where.append(f"({fields})")
            args += [f"%{terms[0]}%"] * 7
        else:
            joiner = " OR " if match_mode == "or" else " AND "
            group = joiner.join(f"({fields})" for _ in terms)
            where.append(f"({group})")
            for t in terms:
                args += [f"%{t}%"] * 7
    if year_from:
        where.append("year >= ?"); args.append(year_from)
    if year_to:
        where.append("year <= ?"); args.append(year_to)
    if date_from:
        where.append("publish_date >= ?"); args.append(date_from)
    if date_to:
        where.append("publish_date <= ?"); args.append(date_to)
    if category:
        where.append("category = ?"); args.append(category)
    if entity_type:
        where.append("entity_type = ?"); args.append(entity_type)
    if level:
        where.append("level = ?"); args.append(level)
    if entity:
        where.append("entity LIKE ?"); args.append(f"%{entity}%")
    if people:
        where.append("people LIKE ?"); args.append(f"%{people}%")
    if source:
        where.append("source_label = ?"); args.append(source)
    if law:
        where.append("laws LIKE ?"); args.append(f"%{law}%")
    if theme:
        where.append("keyword LIKE ?"); args.append(f"%{theme}%")
    if amount_min is not None:
        where.append("amount >= ?"); args.append(amount_min)
    if amount_max is not None:
        where.append("amount <= ?"); args.append(amount_max)
    if has_amount is True:
        where.append("amount IS NOT NULL")

    clause = ("WHERE " + " AND ".join(where)) if where else ""
    order = {
        "date_desc": "publish_date DESC, id DESC",
        "date_asc": "publish_date ASC, id ASC",
        "amount_desc": "amount DESC NULLS LAST, publish_date DESC",
        "amount_asc": "amount ASC NULLS LAST, publish_date DESC",
        "source": "source_label ASC, publish_date DESC",
    }.get(sort, "publish_date DESC, id DESC")

    total = row1(f"SELECT COUNT(*) c FROM cases {clause}", args)["c"]
    offset = max(0, (page - 1) * size)
    items = rows(
        f"SELECT id, title, url, doc_no, category, publish_date, year, entity, "
        f"entity_type, level, people, amount, amount_text, laws, summary, keyword, "
        f"source_label, related "
        f"FROM cases {clause} ORDER BY {order} LIMIT ? OFFSET ?",
        args + [size, offset])

    # 聚合小计：当前筛选条件下的合计金额与机构数
    agg = row1(
        f"SELECT ROUND(SUM(COALESCE(amount,0))/10000.0,2) amount_wan, "
        f"COUNT(DISTINCT entity) entities FROM cases {clause}", args)

    return {
        "total": total, "page": page, "size": size,
        "pages": (total + size - 1) // size if size else 0,
        "items": items, "agg": agg,
    }


@app.get("/api/facets")
def api_facets(scope: str = "target"):
    """返回可用筛选项（供前端下拉）。

    scope=target（默认）：只统计期货公司/证券公司，与本产品主口径一致，
        也与静态部署（GitHub Pages）导出的分面完全一致。
    scope=all：纳入全部主体（上市公司、基金公司等），供对照使用。
    """
    T = "" if scope == "all" else " AND is_target = 1"
    return {
        "years": [r["year"] for r in rows(
            f"SELECT DISTINCT year FROM cases WHERE year IS NOT NULL{T} "
            "ORDER BY year DESC")],
        "categories": [r["category"] for r in rows(
            f"SELECT DISTINCT category FROM cases WHERE category<>''{T} ORDER BY category")],
        "entity_types": [r["entity_type"] for r in rows(
            f"SELECT DISTINCT entity_type FROM cases WHERE entity_type<>''{T} "
            "ORDER BY entity_type")],
        "levels": [r["level"] for r in rows(
            f"SELECT DISTINCT level FROM cases WHERE level IS NOT NULL AND level<>''{T} "
            "ORDER BY level")],
        "sources": [r["source_label"] for r in rows(
            f"SELECT DISTINCT source_label FROM cases WHERE 1=1{T} ORDER BY source_label")],
        "laws": [r["law"] for r in rows(
            f"SELECT DISTINCT t.value law FROM cases c, json_each(c.laws_json) t "
            f"WHERE 1=1{T} ORDER BY t.value")][:60],
        "themes": [r["theme"] for r in rows(
            f"SELECT DISTINCT t.value theme FROM cases c, json_each(c.keyword_json) t "
            f"WHERE t.value NOT LIKE '《%'{T} ORDER BY t.value")][:60],
        "entities": [r["entity"] for r in rows(
            f"SELECT DISTINCT entity FROM cases WHERE entity<>''{T} "
            "ORDER BY entity LIMIT 500")],
    }


@app.get("/api/case/{case_id}")
def api_case(case_id: int):
    r = row1("SELECT * FROM cases WHERE id=?", (case_id,))
    if not r:
        return JSONResponse({"detail": "not found"}, status_code=404)
    return r


# ==================== 每日培训 ====================
@app.get("/api/training")
def api_training(limit: int = 30):
    return rows("SELECT digest_date, new_cases, training FROM daily_digest "
                "ORDER BY digest_date DESC LIMIT ?", (limit,))


@app.get("/api/training/today")
def api_training_today():
    r = row1("SELECT digest_date, new_cases, training, created_at FROM daily_digest "
             "WHERE digest_date=?", (date.today().isoformat(),))
    if r:
        return r
    # 尚未生成则即时生成
    c = conn()
    try:
        st = build_stats(c, HISTORY_START)
        tr = generate_training(c, st)
        return {"digest_date": date.today().isoformat(), "training": tr,
                "created_at": None, "generated_on_demand": True}
    finally:
        c.close()


@app.post("/api/training/regenerate")
def api_training_regenerate():
    c = conn()
    try:
        st = build_stats(c, HISTORY_START)
        tr = generate_training(c, st)
        c.execute(
            "INSERT INTO daily_digest (digest_date, stats_json, new_cases, training, created_at)"
            " VALUES (?,?,?,?,?) ON CONFLICT(digest_date) DO UPDATE SET "
            "training=excluded.training",
            (date.today().isoformat(), json.dumps(st, ensure_ascii=False), 0, tr,
             datetime.now().strftime("%Y-%m-%d %H:%M:%S")))
        c.commit()
        return {"ok": True, "digest_date": date.today().isoformat()}
    finally:
        c.close()


# ==================== 采集管理 ====================
@app.get("/api/history/report")
def api_history_report(year_from: int = 2017, year_to: int = None,
                       entity_type: str = None, scope: str = "target"):
    """历史库区间报告：按年 × 主体类型交叉统计 + 机构排行。"""
    year_to = year_to or date.today().year
    c = conn()
    try:
        args = [year_from, year_to]
        et = ""
        if entity_type:
            et = " AND entity_type = ?"
            args.append(entity_type)
        sc = "" if scope == "all" else " AND is_target = 1"

        yearly = rows(
            f"SELECT year, COUNT(*) n, "
            f"ROUND(SUM(COALESCE(amount,0))/10000.0,2) amount_wan, "
            f"COUNT(DISTINCT entity) entities "
            f"FROM cases WHERE year BETWEEN ? AND ?{et}{sc} "
            f"GROUP BY year ORDER BY year", args)

        matrix = rows(
            f"SELECT year, entity_type, COUNT(*) n FROM cases "
            f"WHERE year BETWEEN ? AND ?{et}{sc} "
            f"GROUP BY year, entity_type ORDER BY year, n DESC", args)

        levels = rows(
            f"SELECT COALESCE(level,'未标注') level, COUNT(*) n FROM cases "
            f"WHERE year BETWEEN ? AND ?{et}{sc} "
            f"GROUP BY level ORDER BY n DESC", args)

        entities = rows(
            f"SELECT entity, entity_type, COUNT(*) n, "
            f"ROUND(SUM(COALESCE(amount,0))/10000.0,2) amount_wan, "
            f"MAX(publish_date) last_date "
            f"FROM cases WHERE year BETWEEN ? AND ?{et}{sc} AND entity<>'' "
            f"AND entity IS NOT NULL "
            f"GROUP BY entity, entity_type ORDER BY n DESC LIMIT 50", args)

        themes = rows(
            "SELECT theme, COUNT(*) n FROM ("
            " SELECT c.id, t.value theme FROM cases c, "
            " json_each(c.keyword_json) t "
            f" WHERE c.year BETWEEN ? AND ?{et}{sc}"
            ") GROUP BY theme ORDER BY n DESC LIMIT 20", args)

        cats = rows(
            f"SELECT category, COUNT(*) n FROM cases "
            f"WHERE year BETWEEN ? AND ?{et}{sc} GROUP BY category ORDER BY n DESC",
            args)

        summary = rows(
            f"SELECT COUNT(*) n, "
            f"ROUND(SUM(COALESCE(amount,0))/10000.0,2) amount_wan, "
            f"COUNT(DISTINCT entity) entities, "
            f"COUNT(DISTINCT source_label) sources "
            f"FROM cases WHERE year BETWEEN ? AND ?{et}{sc}", args)

        return {
            "year_from": year_from, "year_to": year_to,
            "entity_type": entity_type or "",
            "scope": scope,
            "summary": summary[0] if summary else {},
            "yearly": yearly, "matrix": matrix, "levels": levels,
            "entities": entities, "themes": themes, "categories": cats,
        }
    finally:
        c.close()


@app.get("/api/snapshot")
def api_snapshot():
    """静态快照：供离线打开（file://）时前端直接渲染，无需后端。

    数据在服务启动时从数据库生成一次，前端拿不到 API 时回退使用。
    """
    c = conn()
    try:
        return {
            "overview": api_overview(),
            "stats": build_stats(c, HISTORY_START),
            "history": api_history_report(),
            "training_today": api_training_today(),
            "generated_at": now(),
        }
    finally:
        c.close()


# ==================== 当日简报 ====================
@app.get("/api/briefing")
def api_briefing(day: str = None):
    """当日简报：今日新增案例 + 关键指标 + 培训要点 + 历史简报列表。

    数据口径：仅期货公司/证券公司（is_target=1）。
    """
    c = conn()
    try:
        today = day or date.today().isoformat()
        T = "is_target = 1"

        # 今日新增（按发布时间倒序）
        today_cases = rows(
            f"SELECT id, title, url, doc_no, category, publish_date, entity, "
            f"entity_type, level, people, amount, amount_text, laws, summary, "
            f"keyword, source_label "
            f"FROM cases WHERE {T} AND publish_date=? "
            f"ORDER BY source_label, id DESC", (today,))

        # 若当日无新增（周末/假期），回退到最近一个有数据的日期
        used_day = today
        if not today_cases:
            last = row1(f"SELECT MAX(publish_date) d FROM cases WHERE {T}")
            if last and last["d"]:
                used_day = last["d"]
                today_cases = rows(
                    f"SELECT id, title, url, doc_no, category, publish_date, entity, "
                    f"entity_type, level, people, amount, amount_text, laws, summary, "
                    f"keyword, source_label "
                    f"FROM cases WHERE {T} AND publish_date=? "
                    f"ORDER BY source_label, id DESC", (used_day,))

        # 当日指标
        metrics = {
            "day": used_day,
            "new_cases": len(today_cases),
            "new_entities": len({r["entity"] for r in today_cases if r["entity"]}),
            "new_amount_wan": round(
                sum(r["amount"] or 0 for r in today_cases) / 10000.0, 2),
            "by_level": rows(
                f"SELECT COALESCE(level,'未标注') level, COUNT(*) n FROM cases "
                f"WHERE {T} AND publish_date=? GROUP BY level ORDER BY n DESC",
                (used_day,)),
            "by_type": rows(
                f"SELECT entity_type, COUNT(*) n FROM cases "
                f"WHERE {T} AND publish_date=? GROUP BY entity_type ORDER BY n DESC",
                (used_day,)),
            "by_category": rows(
                f"SELECT category, COUNT(*) n FROM cases "
                f"WHERE {T} AND publish_date=? GROUP BY category ORDER BY n DESC",
                (used_day,)),
            "by_source": rows(
                f"SELECT source_label, COUNT(*) n FROM cases "
                f"WHERE {T} AND publish_date=? GROUP BY source_label "
                f"ORDER BY n DESC", (used_day,)),
        }

        # 近 7 天趋势
        week = rows(
            f"SELECT publish_date, COUNT(*) n FROM cases "
            f"WHERE {T} AND publish_date >= date(?, '-6 day') "
            f"GROUP BY publish_date ORDER BY publish_date", (used_day,))

        # 本年累计
        cur_year = date.today().year
        ytd = row1(
            f"SELECT COUNT(*) n, ROUND(SUM(COALESCE(amount,0))/10000.0,2) amount_wan "
            f"FROM cases WHERE {T} AND year=?", (cur_year,))

        # 培训材料（要点部分）
        tr = api_training_today()

        # 历史简报（按日期倒序）
        briefs = rows(
            "SELECT digest_date, new_cases, created_at FROM daily_digest "
            "ORDER BY digest_date DESC LIMIT 60")

        return {
            "today": today, "used_day": used_day,
            "metrics": metrics, "cases": today_cases,
            "week": week, "ytd": ytd,
            "training": tr.get("training", ""),
            "briefs": briefs,
        }
    finally:
        c.close()


@app.get("/api/crawl/log")
def api_crawl_log(limit: int = 50):
    return rows("SELECT * FROM crawl_log ORDER BY id DESC LIMIT ?", (limit,))


@app.get("/api/digests")
def api_digests(limit: int = 60):
    return rows("SELECT digest_date, new_cases, created_at FROM daily_digest "
                "ORDER BY digest_date DESC LIMIT ?", (limit,))


@app.middleware("http")
async def no_cache_middleware(request, call_next):
    """禁用缓存——避免浏览器加载旧版页面导致交互失效。"""
    response = await call_next(request)
    if request.url.path.startswith(("/api/", "/static/")) or \
       request.url.path in ("/", "/index.html"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


# ==================== 页面 ====================
PAGE_VERSION = os.environ.get("PAGE_VERSION", "20261201-1")


@app.get("/", response_class=HTMLResponse)
def index():
    p = os.path.join(WEB_DIR, "index.html")
    if os.path.exists(p):
        with open(p, encoding="utf-8") as f:
            html = f.read()
        # 带版本号的查询串，强制浏览器拉取新页面（避免缓存导致"点了没反应"）
        html = html.replace("</head>",
                            f'<meta name="page-version" content="{PAGE_VERSION}">\n</head>')
        return HTMLResponse(html, headers={
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0",
        })
    return HTMLResponse("<h1>web/index.html 未找到</h1>", status_code=500)


@app.get("/favicon.ico")
def favicon():
    return Response(status_code=204)


if os.path.isdir(WEB_DIR):
    app.mount("/static", StaticFiles(directory=WEB_DIR), name="static")


@app.on_event("startup")
def startup():
    init_db()
    print(f"[启动] 数据库 {DB_PATH}")


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", "8001"))
    uvicorn.run(app, host="0.0.0.0", port=port, log_level="warning")
