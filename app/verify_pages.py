# -*- coding: utf-8 -*-
"""静态站点（GitHub Pages 形态）页面级端到端验证：
   页签切换、简报渲染、历史库查询、分面下拉、复制/下载入口。"""
import os

from playwright.sync_api import sync_playwright

URL = os.environ.get("VERIFY_URL", "http://127.0.0.1:8021/index.html")
errs = []

CHROME = None
for v in ("chromium-1248", "chromium-1234"):
    c = os.path.join(os.environ.get("LOCALAPPDATA", ""), "ms-playwright", v, "chrome-win64", "chrome.exe")
    if os.path.exists(c):
        CHROME = c
        break

with sync_playwright() as p:
    b = p.chromium.launch(headless=True, executable_path=CHROME) if CHROME \
        else p.chromium.launch(headless=True)
    pg = b.new_page(viewport={"width": 1600, "height": 1000})
    pg.on("console", lambda m: errs.append(f"[console.{m.type}] {m.text}")
          if m.type in ("error", "warning") else None)
    pg.on("pageerror", lambda e: errs.append(f"[pageerror] {e}"))
    pg.on("requestfailed", lambda r: errs.append(f"[reqfail] {r.url} {r.failure}"))

    pg.goto(URL, wait_until="networkidle", timeout=90000)
    pg.wait_for_timeout(2000)

    # --- 页签 1：当日简报 ---
    print("标题:", pg.title())
    print("默认页签:", pg.evaluate("() => document.body.className"))
    brief = pg.inner_text("#briefBody")
    print("简报正文字符数:", len(brief))
    print("简报首行:", brief.split("\n")[0][:60])
    kpis = pg.eval_on_selector_all(".kpi", "els=>els.map(e=>e.innerText.replace(/\\s+/g,' ').trim())")
    print("指标卡:", kpis)
    today_cases = pg.eval_on_selector_all("#todayCases .case", "els=>els.length")
    print("当日案例卡片数:", today_cases)

    # 历史简报回溯
    links = pg.eval_on_selector_all("#tblBriefs a[data-d]", "els=>els.map(e=>e.dataset.d)")
    print("历史简报可选日期:", links)
    if links:
        pg.click("#tblBriefs a[data-d]")
        pg.wait_for_timeout(1500)
        print("回溯后正文字符数:", len(pg.inner_text("#briefBody")))

    # --- 页签 2：历史库查询 ---
    pg.click("text=历史库查询")
    pg.wait_for_timeout(3000)
    print("\n切页后 body class:", pg.evaluate("() => document.body.className"),
          "| hash:", pg.evaluate("() => location.hash"))
    r = pg.evaluate("""() => ({
        title: document.querySelector('#resTitle')?.innerText,
        agg: document.querySelector('#resAgg')?.innerText,
        rows: document.querySelectorAll('#results > .case').length,
        yf: document.querySelector('#f_yf')?.value,
        yt: document.querySelector('#f_yt')?.value,
        opts_year: document.querySelector('#f_yf')?.options.length,
        scopeOpts: [...(document.querySelector('#f_scope')?.options||[])].map(o=>o.value),
        catOpts: document.querySelector('#f_cat')?.options.length,
        etOpts: document.querySelector('#f_et')?.options.length,
        lawOpts: document.querySelector('#f_law')?.options.length,
    })""")
    print("查询页状态:", r)

    # 关键词搜索
    pg.fill("#f_q", "居间人")
    pg.click("#btnSearch")
    pg.wait_for_timeout(2500)
    print("搜索'居间人':", pg.evaluate("() => document.querySelector('#resTitle').innerText"),
          "|", pg.evaluate("() => document.querySelector('#resAgg').innerText"))

    # 机构精确筛选
    pg.fill("#f_q", "")
    pg.fill("#f_ent", "东莞证券")
    pg.click("#btnSearch")
    pg.wait_for_timeout(2500)
    print("机构'东莞证券':", pg.evaluate("() => document.querySelector('#resTitle').innerText"))

    # 重置
    pg.click("#btnReset")
    pg.wait_for_timeout(2500)
    print("重置后:", pg.evaluate("() => document.querySelector('#resTitle').innerText"),
          "| 年份区间:", pg.evaluate("() => [document.querySelector('#f_yf').value, document.querySelector('#f_yt').value]"))

    # 分页
    pg.click("#btnSearch")
    pg.wait_for_timeout(2500)
    pager = pg.eval_on_selector_all("#pager button", "els=>els.map(e=>e.innerText)")
    print("分页按钮:", pager[:8])
    if len(pager) > 1:
        pg.click("#pager button:nth-child(3)")
        pg.wait_for_timeout(2000)
        print("翻页后:", pg.evaluate("() => document.querySelector('#resTitle').innerText"))

    pg.screenshot(path="pages_search.png", full_page=False)
    pg.click("text=当日简报")
    pg.wait_for_timeout(1500)
    pg.screenshot(path="pages_home.png", full_page=False)
    b.close()

print("\n=== 控制台/网络异常 ===")
print("\n".join(errs[:25]) if errs else " 无")
