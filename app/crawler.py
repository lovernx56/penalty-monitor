# -*- coding: utf-8 -*-
"""采集器：从证监会主站、36 个地方证监局、中期协抓取处罚案例。

全部使用公开 JSON 接口，返回体自带正文，无需解析 HTML，
比 Playwright 渲染快 1-2 个数量级，稳定性也更好。
"""
import json
import re
import time
import requests

import sources
from parser import enrich

SESSION = requests.Session()
SESSION.headers.update(sources.HEADERS)

CSRC_SEARCH = "http://www.csrc.gov.cn/searchList/{cid}"
# 站点强制每页 20 条（_pageSize 参数无效），按此设定翻页上限
PAGE_SIZE = 20
MAX_PAGES = 1200          # 1200 页 × 20 = 24000 条，覆盖站点最大栏目
RETRY = 3
SLEEP = 0.2


def _get(url, params=None, timeout=30):
    last = None
    for i in range(RETRY):
        try:
            r = SESSION.get(url, params=params, timeout=timeout)
            r.encoding = r.apparent_encoding or "utf-8"
            if r.status_code == 200:
                return r
            last = f"HTTP {r.status_code}"
        except Exception as e:
            last = f"{type(e).__name__}: {e}"
        time.sleep(1 + i)
    raise RuntimeError(f"GET failed {url}: {last}")


# ---------------- 证监会主站 / 地方局 ----------------
def fetch_csrc_channel(cid, source, source_label, category, start_year,
                       max_pages=None):
    """抓取一个 searchList 栏目。返回原始记录列表。

    注意：site 强制每页 20 条，_pageSize 参数无效；栏目内记录未必严格按日期排序，
    因此必须翻完所有页再做年份过滤，不能遇到旧日期就提前退出。

    max_pages 限制翻页数：全量模式用 None（翻完），增量模式只需最近若干页。
    """
    out = []
    page = 1
    total = None
    seen_pages = 0
    limit = max_pages if max_pages is not None else MAX_PAGES
    while page <= limit:
        params = {
            "_isAgg": "true", "_isJson": "true", "_pageSize": PAGE_SIZE,
            "_template": "index", "_rangeTimeGte": "", "_channelName": "",
            "page": page,
        }
        try:
            r = _get(CSRC_SEARCH.format(cid=cid), params=params)
            data = r.json().get("data") or {}
        except Exception as e:
            print(f"    [{source}/{category}] 第{page}页失败: {e}")
            break

        results = data.get("results") or []
        if total is None:
            total = data.get("total") or 0
            if total:
                print(f"    [{source}/{category}] 站点声明总数 {total}")
        if not results:
            break
        seen_pages += 1

        for it in results:
            pub = it.get("publishedTimeStr") or ""
            date = pub[:10]
            # 历史库按起始年份过滤（不提前退出，结果集未必有序）
            if date and start_year and int(date[:4]) < start_year:
                continue
            content = it.get("content") or ""
            if not content:
                content = re.sub(r"<[^>]+>", "", it.get("contentHtml") or "")
            # 清理 HTML 实体（&ensp; &nbsp; 等），避免污染摘要与全文检索
            if "&" in content:
                import html as _html
                content = _html.unescape(content)
                content = re.sub(r"&[a-zA-Z]{2,8};", " ", content)
                content = re.sub(r"[ \t\u3000]{2,}", " ", content)
            title = (it.get("title") or it.get("subTitle") or "").strip()
            url = it.get("url") or ""
            if url.startswith("//"):
                url = "http:" + url
            key = it.get("manuscriptId") or url
            out.append({
                "source": source, "source_label": source_label,
                "source_key": str(key), "url": url,
                "title": title, "content": content,
                "publish_date": date, "category": category,
                "channel_name": it.get("channelName") or "",
            })
        # 已翻完站点声明的全部页
        if total and seen_pages * PAGE_SIZE >= total:
            break
        page += 1
        time.sleep(SLEEP)
    return out


# ---------------- 中期协 ----------------
def fetch_cfachina(program="纪律处分", source="cfachina", label="中国期货业协会"):
    out = []
    page = 1
    total = None
    while page <= 60:
        params = {"pageNo": page, "pageSize": PAGE_SIZE, "keyword": "",
                  "programName": program}
        try:
            r = _get(sources.CFACHINA["discipline"]["url"], params=params)
            j = r.json()
            data = j.get("data") or {}
        except Exception as e:
            print(f"    [cfachina/{program}] 第{page}页失败: {e}")
            break
        items = data.get("dataList") or []
        if total is None:
            total = data.get("total") or 0
            print(f"    [cfachina/{program}] 站点声明总数 {total}")
        if not items:
            break
        for it in items:
            title = re.sub(r"<[^>]+>", " ", it.get("docTitle") or "").strip()
            title = re.sub(r"\s+", " ", title)
            content = re.sub(r"<[^>]+>", "", it.get("docContent") or "")
            content = re.sub(r"\s+", " ", content).strip()
            if "&" in content:
                import html as _html
                content = _html.unescape(content)
                content = re.sub(r"&[a-zA-Z]{2,8};", " ", content)
                content = re.sub(r"[ \t\u3000]{2,}", " ", content)
            pub = it.get("docRelTime") or ""
            url = it.get("docPubUrl") or ""
            if url.startswith("/"):
                url = "https://www.cfachina.org" + url
            out.append({
                "source": source, "source_label": label,
                "source_key": str(it.get("docId") or url), "url": url,
                "title": title, "content": content,
                "publish_date": pub[:10], "category": "纪律处分",
                "channel_name": "纪律处分",
            })
        page += 1
        time.sleep(SLEEP)
    return out


# ---------------- 地方局 channelid 动态发现 ----------------
def discover_local_channels():
    """从地方局首页导航中解析 行政处罚 / 市场禁入 / 监管措施 的 channelid。

    首页结构会变，运行时动态解析比硬编码更稳；解析失败时回退到缓存文件。
    """
    import os
    cache_path = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), "data", "local_channels.json")
    found = {}
    for sub, cn in sources.LOCAL_BUREAUS.items():
        try:
            r = _get(f"http://www.csrc.gov.cn/{sub}/", timeout=25)
            t = r.text
            got = {}
            for m in re.finditer(
                    r'<a[^>]+href="([^"]+\?channelid=([a-f0-9]{32}))"[^>]*>(.*?)</a>',
                    t, re.S):
                href, cid, txt = m.group(1), m.group(2), re.sub(r"<[^>]+>", "", m.group(3))
                txt = re.sub(r"\s+", "", txt)
                if "行政处罚" in txt and "决定" not in txt:
                    got.setdefault("penalty", cid)
                elif "市场禁入" in txt:
                    got.setdefault("ban", cid)
                elif "监管措施" in txt:
                    got.setdefault("measure", cid)
            if got:
                found[sub] = {"cn": cn, **got}
                print(f"    {cn}: 处罚={got.get('penalty','-')[:8]} "
                      f"禁入={got.get('ban','-')[:8]} 措施={got.get('measure','-')[:8]}")
            else:
                print(f"    {cn}: 未解析到栏目")
        except Exception as e:
            print(f"    {cn}: 解析失败 {type(e).__name__}")

    if found:
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(found, f, ensure_ascii=False, indent=1)
    elif os.path.exists(cache_path):
        with open(cache_path, encoding="utf-8") as f:
            found = json.load(f)
        print(f"    动态解析为空，回退缓存 {len(found)} 个栏目")
    return found
