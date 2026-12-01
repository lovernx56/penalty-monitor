# -*- coding: utf-8 -*-
"""统计聚合：按年、按机构类型、按处罚类别、按地区等维度汇总。"""
import json
from datetime import date, datetime

from db import now

HISTORY_START = 2017


def _q(conn, sql, args=()):
    return [dict(r) for r in conn.execute(sql, args).fetchall()]


def build_stats(conn, start_year=HISTORY_START):
    """构建统计包。

    平台主口径：仅统计被处罚对象为期货公司 / 证券公司的案例
    （含其分支机构、董监高负责人、从业人员），is_target=1。
    """
    cur_year = date.today().year
    T = "is_target = 1"
    st = {
        "generated_at": now(),
        "history_start": start_year,
        "current_year": cur_year,
        "total": conn.execute("SELECT COUNT(*) c FROM cases").fetchone()["c"],
        "target_total": conn.execute(
            f"SELECT COUNT(*) c FROM cases WHERE {T}").fetchone()["c"],
    }

    # ---- 口径说明 ----
    st["caliber_note"] = (
        "本平台统计口径为「监管对期货公司/证券公司的处罚」，"
        "覆盖四个责任层级：机构本部、分支机构（营业部/分公司）、"
        "董监高负责人、从业人员。上市公司、基金公司等其他主体的处罚不纳入，"
        "仅在切换为「全部主体」视图时可见。"
    )

    # --- 年度分布（历史全区间）---
    st["by_year"] = _q(conn,
        "SELECT year, COUNT(*) n, "
        "SUM(CASE WHEN amount IS NOT NULL THEN 1 ELSE 0 END) n_amount, "
        "ROUND(SUM(COALESCE(amount,0))/10000.0,2) amount_wan "
        f"FROM cases WHERE {T} AND year IS NOT NULL AND year>=? "
        "GROUP BY year ORDER BY year", (start_year,))

    # --- 本年度至今（核心口径）---
    ytd = _q(conn,
        "SELECT COUNT(*) n, "
        "ROUND(SUM(COALESCE(amount,0))/10000.0,2) amount_wan, "
        "COUNT(DISTINCT entity) entities "
        f"FROM cases WHERE {T} AND year=?", (cur_year,))
    st["ytd"] = ytd[0] if ytd else {}
    st["ytd"]["category"] = _q(conn,
        f"SELECT category, COUNT(*) n FROM cases WHERE {T} AND year=? "
        "GROUP BY category ORDER BY n DESC", (cur_year,))
    st["ytd"]["entity_type"] = _q(conn,
        f"SELECT entity_type, COUNT(*) n FROM cases WHERE {T} AND year=? "
        "GROUP BY entity_type ORDER BY n DESC", (cur_year,))
    st["ytd"]["level"] = _q(conn,
        f"SELECT COALESCE(level,'未标注') level, COUNT(*) n FROM cases "
        f"WHERE {T} AND year=? GROUP BY level ORDER BY n DESC", (cur_year,))
    st["ytd"]["source"] = _q(conn,
        f"SELECT source_label, COUNT(*) n FROM cases WHERE {T} AND year=? "
        "GROUP BY source_label ORDER BY n DESC LIMIT 25", (cur_year,))
    st["ytd"]["month"] = _q(conn,
        f"SELECT substr(publish_date,1,7) m, COUNT(*) n FROM cases "
        f"WHERE {T} AND year=? GROUP BY m ORDER BY m", (cur_year,))
    st["ytd"]["themes"] = _q(conn,
        "SELECT theme, COUNT(*) n FROM ("
        " SELECT c.id, t.value theme FROM cases c, json_each(c.keyword_json) t "
        f" WHERE {T} AND c.year=?"
        ") GROUP BY theme ORDER BY n DESC LIMIT 15", (cur_year,))
    st["ytd"]["top_entities"] = _q(conn,
        "SELECT entity, entity_type, COUNT(*) n, "
        "ROUND(SUM(COALESCE(amount,0))/10000.0,2) amount_wan "
        f"FROM cases WHERE {T} AND year=? AND entity<>'' "
        "GROUP BY entity, entity_type ORDER BY n DESC LIMIT 20", (cur_year,))

    # --- 全历史：主体类型分布（仅目标口径）---
    st["all_entity_type"] = _q(conn,
        f"SELECT entity_type, COUNT(*) n FROM cases WHERE {T} "
        "GROUP BY entity_type ORDER BY n DESC")

    # --- 全历史：责任层级分布 ---
    st["all_level"] = _q(conn,
        f"SELECT COALESCE(level,'未标注') level, COUNT(*) n FROM cases "
        f"WHERE {T} GROUP BY level ORDER BY n DESC")

    # --- 严格处罚口径：行政处罚 + 市场禁入（可与官方通报对标）---
    st["strict_by_year"] = _q(conn,
        "SELECT year, COUNT(*) n, "
        "ROUND(SUM(COALESCE(amount,0))/10000.0,2) amount_wan "
        f"FROM cases WHERE {T} AND year>=? AND category IN ('行政处罚','市场禁入') "
        "GROUP BY year ORDER BY year", (start_year,))

    # --- 市场禁入认定（含 2024 起并入行政处罚决定书的文书）---
    st["ban_by_year"] = _q(conn,
        "SELECT year, COUNT(*) n FROM cases "
        f"WHERE {T} AND year>=? AND (category='市场禁入' OR ban_involved=1) "
        "GROUP BY year ORDER BY year", (start_year,))

    # --- 全历史：处罚类别分布 ---
    st["all_category"] = _q(conn,
        f"SELECT category, COUNT(*) n FROM cases WHERE {T} "
        "GROUP BY category ORDER BY n DESC")

    # --- 期货 vs 证券 ---
    st["fin_institution"] = _q(conn,
        "SELECT entity_type, COUNT(*) n, "
        "ROUND(SUM(COALESCE(amount,0))/10000.0,2) amount_wan, "
        "COUNT(DISTINCT entity) entities "
        f"FROM cases WHERE {T} AND year>=? "
        "GROUP BY entity_type", (start_year,))
    st["fin_yearly"] = _q(conn,
        "SELECT year, entity_type, COUNT(*) n FROM cases "
        f"WHERE {T} AND year>=? "
        "GROUP BY year, entity_type ORDER BY year", (start_year,))
    st["fin_yearly_amount"] = _q(conn,
        "SELECT year, ROUND(SUM(COALESCE(amount,0))/10000.0,2) amount_wan "
        f"FROM cases WHERE {T} AND year>=? "
        "GROUP BY year ORDER BY year", (start_year,))
    st["fin_top_entities"] = _q(conn,
        "SELECT entity, entity_type, COUNT(*) n, "
        "ROUND(SUM(COALESCE(amount,0))/10000.0,2) amount_wan "
        f"FROM cases WHERE {T} AND year>=? AND entity<>'' "
        "GROUP BY entity, entity_type ORDER BY n DESC LIMIT 30", (start_year,))

    # --- 主题违规分布（目标口径，全历史）---
    st["fin_themes"] = _q(conn,
        "SELECT theme, COUNT(*) n FROM ("
        " SELECT c.id, t.value theme FROM cases c, json_each(c.keyword_json) t "
        f" WHERE {T} AND c.year>=?"
        ") GROUP BY theme ORDER BY n DESC LIMIT 20", (start_year,))

    # --- 依据法律分布 ---
    st["laws"] = _q(conn,
        "SELECT law, COUNT(*) n FROM ("
        " SELECT c.id, t.value law FROM cases c, json_each(c.laws_json) t "
        f" WHERE {T} AND c.year>=?"
        ") GROUP BY law ORDER BY n DESC LIMIT 20", (start_year,))

    # --- 数据来源分布 ---
    st["sources"] = _q(conn,
        f"SELECT source_label, COUNT(*) n FROM cases WHERE {T} "
        "GROUP BY source_label ORDER BY n DESC LIMIT 30")

    # --- 最近 30 天新增 ---
    st["recent30"] = _q(conn,
        "SELECT publish_date, COUNT(*) n FROM cases "
        f"WHERE {T} AND publish_date >= date('now','-30 day') "
        "GROUP BY publish_date ORDER BY publish_date")

    return st


def save_digest(conn, stats, new_cases, training):
    """保存每日快照 + 培训内容。"""
    d = date.today().isoformat()
    conn.execute(
        "INSERT INTO daily_digest (digest_date, stats_json, new_cases, training, created_at) "
        "VALUES (?,?,?,?,?) ON CONFLICT(digest_date) DO UPDATE SET "
        "stats_json=excluded.stats_json, new_cases=excluded.new_cases, "
        "training=excluded.training",
        (d, json.dumps(stats, ensure_ascii=False), new_cases, training, now()))
    conn.execute("INSERT INTO training_log (train_date, content, created_at) VALUES (?,?,?)",
                 (d, training, now()))
    conn.commit()
