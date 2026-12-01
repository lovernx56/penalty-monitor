# -*- coding: utf-8 -*-
"""交易所纪律处分采集（二期，可选启用）。

上期所/郑商所/大商所/广期所的纪律处分栏目存在 WAF 拦截与 JS 渲染，
统一用 Playwright 渲染后解析。

注意：
- 大商所在部分网络环境会被浏览器策略拦截（ERR_BLOCKED_BY_CLIENT），采集会失败，
  失败不影响其他源，失败计数会写入采集日志。
- 默认不启用。需要时在 collect.py 中调用 enable_exchanges()。
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sources
from parser import enrich

# 各交易所的纪律处分列表页（相对首页的实际路径需按站点调整）
EXCHANGE_PAGES = [
    {"key": "shfe", "name": "上海期货交易所", "url": "https://www.shfe.com.cn/"},
    {"key": "czce", "name": "郑州商品交易所", "url": "http://www.czce.com.cn/"},
    {"key": "gfex", "name": "广州期货交易所", "url": "http://www.gfex.com.cn/gfex/"},
    {"key": "dce",  "name": "大连商品交易所", "url": "http://www.dce.com.cn/"},
]

LIST_PAT = re.compile(r"(处分|处罚|谴责|违规|监管措施|警示函|纪律)")


def _playwright():
    from playwright.sync_api import sync_playwright
    return sync_playwright()


def discover_exchange_pages(headless=True):
    """在各交易所首页找到纪律处分相关链接。返回 {key: [url, ...]}。"""
    found = {}
    with _playwright() as p:
        browser = p.chromium.launch(headless=headless, channel="msedge")
        pg = browser.new_page(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                       "AppleWebKit/537.36 Chrome/120 Safari/537.36")
        for ex in EXCHANGE_PAGES:
            try:
                pg.goto(ex["url"], wait_until="domcontentloaded", timeout=45000)
                pg.wait_for_timeout(2500)
                links = pg.eval_on_selector_all(
                    "a", "els=>els.map(e=>[e.innerText.trim(), e.href])")
                hits = []
                for text, href in links:
                    if href and text and LIST_PAT.search(text):
                        hits.append((text, href))
                found[ex["key"]] = hits
                print(f"    {ex['name']}: 命中 {len(hits)} 条链接")
            except Exception as e:
                print(f"    {ex['name']}: 访问失败 {type(e).__name__}")
                found[ex["key"]] = []
        browser.close()
    return found


def crawl_exchanges(headless=True, max_pages=3):
    """抓取交易所纪律处分列表。仅抓取列表页链接与标题，正文可选补采。"""
    from crawler import SESSION, _get
    results = []
    pages = discover_exchange_pages(headless)
    with _playwright() as p:
        browser = p.chromium.launch(headless=headless, channel="msedge")
        pg = browser.new_page(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                       "AppleWebKit/537.36 Chrome/120 Safari/537.36")
        for ex in EXCHANGE_PAGES:
            hits = pages.get(ex["key"]) or []
            # 只取带日期的公告型链接（处罚决定书通常是独立公告页）
            for text, href in hits[:60]:
                if not re.search(r"(处分|处罚|谴责|违规|监管措施)", text):
                    continue
                if len(text) < 6:
                    continue
                try:
                    pg.goto(href, wait_until="domcontentloaded", timeout=40000)
                    pg.wait_for_timeout(1200)
                    body = pg.inner_text("body")
                except Exception:
                    continue
                if len(body) < 100:
                    continue
                # 提取日期
                dm = re.search(r"(20\d{2})\s*[-年]\s*(\d{1,2})\s*[-月]\s*(\d{1,2})",
                                body[:2000])
                date = ""
                if dm:
                    date = (f"{dm.group(1)}-{int(dm.group(2)):02d}-"
                            f"{int(dm.group(3)):02d}")
                results.append({
                    "source": f"exchange-{ex['key']}",
                    "source_label": ex["name"],
                    "source_key": href,
                    "url": href,
                    "title": text,
                    "content": body[:20000],
                    "publish_date": date,
                    "category": "纪律处分",
                })
                time.sleep(0.3)
        browser.close()
    return results


if __name__ == "__main__":
    for r in crawl_exchanges():
        print(f"{r['publish_date']} {r['source_label']} {r['title'][:50]}")
