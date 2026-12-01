# -*- coding: utf-8 -*-
"""数据源配置。

channelid 来源于各站点首页导航的 zfxxgk_zdgk.shtml?channelid=... 链接，
2026-11-30 实测有效。证监会主站为固定值，地方局为动态采集（见 discover.py）。
"""

# 证监会主站
CSRC = {
    "penalty": {"cid": "17d5ff2fe43e488dba825807ae40d63f", "name": "证监会行政处罚决定书", "kind": "行政处罚"},
    "ban":     {"cid": "3795869930ca4b70bf55469270a6e641", "name": "证监会市场禁入决定书", "kind": "市场禁入"},
    "measure":{"cid": "212665889d144f0392445f47661ca98e", "name": "证监会监管措施", "kind": "监管措施"},
}

# 地方监管局（简称 -> 站点路径）
LOCAL_BUREAUS = {
    "beijing": "北京", "shanghai": "上海", "shenzhen": "深圳", "guangdong": "广东",
    "jiangsu": "江苏", "zhejiang": "浙江", "shandong": "山东", "hubei": "湖北",
    "henan": "河南", "hunan": "湖南", "sichuan": "四川", "jiangxi": "江西",
    "anhui": "安徽", "fujian": "福建", "hebei": "河北", "shanxi": "山西",
    "shaanxi": "陕西", "liaoning": "辽宁", "jilin": "吉林", "heilongjiang": "黑龙江",
    "tianjin": "天津", "chongqing": "重庆", "guangxi": "广西", "yunnan": "云南",
    "guizhou": "贵州", "hainan": "海南", "gansu": "甘肃", "qinghai": "青海",
    "ningxia": "宁夏", "xinjiang": "新疆", "neimenggu": "内蒙古", "xizang": "西藏",
    "dalian": "大连", "ningbo": "宁波", "xiamen": "厦门", "qingdao": "青岛",
}

# 中国期货业协会——纪律处分栏目（JSON 接口，含全文）
CFACHINA = {
    "discipline": {
        "name": "中期协纪律处分",
        "kind": "纪律处分",
        "url": "https://www.cfachina.org/qx-search/api/wcmSearch/searchDocsByProgram",
        "params": {"programName": "纪律处分"},
    },
}

# 交易所纪律处分（需 Playwright 渲染，按需启用）
EXCHANGES = {
    "shfe": {"name": "上海期货交易所", "url": "https://www.shfe.com.cn/disclosure/credity/discipline/"},
    "dce":  {"name": "大连商品交易所", "url": "http://www.dce.com.cn/dalianshangpin/xxfw/zfxx/"},
    "czce": {"name": "郑州商品交易所", "url": "http://www.czce.com.cn/cn/jysj/jgzl/jgzl/jlcf/"},
    "gfex": {"name": "广州期货交易所", "url": "http://www.gfex.com.cn/gfex/jysj/jgzl/jgzl/"},
}

# 历史库起始年份
HISTORY_START_YEAR = 2017

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"),
}
