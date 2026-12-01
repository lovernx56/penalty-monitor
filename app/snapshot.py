# -*- coding: utf-8 -*-
"""生成离线静态快照。

产出单文件 HTML（数据内嵌），双击即可查看：
  · 当日简报（今日新增案例 + 简报正文 + 历史简报）
  · 历史库查询（3000 条近期案例本地检索）

不需要后端服务、不需要网络，可直接转发。
"""
import json
import os
import sys
from datetime import date, datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from db import get_conn, init_db
from stats import build_stats
from training import generate_training

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(BASE, "web")
OUT = os.path.join(BASE, "penalty-monitor-offline.html")
HISTORY_START = 2017
T = "is_target = 1"


def build_snapshot():
    init_db()
    c = get_conn()
    try:
        cur_year = date.today().year
        today = date.today().isoformat()

        # ---- 概览 ----
        overview = {
            "total": c.execute(f"SELECT COUNT(*) c FROM cases WHERE {T}").fetchone()[0],
            "all_total": c.execute("SELECT COUNT(*) c FROM cases").fetchone()[0],
            "ytd": c.execute(f"SELECT COUNT(*) c FROM cases WHERE {T} AND year=?",
                             (cur_year,)).fetchone()[0],
            "ytd_amount": c.execute(
                f"SELECT ROUND(SUM(COALESCE(amount,0))/10000.0,2) a FROM cases "
                f"WHERE {T} AND year=?", (cur_year,)).fetchone()[0] or 0,
            "futures": c.execute(
                f"SELECT COUNT(*) c FROM cases WHERE {T} AND entity_type='期货公司'"
            ).fetchone()[0],
            "security": c.execute(
                f"SELECT COUNT(*) c FROM cases WHERE {T} AND entity_type='证券公司'"
            ).fetchone()[0],
            "branch": c.execute(
                f"SELECT COUNT(*) c FROM cases WHERE {T} AND level='分支机构'").fetchone()[0],
            "executive": c.execute(
                f"SELECT COUNT(*) c FROM cases WHERE {T} AND level='负责人'").fetchone()[0],
            "staff": c.execute(
                f"SELECT COUNT(*) c FROM cases WHERE {T} AND level='员工'").fetchone()[0],
            "entities": c.execute(
                f"SELECT COUNT(DISTINCT entity) c FROM cases WHERE {T} "
                "AND entity<>''").fetchone()[0],
            "last_update": c.execute("SELECT MAX(publish_date) d FROM cases").fetchone()[0],
            "history_start": HISTORY_START,
            "current_year": cur_year,
        }

        # ---- 简报数据 ----
        used_day = today
        today_cases = [dict(r) for r in c.execute(
            f"SELECT id,title,url,doc_no,category,publish_date,entity,entity_type,"
            f"level,people,amount,amount_text,laws,summary,keyword,source_label "
            f"FROM cases WHERE {T} AND publish_date=? "
            f"ORDER BY source_label, id DESC", (today,))]
        if not today_cases:
            last = c.execute(f"SELECT MAX(publish_date) d FROM cases WHERE {T}").fetchone()
            if last and last[0]:
                used_day = last[0]
                today_cases = [dict(r) for r in c.execute(
                    f"SELECT id,title,url,doc_no,category,publish_date,entity,entity_type,"
                    f"level,people,amount,amount_text,laws,summary,keyword,source_label "
                    f"FROM cases WHERE {T} AND publish_date=? "
                    f"ORDER BY source_label, id DESC", (used_day,))]

        def grp(col, day):
            return [dict(r) for r in c.execute(
                f"SELECT COALESCE({col},'未标注') {col}, COUNT(*) n FROM cases "
                f"WHERE {T} AND publish_date=? GROUP BY {col} ORDER BY n DESC", (day,))]

        metrics = {
            "day": used_day,
            "new_cases": len(today_cases),
            "new_entities": len({r["entity"] for r in today_cases if r["entity"]}),
            "new_amount_wan": round(
                sum(r["amount"] or 0 for r in today_cases) / 10000.0, 2),
            "by_level": grp("level", used_day),
            "by_type": [dict(r) for r in c.execute(
                f"SELECT entity_type, COUNT(*) n FROM cases WHERE {T} AND publish_date=? "
                "GROUP BY entity_type ORDER BY n DESC", (used_day,))],
            "by_category": grp("category", used_day),
            "by_source": [dict(r) for r in c.execute(
                f"SELECT source_label, COUNT(*) n FROM cases WHERE {T} AND publish_date=? "
                "GROUP BY source_label ORDER BY n DESC", (used_day,))],
        }
        week = [dict(r) for r in c.execute(
            f"SELECT publish_date, COUNT(*) n FROM cases WHERE {T} AND "
            "publish_date >= date(?, '-6 day') GROUP BY publish_date ORDER BY publish_date",
            (used_day,))]
        ytd = dict(c.execute(
            f"SELECT COUNT(*) n, ROUND(SUM(COALESCE(amount,0))/10000.0,2) amount_wan "
            f"FROM cases WHERE {T} AND year=?", (cur_year,)).fetchone())

        st = build_stats(c, HISTORY_START)
        training = generate_training(c, st)

        # ---- 案例库（供离线检索）----
        cases = [dict(r) for r in c.execute(
            f"SELECT title, url, publish_date, year, category, entity, entity_type, "
            f"level, amount, amount_text, people, doc_no, summary, source_label, keyword "
            f"FROM cases WHERE {T} ORDER BY publish_date DESC, id DESC LIMIT 3000")]

        # ---- 筛选项 ----
        facets = {
            "years": [r["year"] for r in c.execute(
                "SELECT DISTINCT year FROM cases WHERE year IS NOT NULL ORDER BY year DESC")],
            "categories": [r["category"] for r in c.execute(
                "SELECT DISTINCT category FROM cases WHERE category<>'' ORDER BY category")],
            "entity_types": [r["entity_type"] for r in c.execute(
                "SELECT DISTINCT entity_type FROM cases WHERE entity_type<>'' ORDER BY entity_type")],
            "levels": [r["level"] for r in c.execute(
                "SELECT DISTINCT level FROM cases WHERE level IS NOT NULL AND level<>'' "
                "ORDER BY level")],
            "sources": [r["source_label"] for r in c.execute(
                "SELECT DISTINCT source_label FROM cases ORDER BY source_label")],
            "laws": [r["law"] for r in c.execute(
                "SELECT DISTINCT t.value law FROM cases c, json_each(c.laws_json) t "
                "ORDER BY t.value")][:60],
            "themes": [r["theme"] for r in c.execute(
                "SELECT DISTINCT t.value theme FROM cases c, json_each(c.keyword_json) t "
                "WHERE t.value NOT LIKE '《%' ORDER BY t.value")][:60],
        }
        briefs = [dict(r) for r in c.execute(
            "SELECT digest_date, new_cases, created_at FROM daily_digest "
            "ORDER BY digest_date DESC LIMIT 60")]

        return {"overview": overview,
                "briefing": {"today": today, "used_day": used_day,
                             "metrics": metrics, "cases": today_cases,
                             "week": week, "ytd": ytd, "training": training},
                "briefs": briefs, "cases": cases, "facets": facets,
                "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
    finally:
        c.close()


OFFLINE_JS = """
<script id="snapshot-data" type="application/json">__SNAPSHOT__</script>
<script>
(function(){
  const SNAP = JSON.parse(document.getElementById('snapshot-data').textContent);
  const origFetch = window.fetch;
  window.fetch = function(url, opts){
    const u = String(url);
    if (u.indexOf('/api/') >= 0){
      if (u.indexOf('/api/briefing') >= 0) return Promise.resolve({ok:true, json:()=>Promise.resolve(
        Object.assign({}, SNAP.briefing, {briefs: SNAP.briefs}))});
      if (u.indexOf('/api/overview') >= 0) return Promise.resolve({ok:true, json:()=>Promise.resolve(SNAP.overview)});
      if (u.indexOf('/api/training/today') >= 0) return Promise.resolve({ok:true, json:()=>Promise.resolve({training:SNAP.briefing.training})});
      if (u.indexOf('/api/training') >= 0) return Promise.resolve({ok:true, json:()=>Promise.resolve(
        SNAP.briefs.map(b=>({digest_date:b.digest_date,new_cases:b.new_cases,training:SNAP.briefing.training})))});
      if (u.indexOf('/api/facets') >= 0) return Promise.resolve({ok:true, json:()=>Promise.resolve(SNAP.facets)});
      if (u.indexOf('/api/search') >= 0){
        const q = new URLSearchParams(u.split('?')[1]||'');
        let items = SNAP.cases;
        const kw = (q.get('q')||'').trim();
        if(kw){ const ts=kw.split(/\\s+/);
          items = items.filter(r => ts.every(t =>
            [r.title,r.entity,r.people,r.doc_no,r.summary,r.keyword,r.source_label]
              .some(v=>String(v||'').includes(t)))); }
        const et=q.get('entity_type'); if(et) items=items.filter(r=>r.entity_type===et);
        const lv=q.get('level'); if(lv) items=items.filter(r=>r.level===lv);
        const yf=q.get('year_from'); if(yf) items=items.filter(r=>r.year>=+yf||!r.year);
        const yt=q.get('year_to');   if(yt) items=items.filter(r=>r.year<=+yt||!r.year);
        const cat=q.get('category'); if(cat) items=items.filter(r=>r.category===cat);
        return Promise.resolve({ok:true, json:()=>Promise.resolve({
          total:items.length, page:1, size:items.length, pages:1, items:items,
          agg:{amount_wan:0, entities:new Set(items.map(i=>i.entity).filter(Boolean)).size}})});
      }
      return Promise.resolve({ok:true, json:()=>Promise.resolve([])});
    }
    return origFetch(url, opts);
  };
})();
</script>
"""


def render(snap):
    with open(os.path.join(WEB, "index.html"), encoding="utf-8") as f:
        html = f.read()
    payload = json.dumps(snap, ensure_ascii=False).replace("</script>", "<\\/script>")
    offline = OFFLINE_JS.replace("__SNAPSHOT__", payload)
    html = html.replace("</head>", offline + "\n</head>")
    html = html.replace(
        "<small>监管对期货公司、证券公司的处罚 · 2017 年至今</small>",
        "<small>监管对期货公司、证券公司的处罚 · 2017 年至今 · 离线快照 "
        + snap["generated_at"] + "</small>")
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(html)
    return OUT


if __name__ == "__main__":
    snap = build_snapshot()
    out = render(snap)
    print(f"离线快照已生成：{out}"
          f"（{os.path.getsize(out)/1024/1024:.1f} MB）")
    print(f"数据时间：{snap['generated_at']}　"
          f"目标案例 {snap['overview']['total']} 条　"
          f"简报日期 {snap['briefing']['used_day']}")
