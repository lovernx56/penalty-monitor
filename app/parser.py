# -*- coding: utf-8 -*-
"""从处罚决定书原文中抽取结构化字段。

这是数据质量的关键环节：机构类型识别、罚款金额、违法摘要、
法律条文全部依赖规则匹配，任何一项出错都会污染统计口径。
"""
import re

from entity_detect import detect_subject, clean_entity, type_of_entity, is_target

# ---------- 机构类型识别（旧逻辑保留供兼容，新逻辑见 entity_detect） ----------
# 期货公司关键词
FUTURES_PAT = re.compile(
    r"(期货公司|期货经纪|期货有限|期货股份|期货营业部|经营机构|中期协|中国期货业协会)")
# 证券公司关键词
SECURITY_PAT = re.compile(
    r"(证券股份有限公司|证券有限责任公司|证券有限公司|证券公司|证券营业部|证券股份|"
    r"证券有限|证券经纪|中证协|中国证券业协会)")
# 基金/期货公司下属资管
FUND_PAT = re.compile(r"(基金管理公司|私募投资|基金管理|私募证券|期货资产管理|资管计划管理)")
# 上市公司
LISTED_PAT = re.compile(r"(股份有限公司|上市公司|集团股份|实业股份|科技股份|控股股份)")


# ---------- 机构名称清洗 ----------
# 原文常见粘连：机构名前混入叙述词，如"我会对和信所为青岛中程集团股份有限公司"
_ENTITY_LEAD = re.compile(r"^我会对|我局对|对|对[一-龥]{2,8}公司")
_ENTITY_TAIL_JUNK = re.compile(r"(综上|根据|依据|依照|按照|依据《|的行为|存在|上述|该|其)")


# 机构名黑名单：法规名称、制度名称等，不是个体机构
NOT_ENTITY_PAT = re.compile(
    r"(规定|办法|准则|制度|细则|条例|法律|规则|档案|记录|通知|意见|名单|"
    r"及其工作人员|经营机构|市场诚信|投资者适当性|监督管理|执业行为|"
    r"证券期货经营机构|证券期货市场)")


def clean_entity(name):
    """清洗机构名：去掉叙述性前缀与粘连尾词。"""
    if not name:
        return ""
    n = name.strip()
    # 法规名/制度名不是机构
    if NOT_ENTITY_PAT.search(n):
        return ""
    # 截断到第一个合法的机构类型后缀
    for suffix in ("期货经纪有限公司", "期货有限责任公司", "期货股份有限公司",
                   "期货有限公司", "证券股份有限公司", "证券有限责任公司",
                   "基金管理有限公司", "私募基金管理有限公司",
                   "会计师事务所", "律师事务所",
                   "投资有限公司", "股份有限公司", "有限责任公司", "有限公司"):
        idx = n.find(suffix)
        if idx > 0:
            n = n[: idx + len(suffix)]
            break
    # 去掉尾部动词/连接词
    n = re.sub(r"(的行为|存在上述|综上所述|根据《.*)$", "", n)
    # 去掉开头叙述词与任职前缀
    n = re.sub(r"^(我会对|我局对|对|关于对|当事人|时任|现任|原)", "", n)
    n = n.strip("，,。 、:：的与和及")
    # 若清洗后太短或不含机构特征，视为未识别
    if len(n) < 4:
        return ""
    if len(n) > 24:          # 机构名过长 → 多半匹配到了违规描述
        return ""
    if not re.search(r"(公司|证券|期货|银行|基金|中心|集团|合伙|事务所)", n):
        return ""
    # 机构名不应以"所""为""是"结尾（"信所为青岛中程..."），
    # 若出现则从该字之后重新截取到"有限公司"结尾
    if re.search(r"(所|为|是|对|与|和)$", n):
        m = re.search(r"([一-龥A-Za-z0-9]{2,20}(?:股份有限公司|有限责任公司|有限公司))", n)
        if m:
            n = m.group(1)
    # 仍含动词残留（"信所为青岛..."）→ 去掉动词及其前缀块
    m = re.search(r"[一-龥]{2,20}?(?:股份有限公司|有限责任公司|有限公司)$", n)
    if m:
        cand = m.group(0)
        # 候选若含"所""为"等动词字符，取最后一个动词之后的片段
        v = list(re.finditer(r"(所|为|是|对|与|和)", cand))
        if v:
            cand = cand[v[-1].start() + 1:]
        if len(cand) >= 4:
            n = cand
    return n


def classify_entity(text):
    """判断案件主体类型。返回 (entity_type, matched_name)。

    机构名必须以明确的后缀收尾（有限公司/股份有限公司/营业部等），
    否则视为未识别——宁可留空，也不要抽出一个半截名字污染统计。
    """
    t = text[:1200]
    # 优先识别持牌金融机构
    if FUTURES_PAT.search(t):
        m = re.search(r"([一-龥A-Za-z0-9（）()]{2,20}期货[一-龥]{0,10}"
                      r"(?:经纪有限公司|有限责任公司|股份有限公司|有限公司)?)", t)
        name = clean_entity(m.group(1) if m else "")
        if name:
            return "期货公司", name
    if re.search(r"(证券公司|证券营业部|证券股份有限公司|证券有限责任公司|证券有限公司)", t):
        m = re.search(r"([一-龥A-Za-z0-9（）()]{2,20}证券[一-龥]{0,10}"
                      r"(?:股份有限公司|有限责任公司|有限公司|营业部)?)", t)
        name = clean_entity(m.group(1) if m else "")
        if name:
            return "证券公司", name
    if FUND_PAT.search(t):
        # 机构名必须以公司类后缀收尾，否则可能匹配到"管理人办公场地"这类违规描述
        m = re.search(r"([一-龥A-Za-z0-9]{2,24}(?:基金管理|私募投资|股权投资|资产管理)"
                      r"[一-龥]{0,8}(?:有限责任公司|股份有限公司|有限公司))", t)
        name = clean_entity(m.group(1) if m else "")
        if name:
            return "基金公司", name
    if LISTED_PAT.search(t):
        m = re.search(r"([一-龥A-Za-z0-9（）()]{2,24}(?:股份有限公司|有限责任公司|有限公司))", t)
        name = clean_entity(m.group(1) if m else "")
        if name:
            return "上市公司", name
    return "其他", ""


# ---------- 罚款金额抽取 ----------
AMOUNT_PATTERNS = [
    # "并处100万元罚款" / "罚款50万元" / "处以5万元罚款"
    re.compile(r"(?:并处|处以|处罚款|罚款)(?:人民币)?([\d,]+(?:\.\d+)?)\s*万元"),
    re.compile(r"(?:并处|处以|罚款)(?:人民币)?([\d,]+(?:\.\d+)?)\s*元"),
    # "没收违法所得116.59万元，并罚款110万元"
    re.compile(r"没收(?:违法所得|业务收入)(?:人民币)?([\d,]+(?:\.\d+)?)\s*万元"),
    # "处以警告，并处罚款人民币 1,000,000 元"
    re.compile(r"罚款(?:人民币)?\s*([\d,]+(?:\.\d+)?)\s*元"),
]


# 最终决定段标志：原文用"综合上述X项"给出各主体的最终合计金额
FINAL_SEG_PAT = re.compile(r"综合上述[^。]{0,20}项[：:]?[^。]{0,2000}")


def _sum_fines(text):
    """在文本中累加所有罚款金额，返回 (合计, 明细列表)。

    处理"对A罚款X万元，对B罚款Y万元"的多主体结构。
    """
    fines = []
    # 万元
    for m in re.finditer(r"(?:并处|处以|处罚款|罚款)(?:人民币)?([\d,]+(?:\.\d+)?)\s*万元", text):
        try:
            fines.append(float(m.group(1).replace(",", "")) * 10000)
        except ValueError:
            pass
    # 元
    for m in re.finditer(r"罚款(?:人民币)?([\d,]+(?:\.\d+)?)\s*元", text):
        try:
            fines.append(float(m.group(1).replace(",", "")))
        except ValueError:
            pass
    return fines


def extract_amount(content):
    """抽取罚没金额（单位：元）。返回 (amount, amount_text)。

    监管口径以"罚款"为主，违法所得/没收另行标注，避免重复计入。
    关键处理：处罚决定书对多个责任人分别罚款，且常在"综合上述X项"后给出
    各主体最终合计。此处优先取最终决定段累加，避免只取到分项金额。
    """
    if not content:
        return None, None
    text = content.replace(" ", "").replace("　", "")
    confiscations = []

    # 2) 没收违法所得 / 没收业务收入
    for m in re.finditer(r"没收(?:违法所得|业务收入|非法所得)(?:人民币)?([\d,]+(?:\.\d+)?)\s*万元", text):
        try:
            confiscations.append(float(m.group(1).replace(",", "")) * 10000)
        except ValueError:
            pass
    for m in re.finditer(r"没收(?:违法所得|业务收入|非法所得)(?:人民币)([\d,]+(?:\.\d+)?)\s*元", text):
        try:
            confiscations.append(float(m.group(1).replace(",", "")))
        except ValueError:
            pass

    # 3) 罚没合计（最高优先级）
    totals = []
    for m in re.finditer(r"罚没(?:合计|总额)?(?:人民币)?([\d,]+(?:\.\d+)?)\s*万元", text):
        try:
            totals.append(float(m.group(1).replace(",", "")) * 10000)
        except ValueError:
            pass
    for m in re.finditer(r"罚没(?:合计|总额)?(?:人民币)([\d,]+(?:\.\d+)?)\s*元", text):
        try:
            totals.append(float(m.group(1).replace(",", "")))
        except ValueError:
            pass

    parts = []
    amount = None

    # 1) 优先取"综合上述X项"后的最终决定段——多主体罚款在此列明
    final_seg = FINAL_SEG_PAT.search(text)
    if final_seg:
        seg_fines = _sum_fines(final_seg.group(0))
        if seg_fines:
            amount = sum(seg_fines)
            parts.append(f"合计罚款{amount/10000:.2f}万元"
                         f"（{len(seg_fines)}笔）")

    if amount is None and totals:
        amount = max(totals)
        parts.append(f"罚没合计{amount/10000:.2f}万元")

    if amount is None:
        fines = _sum_fines(text)
        if fines:
            amount = sum(fines)
            parts.append(f"罚款合计{amount/10000:.2f}万元"
                         f"（{len(fines)}笔）")
        else:
            fines = []
            # 2) 退回匹配"处以 X 万元罚款"这类倒装表述
            for m in re.finditer(r"([\d,]+(?:\.\d+)?)\s*万元的?罚款", text):
                try:
                    fines.append(float(m.group(1).replace(",", "")) * 10000)
                except ValueError:
                    pass
            if fines:
                amount = sum(fines)
                parts.append(f"罚款合计{amount/10000:.2f}万元")

    if confiscations:
        c = max(confiscations)
        parts.append(f"没收违法所得{c/10000:.2f}万元")
        if amount is None:
            amount = c

    if not parts:
        return None, None
    return amount, " / ".join(parts)


# ---------- 当事人抽取 ----------
# 当事人段落以"依据/根据/经查"等标记作为结束边界；
# 若文中无标记，则退回到首个句号/分号处（保守策略，避免吞入正文）
PERSON_PAT = re.compile(r"当事人[：:]\s*(.{2,600}?)(?=依据|根据|经查|经审理|我会对|我局对)", re.S)
PERSON_FALLBACK = re.compile(r"当事人[：:]\s*([^\n。；]{2,400})")


def extract_people(content):
    """抽取自然人当事人（用顿号/逗号分隔），过滤掉机构。"""
    if not content:
        return ""
    m = PERSON_PAT.search(content)
    if not m:
        m = PERSON_FALLBACK.search(content)
    if not m:
        return ""
    seg = m.group(1)
    # 去掉前导叙述词
    seg = re.split(r"(依据|根据|经查|我会对|我局对)", seg)[0]
    # 当事人段常以句号分隔多人："高裕弟,男,时任董事长。穆欣炬,男,时任常务副总经理。"
    parts = re.split(r"[、,，。;；\n\r]+", seg)
    # 全文中出现的机构名（含简称片段），用于排除被误当作人名的机构简称
    corp_frags = set()
    for cm in re.finditer(r"([一-龥A-Za-z0-9]{2,30}?"
                          r"(?:股份有限公司|有限责任公司|有限公司|营业部|集团|公司))", content):
        full = cm.group(1)
        corp_frags.add(full)
        # 拆出"地域+字号"部分作为简称候选，如"苏州清越科技股份有限公司" → "苏州清越"
        core = re.sub(r"(股份有限公司|有限责任公司|有限公司|营业部|集团|公司)$", "", full)
        core = re.sub(r"(科技|实业|控股|投资|证券|期货|银行|基金|股份|有限|责任)$", "", core)
        if len(core) >= 2:
            corp_frags.add(core)
            # 进一步允许"字号"（末2-4字）
            if len(core) > 4:
                corp_frags.add(core[-4:])
                corp_frags.add(core[-3:])
        # 行业后缀前的主体名
        for m2 in re.finditer(r"([一-龥]{2,8}?)(?:科技|实业|控股|投资|证券|期货|银行|基金)", full):
            if len(m2.group(1)) >= 2:
                corp_frags.add(m2.group(1))
    corp_frags = {c for c in corp_frags if len(c) >= 2}
    people = []
    for p in parts:
        p = p.strip()
        p = re.sub(r"^及.*$", "", p)
        # 剥离括号内的职务说明，如"高裕弟（时任董事长）"
        p = re.sub(r"[（(][^）)]*[）)]", "", p)
        if not p or len(p) < 2 or len(p) > 20:
            continue
        # 机构名排除（含公司/银行/基金/中心等）
        if re.search(r"(公司|银行|基金|集团|中心|合伙|事务所|合作社|协会|管理局|交易所|保险公司)$", p):
            continue
        # 去掉"时任/现任"等前缀与性别后缀
        nm = re.sub(r"^(时任|现任|原|曾任)", "", p)
        nm = re.sub(r"(男|女)$", "", nm)
        # 剥离末尾职务：董事长/总经理/财务总监/董事会秘书/监事/副总经理/经理/总监/负责人
        nm = re.sub(r"(董事长|副董事长|总经理|副总经理|财务总监|董事会秘书|监事会主席|监事|"
                    r"董事|首席|合规负责人|风控负责人|部门经理|客户经理|从业人员)$", "", nm)
        # 若剥离后仍含机构特征（"苏州清越"），说明原片段是"公司名+职务"，
        # 回退到取机构名之前的部分
        if re.search(r"(公司|集团|科技|实业|控股|证券|期货)$", nm):
            continue
        # 与全文机构名重叠 → 是机构简称，不是人名
        if nm in corp_frags:
            continue
        # 姓名必须 2-4 个汉字
        if not re.fullmatch(r"[一-龥]{2,4}", nm):
            continue
        # 排除含职位/机构词根的碎片
        if re.search(r"(总经理|总监|经理|主任|主管|董事|监事|专员|助理|部长|店长|"
                     r"负责人|常务|主席|首席|集团|科技|股份|证券|期货|银行|基金|"
                     r"实业|控股|能源|电力|医药|建设|投资)", nm):
            continue
        people.append(nm)
    seen = set()
    out = []
    for p in people:
        if p not in seen:
            seen.add(p)
            out.append(p)
    return ",".join(out[:12])


# ---------- 法律条文抽取 ----------
LAW_PAT = re.compile(r"(《[^》]{4,60}》)")
# 只保留与证券期货相关的
RELEVANT_LAWS = re.compile(
    r"(证券法|期货和衍生品法|期货公司监督管理办法|证券公司监督管理办法|"
    r"期货公司居间人管理办法|证券期货经营机构|证券市场程序化交易管理规定|"
    r"上市公司信息披露管理办法|基金管理公司|私募投资基金监督管理条例|"
    r"期货经营机构及其工作人员廉洁从业|期货从业人员执业行为准则|"
    r"行政处罚法|刑法|民法典|企业破产法|证券期货投资者适当性管理办法)")
# 全称 → 简称统一，便于聚合统计
LAW_CANON = [
    ("中华人民共和国证券法", "证券法"),
    ("中华人民共和国期货和衍生品法", "期货和衍生品法"),
    ("中华人民共和国刑法", "刑法"),
    ("中华人民共和国行政处罚法", "行政处罚法"),
    ("中华人民共和国民法典", "民法典"),
]


def extract_laws(content):
    if not content:
        return ""
    laws = []
    for m in LAW_PAT.finditer(content):
        name = m.group(1)
        if not RELEVANT_LAWS.search(name):
            continue
        # 全称归一为简称
        for full, short in LAW_CANON:
            if full in name:
                name = f"《{short}》"
                break
        if name not in laws:
            laws.append(name)
    return "|".join(laws[:12])


# ---------- HTML 实体清理 ----------
import html as _html


def clean_entities(text):
    """清理正文里的 HTML 实体（&ensp; &nbsp; &emsp; 等）。"""
    if not text:
        return text
    if "&" not in text:
        return text
    t = _html.unescape(text)
    # 未转义的 &ensp; 形式（部分来源未闭合标签）
    t = re.sub(r"&[a-zA-Z]{2,8};", " ", t)
    t = re.sub(r"[ \t]{2,}", " ", t)
    return t


# ---------- 违法事实摘要 ----------
FACT_MARKERS = [
    "经查明", "违法事实如下", "存在以下违法事实", "存在下列违法事实",
    "其违法事实如下", "违规行为如下", "主要违法事实",
]


def extract_summary(content, max_len=420):
    """从全文中截取违法事实段落。"""
    if not content:
        return ""
    text = re.sub(r"\s+", " ", content.replace("　", " "))
    text = clean_entities(text)
    for marker in FACT_MARKERS:
        idx = text.find(marker)
        if idx >= 0:
            seg = text[idx: idx + max_len]
            # 在句子边界截断
            for sep in ["。", "；"]:
                pos = seg.find(sep)
                if 60 < pos < max_len:
                    seg = seg[: pos + 1]
                    break
            return seg.strip()
    return text[:max_len].strip()


# ---------- 处罚类型细分 ----------
def classify_category(title, content, fallback):
    """从标题细分处罚类型。"""
    t = (title or "") + " " + (content or "")[:300]
    if "市场禁入" in t:
        return "市场禁入"
    if "公开谴责" in t:
        return "公开谴责"
    if "训诫" in t:
        return "训诫"
    if "暂停期货从业资格" in t or "暂停从业资格" in t:
        return "资格暂停"
    if "暂停会员资格" in t:
        return "会员资格暂停"
    if "限制业务活动" in t or "责令暂停" in t:
        return "业务限制"
    if "责令改正" in t:
        return "责令改正"
    if "警示函" in t:
        return "警示函"
    if "监管谈话" in t:
        return "监管谈话"
    if "罚款" in t and ("行政处罚决定书" in t or "决定书" in t):
        return "行政处罚"
    return fallback


# 2024 年起，证监会市场禁入决定书并入行政处罚决定书，
# 同一文书中同时载明"罚款"与"市场禁入"双重认定。
# 表述形式多样：
#   "采取市场禁入措施" / "采取4年市场禁入措施" / "市场禁入决定" / "证监会市场禁入"
BAN_PATS = [
    re.compile(r"市场禁入决定"),
    re.compile(r"采取\s*\d*\s*年?\s*市场禁入措施"),
    re.compile(r"市场禁入\s*措施"),
    re.compile(r"证监会市场禁入"),
    re.compile(r"予以市场禁入"),
    re.compile(r"证券市场禁入"),
]


def has_market_ban(content):
    """文书中是否含市场禁入认定。"""
    if not content:
        return False
    return any(p.search(content) for p in BAN_PATS)


# ---------- 文号抽取 ----------
DOC_NO_PAT = re.compile(r"(〔\d{4}〕\s*\d+\s*号)")


def extract_doc_no(title, content):
    text = (title or "") + " " + (content or "")[:500]
    m = re.search(r"(中期协字〔\d{4}〕\s*\d+\s*号)", text)
    if m:
        return re.sub(r"\s+", "", m.group(1))
    m = re.search(r"((?:沪|深|京|浙|苏|鲁|豫|湘|鄂|川|赣|皖|闽|冀|晋|陕|辽|吉|黑|津|渝|桂|滇|黔|琼|甘|青|宁|新|蒙|藏|大连|宁波|厦门|青岛|宁)证监[决][〔\[]\d{4}[〕\]]\s*\d+\s*号)",
                  text)
    if m:
        return re.sub(r"\s+", "", m.group(1))
    m = DOC_NO_PAT.search(text)
    if m:
        return re.sub(r"\s+", "", m.group(1))
    return ""


# ---------- 关键词标签 ----------
def build_keywords(entity_type, entity, category, laws, content):
    tags = []
    if entity_type:
        tags.append(entity_type)
    if category:
        tags.append(category)
    if entity:
        tags.append(entity)
    for law in (laws or "").split("|"):
        if law:
            tags.append(law)
    # 高频违规主题词
    themes = {
        "信息披露违法": ["信息披露违法", "虚假记载", "未如实披露", "隐瞒", "误导性陈述"],
        "未勤勉尽责": ["未勤勉尽责", "未按规定核查", "未充分核查"],
        "违规买卖证券": ["违规买卖证券", "买卖本公司股票", "参与证券交易"],
        "违规持股入股": ["违规入股", "代持", "股权代持", "变相持股"],
        "财务管理违法": ["虚假财务", "财务造假", "虚增利润", "虚增营业收入"],
        "未按规定报送": ["未按规定报告", "未及时报送", "报送"],
        "违规营销": ["互联网营销", "违规营销", "夸大宣传", "不当营销", "营销宣传"],
        "居间业务违规": ["居间", "中间业务"],
        "期货经纪违规": ["期货经纪", "开户", "客户适当性", "穿仓", "强行平仓"],
        "风险管理失控": ["风险管理", "内部控制存在缺陷", "内控", "未建立", "制度缺失"],
        "人员资质管理": ["无证上岗", "未取得期货从业资格", "不具备从业资格", "未登记"],
        "操纵市场": ["操纵", "影响股价", "利用未公开信息"],
        "内幕交易": ["内幕交易", "未公开信息"],
        "违规担保": ["违规担保", "对外担保", "未审议"],
        "证券账户管理": ["账户实名制", "异常交易", "违规开立"],
        "处罚执行不到位": ["未按期缴纳", "未执行"],
    }
    for tag, kws in themes.items():
        if any(k in content for k in kws):
            tags.append(tag)
    # 去重保序
    seen = set()
    out = []
    for t in tags:
        if t and t not in seen:
            seen.add(t)
            out.append(t)
    return "|".join(out[:20])


def _head_context(content):
    """取正文开头部分——当事人段通常在最前面。"""
    if not content:
        return ""
    m = PERSON_PAT.search(content)
    if m:
        return content[: m.end() + 200]
    return content[:600]


# ---------- 标题中的机构名 ----------
# 证监会文书标题常见格式：
#   "关于对XXX公司采取责令改正措施的决定"
#   "关于对XXX及相关当事人采取出具警示函措施的决定"
TITLE_ENTITY_PAT = re.compile(
    r"关于对([^，。、]{2,40}?)(?:及[^，。、]{0,20}?)?"
    r"(?:采取|作出|实施|给予|处以|责令|出具|暂停|警告|罚款|批复|决定)")


def entity_from_title(title):
    """从标题中提取被处罚机构。返回 (type, name) 或 (None, None)。"""
    if not title:
        return None, None
    # 策略：取标题中第一个以公司类后缀结尾的连续片段
    #   "关于对上海嘉能未来材料股份有限公司及吕海军采取出具警示函措施的决定"
    #   → "上海嘉能未来材料股份有限公司"
    m = re.search(r"([一-龥A-Za-z0-9（）()]{2,30}?"
                  r"(?:股份有限公司|有限责任公司|有限公司|营业部|集团))", title)
    if not m:
        return None, None
    cand = m.group(1).strip()
    # 去掉尾部连接词残留
    cand = re.sub(r"(及其|以及|和相关|等相关).*$", "", cand)
    if not re.search(r"(有限公司|股份有限公司|有限责任公司|营业部|集团)$", cand):
        return None, None
    name = clean_entity(cand)
    if not name:
        return None, None
    if "证券" in name:
        etype = "证券公司"
    elif "期货" in name:
        etype = "期货公司"
    elif re.search(r"(基金管理|私募投资|股权投资|资产管理)", name):
        etype = "基金公司"
    elif re.search(r"(股份有限公司|有限责任公司)$", name):
        etype = "上市公司"
    else:
        etype = "其他"
    return etype, name


def enrich(rec):
    """对一条记录做全量字段抽取。rec 需含 title/content。"""
    content = rec.get("content") or ""
    title = rec.get("title") or ""
    # 主体识别：entity_detect 只看文书点名的对象，覆盖机构/分支机构/负责人/员工
    sub = detect_subject(title, content)
    etype = sub["entity_type"]
    entity = sub["entity"]
    related = sub["related"]
    level = sub["level"]
    amount, amount_text = extract_amount(content)
    rec["entity_type"] = etype
    rec["entity"] = entity
    rec["amount"] = amount
    rec["amount_text"] = amount_text
    rec["people"] = extract_people(content)
    rec["laws"] = extract_laws(content)
    rec["summary"] = extract_summary(content)
    rec["doc_no"] = extract_doc_no(title, content)
    rec["category"] = classify_category(title, content, rec.get("category") or "")
    # 2024年起市场禁入决定并入行政处罚决定书，单独标记（不改变主分类）
    rec["ban_involved"] = 1 if has_market_ban(content) else 0
    rec["related"] = related
    rec["level"] = level
    rec["is_target"] = 1 if is_target(etype) else 0
    rec["keyword"] = build_keywords(etype, entity, rec["category"], rec["laws"], content)
    return rec
