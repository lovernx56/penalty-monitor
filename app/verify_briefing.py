# -*- coding: utf-8 -*-
"""静态模式与服务端模式的「当日简报」一致性比对。"""
import json
import os
import urllib.request

from playwright.sync_api import sync_playwright

CHROME = None
for v in ("chromium-1248", "chromium-1234"):
    c = os.path.join(os.environ.get("LOCALAPPDATA", ""), "ms-playwright", v, "chrome-win64", "chrome.exe")
    if os.path.exists(c):
        CHROME = c
        break

with urllib.request.urlopen("http://127.0.0.1:8001/api/briefing", timeout=60) as r:
    srv = json.loads(r.read().decode("utf-8"))

with sync_playwright() as p:
    b = p.chromium.launch(headless=True, executable_path=CHROME) if CHROME \
        else p.chromium.launch(headless=True)
    pg = b.new_page(viewport={"width": 1440, "height": 900})
    pg.goto("http://127.0.0.1:8021/index.html", wait_until="networkidle", timeout=90000)
    pg.wait_for_timeout(2000)
    cli = pg.evaluate("""async () => {
        const d = await apiBriefing();
        return {today:d.today, used_day:d.used_day, metrics:d.metrics,
                week:d.week, ytd:d.ytd,
                caseIds:(d.cases||[]).map(c=>c.id)};
    }""")
    b.close()

print("=== 简报一致性 ===")
checks = [
    ("today", srv["today"], cli["today"]),
    ("used_day", srv["used_day"], cli["used_day"]),
    ("当日新增数", srv["metrics"]["new_cases"], cli["metrics"]["new_cases"]),
    ("涉事机构数", srv["metrics"]["new_entities"], cli["metrics"]["new_entities"]),
    ("当日金额(万)", srv["metrics"]["new_amount_wan"], cli["metrics"]["new_amount_wan"]),
    ("本年累计数", srv["ytd"]["n"], cli["ytd"]["n"]),
    ("本年金额(万)", srv["ytd"]["amount_wan"], cli["ytd"]["amount_wan"]),
]
ok = True
for name, a, c in checks:
    same = a == c
    ok = ok and same
    print(f"{'✓' if same else '✗'} {name:<14} 服务端={a}  静态={c}")

# 责任层级/类型/类别/来源分组
for key, label in [("by_level", "责任层级"), ("by_type", "主体类型"),
                   ("by_category", "处罚类别"), ("by_source", "数据来源")]:
    a = {x.get("level") or x.get("entity_type") or x.get("category") or x.get("source_label"): x["n"]
         for x in srv["metrics"][key]}
    c = {x.get("level") or x.get("entity_type") or x.get("category") or x.get("source_label"): x["n"]
         for x in cli["metrics"][key]}
    same = a == c
    ok = ok and same
    print(f"{'✓' if same else '✗'} {label:<14} 服务端={a}  静态={c}")

# 近 7 日趋势
wa = {x["publish_date"]: x["n"] for x in srv["week"]}
wc = {x["publish_date"]: x["n"] for x in cli["week"]}
same = wa == wc
ok = ok and same
print(f"{'✓' if same else '✗'} 近7日趋势    服务端={wa}  静态={wc}")

# 当日案例 id
sa = [x["id"] for x in srv["cases"]]
sc = cli["caseIds"]
same = sorted(sa) == sorted(sc)
ok = ok and same
print(f"{'✓' if same else '✗'} 当日案例id   服务端={sorted(sa)}  静态={sorted(sc)}")

print("\n总体:", "全部一致 ✅" if ok else "存在差异 ❌")
