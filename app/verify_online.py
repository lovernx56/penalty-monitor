# -*- coding: utf-8 -*-
"""线上 GitHub Pages 站点回归验证（修复后）。"""
import os

from playwright.sync_api import sync_playwright

URL = os.environ.get("VERIFY_URL", "https://lovernx56.github.io/penalty-monitor/")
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

    pg.goto(URL, wait_until="networkidle", timeout=120000)
    pg.wait_for_timeout(2500)

    print("标题:", pg.title(), "| 默认页签:", pg.evaluate("() => document.body.className"))
    print("指标卡:", pg.eval_on_selector_all(".kpi", "els=>els.map(e=>e.innerText.replace(/\\s+/g,' ').trim())"))
    print("当日案例卡片:", pg.eval_on_selector_all("#todayCases .case", "els=>els.length"))

    # 历史简报回溯
    links = pg.eval_on_selector_all("#tblBriefs a[data-d]", "els=>els.map(e=>e.dataset.d)")
    print("历史简报可选日期:", links)
    if links:
        pg.click("#tblBriefs a[data-d]")
        pg.wait_for_timeout(2000)
        print("回溯后正文字符数:", len(pg.inner_text("#briefBody")))

    # 历史库查询
    pg.click("text=历史库查询")
    pg.wait_for_function(
        """() => {
            const t = document.querySelector('#resTitle')?.innerText || '';
            const m = t.match(/检索结果 (\\d+) 条/);
            return m && +m[1] > 0;
        }""", timeout=60000)
    pg.wait_for_timeout(1500)
    print("\n查询页:", pg.evaluate("""() => ({
        title: document.querySelector('#resTitle')?.innerText,
        agg: document.querySelector('#resAgg')?.innerText,
        rows: document.querySelectorAll('#results > .case').length,
        yf: document.querySelector('#f_yf')?.value,
        yt: document.querySelector('#f_yt')?.value,
        scopeOpts: [...(document.querySelector('#f_scope')?.options||[])].map(o=>o.value),
        etOpts: [...(document.querySelector('#f_et')?.options||[])].map(o=>o.textContent),
    })"""))

    # 年份筛选必须真正生效（等年份下拉填充完成再操作）
    pg.wait_for_function("() => document.querySelector('#f_yf') && document.querySelector('#f_yf').options.length > 0",
                         timeout=30000)
    pg.select_option("#f_yf", "2019")
    pg.select_option("#f_yt", "2019")
    pg.click("#btnSearch")
    # 等结果标题里出现条数（避免读到上一次渲染的残留）
    pg.wait_for_function(
        """() => {
            const t = document.querySelector('#resTitle')?.innerText || '';
            const m = t.match(/检索结果 (\\d+) 条/);
            return m && +m[1] > 0;
        }""", timeout=30000)
    pg.wait_for_timeout(1500)
    r = pg.evaluate("""() => ({
        title: document.querySelector('#resTitle')?.innerText,
        agg: document.querySelector('#resAgg')?.innerText,
        years: [...new Set([...document.querySelectorAll('#results .mt span:nth-child(2)')]
                 .map(e=>e.innerText.slice(0,4)))].sort(),
        rows: document.querySelectorAll('#results > .case').length,
    })""")
    print("筛选 2019 年:", r)

    pg.click("#btnReset")
    pg.wait_for_function(
        """() => {
            const t = document.querySelector('#resTitle')?.innerText || '';
            const m = t.match(/检索结果 (\\d+) 条/);
            return m && +m[1] > 0;
        }""", timeout=30000)
    pg.wait_for_timeout(1500)
    print("重置后:", pg.evaluate("() => document.querySelector('#resTitle').innerText"),
          "| 年份:", pg.evaluate("() => [document.querySelector('#f_yf').value, document.querySelector('#f_yt').value]"))

    pg.screenshot(path="pages_online_search.png", full_page=False)
    pg.click("text=当日简报")
    pg.wait_for_timeout(1500)
    pg.screenshot(path="pages_online_home.png", full_page=False)
    b.close()

print("\n=== 控制台/网络异常 ===")
print("\n".join(errs[:25]) if errs else " 无")
