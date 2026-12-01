# -*- coding: utf-8 -*-
"""每日培训内容生成。

按日推送的合规培训材料：当日新案例精读 + 高频违规主题 + 考点。
面向期货公司/证券公司的合规、风控、营业部负责人。
"""
import json
from datetime import date, timedelta

from db import now


def _fmt_wan(v):
    if not v:
        return "—"
    return f"{v/10000:.1f}万元" if v >= 10000 else f"{v:.0f}元"


def generate_training(conn, stats):
    """生成当日培训内容（Markdown 文本）。"""
    today = date.today()
    d = today.isoformat()
    lines = []

    # ---------- 当日新案例 ----------
    rows = conn.execute(
        "SELECT id, title, source_label, publish_date, category, entity, entity_type,"
        " level, people, amount, amount_text, doc_no, laws, summary, url, keyword "
        "FROM cases WHERE is_target = 1 AND (publish_date = ? OR id IN ("
        "  SELECT id FROM cases WHERE is_target = 1 ORDER BY id DESC LIMIT 5)) "
        "ORDER BY publish_date DESC, id DESC LIMIT 6", (d,)).fetchall()

    ytd_n = (stats.get("ytd") or {}).get("n") or 0
    ytd_amt = (stats.get("ytd") or {}).get("amount_wan") or 0

    lines.append(f"# 期货/证券监管处罚当日简报　{d}")
    lines.append("")
    lines.append(f"**本日主题**：监管对期货公司/证券公司的处罚案例　|　"
                 f"**{today.year}年至今累计**：{ytd_n} 件，罚款合计 {ytd_amt:.1f} 万元")
    lines.append("")
    lines.append("> 统计口径：仅统计被处罚对象为期货公司/证券公司（含营业部、分公司、"
                 "董监高负责人、从业人员）的案例。")
    lines.append("")
    lines.append("---")
    lines.append("")

    # ---------- 一、案例精读 ----------
    lines.append("## 一、今日新增处罚案例")
    lines.append("")
    if rows:
        for i, r in enumerate(rows, 1):
            et = r["entity_type"] or ""
            lines.append(f"### 案例 {i}｜{r['title'] or '（无标题）'}")
            lines.append("")
            lines.append(f"- **来源**：{r['source_label']}　|　**文号**：{r['doc_no'] or '—'}"
                         f"　|　**日期**：{r['publish_date'] or '—'}")
            lines.append(f"- **处罚类型**：{r['category'] or '—'}")
            if r["entity"]:
                lines.append(f"- **涉事机构**：{r['entity']}（{et}）")
            if r["level"]:
                lines.append(f"- **责任层级**：{r['level']}")
            if r["people"]:
                lines.append(f"- **责任人**：{r['people']}")
            if r["amount"]:
                lines.append(f"- **罚没金额**：{_fmt_wan(r['amount'])}　（{r['amount_text'] or ''}）")
            if r["laws"]:
                lines.append(f"- **违反条款**：{r['laws']}")
            if r["keyword"]:
                tags = [t for t in (r["keyword"] or "").split("|")
                        if t and t not in (et, r["category"] or "", r["entity"] or "")
                        and not t.startswith("《")]
                if tags:
                    lines.append(f"- **违规标签**：{'、'.join(tags[:8])}")
            if r["summary"]:
                lines.append(f"- **违法事实摘要**：{r['summary'][:400]}")
            lines.append(f"- **原文**：{r['url'] or '—'}")
            lines.append("")
    else:
        lines.append("今日无新增处罚案例，沿用近期高频案例开展复习。")
        lines.append("")

    # ---------- 二、年度处罚趋势 ----------
    lines.append("## 二、年度处罚趋势")
    lines.append("")
    by_year = stats.get("by_year") or []
    if by_year:
        lines.append("| 年度 | 处罚件数 | 涉及金额（万元） |")
        lines.append("| --- | ---: | ---: |")
        for y in by_year:
            lines.append(f"| {y['year']} | {y['n']} | {y['amount_wan'] or 0:,.1f} |")
        lines.append("")
        if len(by_year) >= 2:
            recent = by_year[-1]["n"]
            prev = by_year[-2]["n"]
            if prev:
                delta = (recent - prev) / prev * 100
                direction = "上升" if delta > 0 else ("下降" if delta < 0 else "基本持平")
                lines.append(f"**趋势提示**：最近一年 {recent} 件，较上年 {prev} 件{direction}"
                             f"（{delta:+.1f}%）。"
                             + ("监管高压态势延续，需重点关注高频违规领域。" if delta > 0
                                else "处罚节奏有所放缓，但存量合规风险仍需常态化管控。"))
                lines.append("")

    # ---------- 三、本年度违规主题 ----------
    lines.append("## 三、本年度高频违规主题")
    lines.append("")
    themes = (stats.get("ytd") or {}).get("themes") or []
    if themes:
        lines.append("| 违规主题 | 件数 |")
        lines.append("| --- | ---: |")
        for t in themes[:10]:
            lines.append(f"| {t['theme']} | {t['n']} |")
        lines.append("")
    else:
        lines.append("本年度暂未识别到期货/证券机构类违规主题标签。")
        lines.append("")

    # ---------- 四、重点机构风险提示 ----------
    top = (stats.get("ytd") or {}).get("top_entities") or []
    if top:
        lines.append("## 四、重点关注机构")
        lines.append("")
        lines.append("| 机构 | 类型 | 本年处罚件数 | 罚没（万元） |")
        lines.append("| --- | --- | ---: | ---: |")
        for t in top[:8]:
            lines.append(f"| {t['entity']} | {t['entity_type']} | {t['n']} | "
                         f"{t['amount_wan'] or 0:,.1f} |")
        lines.append("")

    # ---------- 五、责任层级分布（本次改造重点）----------
    levels = (stats.get("ytd") or {}).get("level") or []
    all_levels = stats.get("all_level") or []
    if levels:
        lines.append("## 五、责任层级分布")
        lines.append("")
        lines.append("监管追责已从机构本部下沉至营业部与从业人员，"
                     "各层级需分别建立对应的合规防线。")
        lines.append("")
        lines.append("| 责任层级 | 本年度 | 2017 至今 | 说明 |")
        lines.append("| --- | ---: | ---: | --- |")
        notes = {
            "机构": "公司本部——制度、内控、系统性管理",
            "分支机构": "营业部/分公司——获客前端、留痕、适当性",
            "负责人": "董监高/分支机构负责人——责任不可转移",
            "员工": "从业人员——执业行为、居间与营销",
        }
        all_map = {x["level"]: x["n"] for x in all_levels}
        for lv in levels:
            name = lv["level"]
            lines.append(f"| {name} | {lv['n']} | {all_map.get(name, 0)} | "
                         f"{notes.get(name, '')} |")
        lines.append("")

    # ---------- 六、培训要点 ----------
    lines.append("## 六、合规提示要点")
    lines.append("")
    pts = build_points(stats, rows)
    for i, p in enumerate(pts, 1):
        lines.append(f"{i}. {p}")
    lines.append("")

    lines.append("---")
    lines.append("")
    lines.append(f"数据来源：证监会及36家地方证监局、中国期货业协会公开处罚信息　|　"
                 f"生成时间：{now()}　|　本简报由系统自动生成，每日 09:00 更新")
    return "\n".join(lines)


def build_points(stats, rows):
    """根据数据生成针对性培训要点。"""
    pts = []
    themes = (stats.get("ytd") or {}).get("themes") or []
    if themes:
        top3 = "、".join(t["theme"] for t in themes[:3])
        pts.append(f"【重点】本年度处罚最集中的违规主题为 {top3}，"
                   f"请对应条线自查是否存在同类问题，限期反馈整改情况。")
    cat = (stats.get("ytd") or {}).get("category") or []
    if cat:
        c0 = cat[0]
        pts.append(f"【口径】本年度处罚类型以「{c0['category']}」为主（{c0['n']} 件），"
                   f"提示监管关注点集中于该领域，合规检查应相应加大力度。")
    # 层级维度
    levels = (stats.get("ytd") or {}).get("level") or []
    if levels:
        lm = {x["level"]: x["n"] for x in levels}
        branch = lm.get("分支机构", 0)
        ex = lm.get("负责人", 0)
        staff = lm.get("员工", 0)
        if branch:
            pts.append(f"【层级】本年度分支机构（营业部/分公司）受罚 {branch} 件，"
                       f"占总处罚的 {branch/max(1,sum(lm.values()))*100:.0f}%，"
                       f"获客前端（营销留痕、客户适当性、居间管理）是主要风险点。")
        if ex:
            pts.append(f"【双罚】董监高及分支机构负责人受罚 {ex} 件，"
                       f"总部对分支机构的最终管理责任已实质化，"
                       f"关键岗位责任不可转移，需纳入绩效考核。")
        if staff:
            pts.append(f"【人员】从业人员受罚 {staff} 件，"
                       f"执业行为管理、员工行为自查须落实到人，"
                       f"建议开展全员合规承诺与留痕抽查。")
    # 从具体案例提炼
    themes_seen = []
    for r in rows:
        for t in (r["keyword"] or "").split("|"):
            if t and not t.startswith("《") and t not in themes_seen \
                    and t not in (r["entity_type"] or "", r["category"] or "") \
                    and len(t) > 2:
                themes_seen.append(t)
    if themes_seen:
        pts.append(f"【案例】本日案例涉及 {('、'.join(themes_seen[:4]))} 等问题，"
                   f"请对照本部门业务链路排查同类风险点，特别是分支机构与互联网营销环节。")
    pts.append("【留痕】互联网营销、居间业务、客户适当性三处留痕不足仍是高频触发点，"
               "要求营销话术、推广素材、居间合同、客户风险测评资料完整可查。")
    pts.append("【自检】建议各部门每周对照本平台最新案例做一次自查，"
               "发现同类隐患立即整改并向合规部门报备。")
    return pts
