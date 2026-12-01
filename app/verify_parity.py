# -*- coding: utf-8 -*-
"""静态模式（GitHub Pages） vs 服务端模式（本地 FastAPI）检索结果交叉比对。

目的：确认两个部署形态给出的筛选结果一致，防止分片模式漏过滤。
比对维度：total / 聚合金额 / 机构数 / 首条记录 id / 跨年区间过滤。
"""
import json
import os
import urllib.parse
import urllib.request

from playwright.sync_api import sync_playwright

LOCAL = "http://127.0.0.1:8001"
PAGE = "http://127.0.0.1:8021/index.html"

CASES = [
    ("默认（仅 target 范围）", {}),
    ("年份 2019", {"year_from": "2019", "year_to": "2019"}),
    ("年份 2020-2021", {"year_from": "2020", "year_to": "2021"}),
    ("关键词 居间人", {"q": "居间人"}),
    ("关键词+年份 2017-2018", {"q": "期货", "year_from": "2017", "year_to": "2018"}),
    ("类别 警示函", {"category": "警示函"}),
    ("主体类型 期货公司", {"entity_type": "期货公司"}),
    ("责任层级 分支机构", {"level": "分支机构"}),
    ("金额区间 10万-50万", {"amount_min": "100000", "amount_max": "500000"}),
    ("排序 金额降序", {"sort": "amount_desc"}),
]

CHROME = None
for v in ("chromium-1248", "chromium-1234"):
    c = os.path.join(os.environ.get("LOCALAPPDATA", ""), "ms-playwright", v, "chrome-win64", "chrome.exe")
    if os.path.exists(c):
        CHROME = c
        break


def api_get(path, params):
    url = LOCAL + path + "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def norm(d):
    """归一化为可比对的指纹。"""
    items = d.get("items") or []
    return {
        "total": d.get("total"),
        "amount_wan": round((d.get("agg") or {}).get("amount_wan") or 0, 2),
        "entities": (d.get("agg") or {}).get("entities"),
        "ids": [i.get("id") for i in items[:10]],
    }


rows = []
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, executable_path=CHROME) if CHROME \
        else p.chromium.launch(headless=True)
    pg = b.new_page(viewport={"width": 1600, "height": 1000})
    pg.goto(PAGE, wait_until="networkidle", timeout=90000)
    pg.wait_for_timeout(2000)
    pg.click("text=历史库查询")
    pg.wait_for_timeout(1500)

    for name, params in CASES:
        base = {"scope": "target", "match_mode": "and", "sort": "date_desc",
                "page": "1", "size": "20"}
        base.update(params)
        # 服务端
        srv = norm(api_get("/api/search", base))
        # 静态：走页面内同一套 apiSearch 逻辑
        st = pg.evaluate("""async (args) => {
            const p = new URLSearchParams(args);
            const d = await apiSearch(p);
            return {total:d.total, agg:d.agg, ids:(d.items||[]).slice(0,10).map(i=>i.id)};
        }""", base)
        cli = {"total": st["total"], "amount_wan": round((st["agg"] or {}).get("amount_wan") or 0, 2),
               "entities": (st["agg"] or {}).get("entities"), "ids": st["ids"]}
        ok = srv == cli
        rows.append((name, ok, srv, cli))

    b.close()

print(f"{'场景':<24}{'结果':<8}{'服务端 total':<14}{'静态 total':<12}{'金额(服务/静态)':<24}{'首条id一致'}")
print("-" * 108)
allok = True
for name, ok, srv, cli in rows:
    amt = f"{srv['amount_wan']} / {cli['amount_wan']}"
    idok = "是" if srv["ids"] == cli["ids"] else "否"
    if not ok:
        allok = False
    print(f"{name:<24}{'一致' if ok else '不一致!':<8}{srv['total']:<14}{cli['total']:<12}{amt:<24}{idok}")
print("-" * 108)
print("总体:", "全部一致 ✅" if allok else "存在差异 ❌")
