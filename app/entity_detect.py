# -*- coding: utf-8 -*-
"""主体识别：判定处罚文书的对象是否属于期货公司 / 证券公司。

覆盖层级（2026-11-30 按需求扩展）：
  1. 机构      —— 期货公司 / 证券公司本部被处罚
  2. 分支机构  —— 营业部、分公司被处罚
  3. 负责人    —— 董事长、总经理、营业部负责人等被处罚
  4. 员工      —— 从业人员、客户经理等被处罚

判定原则：
- 只认"被处罚对象"，不认"文中提及"。
  上市公司案里写"保荐机构为XX证券"不属于证券被罚；
  但"XX证券作为保荐机构未勤勉尽责被处罚"属于。
- 认定路径：标题 → 当事人段 → 决定段主语 → 受处罚表述扫描。
"""
import re

# ---------- 机构后缀 → 主体类型 ----------
FUTURES_SUFFIX = [
    "期货经纪有限公司", "期货有限责任公司", "期货股份有限公司", "期货有限公司",
    "期货营业部", "期货分公司", "期货公司",
]
SECURITY_SUFFIX = [
    "证券股份有限公司", "证券有限责任公司", "证券有限公司", "证券营业部",
    "证券分公司", "证券经纪有限公司", "证券公司",
]
FUND_SUFFIX = [
    "基金管理有限公司", "私募基金管理有限公司", "私募投资有限公司",
    "基金管理股份有限公司", "证券投资基金",
]

# 机构后缀常量
COMPANY_SUFFIX = ("期货经纪有限公司|期货有限责任公司|期货股份有限公司|期货有限公司|证券股份有限公司|证券有限责任公司|证券有限公司|基金管理有限公司|私募基金管理有限公司|私募投资有限公司|会计师事务所|律师事务所|股份有限公司|有限责任公司|有限公司")
BRANCH_SUFFIX = ("期货营业部|证券营业部|证券分公司|期货分公司")

# 机构名提取
# 分支机构要连同上级公司一起抓（如"中粮期货有限公司杭州新业路营业部"）
# 简称式分支机构（如"国盛证券浙江分公司"）也要能抓
ENTITY_RE = re.compile(
    r"([\u4e00-\u9fa5A-Za-z0-9\uff08\uff09()\u00b7]{2,40}?"
    r"(?:" + COMPANY_SUFFIX + r")"
    r"(?:[\u4e00-\u9fa5]{2,20}?(?:\u8425\u4e1a\u90e8|\u5206\u516c\u53f8))?"
    r")"
    r"|([\u4e00-\u9fa5A-Za-z0-9\uff08\uff09()\u00b7]{2,20}?"
    r"(?:\u8bc1\u5238|\u671f\u8d27)"
    r"[\u4e00-\u9fa5]{0,10}?"
    r"(?:\u8425\u4e1a\u90e8|\u5206\u516c\u53f8))"
    r"|([\u4e00-\u9fa5A-Za-z0-9\uff08\uff09()\u00b7]{2,40}?"
    r"(?:" + BRANCH_SUFFIX + r"))")

# 机构名黑名单
NOT_ENTITY_PAT = re.compile(
    r"(规定|办法|准则|制度|细则|条例|法律|规则|档案|记录|通知|意见|名单|"
    r"及其工作人员|经营机构|市场诚信|投资者适当性|监督管理|执业行为|"
    r"证券期货经营机构|证券期货市场|分支机构管理)")
NOT_ENTITY_TAIL = re.compile(r"(证监会|证监局|监管局|交易所|协会|管理局|人民政府)$")

# 分支机构标记
BRANCH_RE = re.compile(r"(营业部|分公司|分支机构|经营机构|境外子公司)")

# 层级判定关键词
LEVEL_BRANCH = re.compile(r"(营业部|分公司|分支机构)")
LEVEL_EXECUTIVE = re.compile(
    r"(董事长|副董事长|总经理|副总经理|财务总监|董事会秘书|监事会主席|监事|"
    r"董事|首席风险官|首席合规官|合规负责人|风控负责人|负责人|"
    r"实际控制人|控股股东|一把手|负责人|经理)")
LEVEL_STAFF = re.compile(
    r"(从业人员|员工|客户经理|业务经理|销售|营销人员|居间人|"
    r"投资经理|研究员|分析师|经纪|客服|柜员|首席|专员|助理)")


def clean_entity(name):
    """清洗机构名。

    处理要点：
    - 分支机构保留完整结构："中粮期货有限公司杭州新业路营业部"
    - 剥离叙述性前缀："我会对"、"时任"等
    - 剥离动词残留："信所为青岛中程集团股份有限公司"
    """
    if not name:
        return ""
    n = name.strip()
    if NOT_ENTITY_PAT.search(n) or NOT_ENTITY_TAIL.search(n):
        return ""

    # 剥离叙述性前缀
    n = re.sub(r"^(我会对|我局对|我会|我局|关于对|对|当事人|时任|现任|原)", "", n)
    n = re.sub(r"(的行为|存在上述|综上所述|根据《.*)$", "", n)
    # 剥离原文叙述词粘连（"你在金融街证券…"、"发现中信证券…"）
    n = re.sub(r"^(经查|经查明|发现|查明|认定|你|我|该|其|某)", "", n)
    n = re.sub(r"^(?:经查|经查明|发现|查明|认定|你|我|该|其|某)+", "", n)
    # 剥离尾部职位词（"国盛证券浙江分公司负责人" → "国盛证券浙江分公司"）
    n = re.sub(r"(负责人|董事长|副董事长|总经理|副总经理|财务总监|董事会秘书|"
               r"监事会主席|监事|首席风险官|首席合规官|合规负责人)$", "", n)
    n = n.strip("，,。 、:：的与和及")

    # 尾部动词残留（"信所为青岛中程集团股份有限公司"）
    m = re.search(r"[一-龥]{2,20}?(?:股份有限公司|有限责任公司|有限公司)$", n)
    if m:
        cand = m.group(0)
        v = list(re.finditer(r"(所|为|是|对|与|和)", cand))
        if v:
            cand = cand[v[-1].start() + 1:]
        if len(cand) >= 4:
            n = cand

    if len(n) < 4 or len(n) > 30:
        return ""
    if not re.search(r"(公司|证券|期货|银行|基金|中心|集团|合伙|事务所|营业部|分公司)", n):
        return ""
    # 只有后缀没有字号（如"证券股份有限公司"）→ 视为未识别
    if re.fullmatch(r"(证券|期货|基金|银行|保险)?(股份有限公司|有限责任公司|有限公司|"
                    r"营业部|分公司|集团|中心)", n):
        return ""
    return n


def type_of_entity(name):
    """按机构名判定主体类型。"""
    if not name:
        return ""
    if re.search(r"期货", name):
        return "期货公司"
    if re.search(r"证券", name):
        return "证券公司"
    if re.search(r"(基金管理|私募投资|私募证券|证券投资基金)", name):
        return "基金公司"
    if re.search(r"(股份有限公司|有限责任公司)$", name):
        return "上市公司"
    return ""


def _entities_in(text):
    """从文本中提取候选机构名（按出现顺序，去重）。"""
    out = []
    for m in ENTITY_RE.finditer(text or ""):
        raw = m.group(1) or m.group(2) or m.group(3) or ""
        e = clean_entity(raw)
        if e and e not in out:
            out.append(e)
    return out


def is_fin_entity(name):
    """是否期货/证券公司（含分支机构）。"""
    if not name:
        return False
    if re.search(r"(期货)", name):
        return True
    if re.search(r"(证券)", name) and not re.search(
            r"(证券期货经营机构|证券期货市场|证券市场|证券投资咨询|证券服务机构)", name):
        return True
    return False


# ---------- 当事人段 ----------
PERSON_PAT = re.compile(r"当事人[：:]\s*(.{2,600}?)(?=依据|根据|经查|经审理|我会对|我局对)", re.S)
PERSON_FALLBACK = re.compile(r"当事人[：:]\s*([^\n。；]{2,400})")
TITLE_ENTITY_PAT = re.compile(
    r"关于对([^，。、]{2,40}?)(?:及[^，。、]{0,20}?)?"
    r"(?:采取|作出|实施|给予|处以|责令|出具|暂停|警告|罚款|批复|决定)")

# "机构名 + 人员身份"的表述，例如：
#   "天富期货有限公司（以下简称天富期货）从业人员"
#   "国盛证券浙江分公司负责人"
#   "中粮期货有限公司杭州新业路营业部（以下简称营业部）"
FIN_PERSON_PAT = re.compile(
    r"([一-龥A-Za-z0-9（）()·]{2,40}?"
    r"(?:期货经纪有限公司|期货有限责任公司|期货股份有限公司|期货有限公司|"
    r"证券股份有限公司|证券有限责任公司|证券有限公司|"
    r"期货营业部|证券营业部|证券分公司|期货分公司))"
    r"[^。；\n]{0,30}?"
    r"(从业人员|员工|负责人|董事长|总经理|副总经理|财务总监|董事会秘书|"
    r"监事会主席|监事|董事|首席|客户经理|业务经理|实际控制人|控股股东)")


def _title_entities(title):
    """从标题提取被点名机构。"""
    if not title:
        return []
    out = []
    m = TITLE_ENTITY_PAT.search(title)
    if m:
        cand = re.sub(r"(及其|以及|和相关|等相关).*$", "", m.group(1).strip())
        e = clean_entity(cand)
        if e:
            out.append(e)
    for e in _entities_in(title):
        if e not in out:
            out.append(e)
    return out


def _level_of(entity, text):
    """判定责任层级。

    层级以「机构名 + 当事人身份」为准：
    - 机构名含营业部/分公司 → 分支机构
    - 当事人段出现董监高/负责人称谓 → 负责人
    - 当事人段出现从业人员等称谓 → 员工
    - 否则 → 机构
    """
    if entity and BRANCH_RE.search(entity):
        return "分支机构"
    t = text or ""
    if LEVEL_EXECUTIVE.search(t):
        return "负责人"
    if LEVEL_STAFF.search(t):
        return "员工"
    return "机构"


# 角色词：出现即表示该机构是"被提及方"而非"被处罚方"
ROLE_WORDS = re.compile(
    r"(保荐机构|保荐人|保荐代表人|受托管理|受托管理人|会计师事务所|律师事务所|"
    r"注册会计师|评估机构|项目组|中介机构|财务顾问|独立财务顾问|"
    r"主承销商|承销商)")


def _is_mentioned_only(entity, text):
    """判断该机构在文本中是否只是被提及（角色方），而非被处罚对象。"""
    if not text:
        return False
    for m in re.finditer(re.escape(entity), text):
        around = text[max(0, m.start() - 50): m.start() + 70]
        if ROLE_WORDS.search(around):
            return True
        # "保荐机构为XX公司" / "受托管理人为XX"
        if re.search(r"[为是:：、，]?\s*" + re.escape(entity) +
                     r"[^，。；\n]{0,12}(?:项目|业务|保荐|受托|承销|"
                     r"担任|现任|任职)", around):
            return True
        # "作为XX机构"
        if re.search(r"(作为|由)[^，。；\n]{0,12}" + re.escape(entity), around):
            return True
    return False


def detect_subject(title, content):
    """判定处罚对象。

    返回 dict:
      entity_type  期货公司 / 证券公司 / 上市公司 / 基金公司 / ''（未识别）
      entity       被处罚的机构名（营业部则保留营业部名）
      level        机构 / 分支机构 / 负责人 / 员工
      related      文中出现的其他期货/证券机构（逗号分隔）
    """
    content = content or ""

    # ---- 决定段：被处罚对象的权威依据 ----
    # "我会决定：..." / "我局决定：..." 之后列明各被处罚主体
    decision_seg = ""
    dm = re.search(r"(我(?:会|局)决定[：:])", content)
    if dm:
        decision_seg = content[dm.start(): dm.start() + 2500]
    # 决定段中的期货/证券机构（不受"角色词"排除约束——被罚方常同时带角色描述）
    if decision_seg:
        for e in _entities_in(decision_seg):
            if is_fin_entity(e):
                lvl = _level_of(e, decision_seg)
                return {"entity_type": type_of_entity(e), "entity": e,
                        "level": lvl, "related": ""}
        # 决定段用简称时（如"对东北证券责令改正"），回查全文取全称
        for short in re.findall(
                r"([一-龥]{2,10}?(?:证券|期货))[^，。；\n]{0,10}?"
                r"(?:责令改正|给予警告|处以|并处|采取|予以)", decision_seg):
            short = short.strip("对给予责令")
            if not short:
                continue
            for e in _entities_in(content):
                if e.startswith(short) and is_fin_entity(e):
                    lvl = _level_of(e, decision_seg)
                    return {"entity_type": type_of_entity(e), "entity": e,
                            "level": lvl, "related": ""}

    # ---- 当事人段 ----
    m = PERSON_PAT.search(content) or PERSON_FALLBACK.search(content)
    person_seg = ""
    if m:
        # 严格按匹配结束位置截断，多截会把正文中的其他机构带进来
        person_seg = content[: m.end()]

    # ---- 路径1：标题 ----
    for e in _title_entities(title):
        if is_fin_entity(e):
            lvl = _level_of(e, title + " " + person_seg)
            return {"entity_type": type_of_entity(e), "entity": e,
                    "level": lvl or "机构", "related": ""}

    # ---- 路径2：当事人段中的机构 ----
    # 优先取期货/证券公司（平台目标口径），再考虑其他主体
    seg_ents = [e for e in _entities_in(person_seg)
                 if not _is_mentioned_only(e, person_seg)]
    fin_ents = [e for e in seg_ents if is_fin_entity(e)]
    other_ents = [e for e in seg_ents if not is_fin_entity(e)]
    ordered = fin_ents + other_ents
    for e in ordered:
        if is_fin_entity(e):
            lvl = _level_of(e, person_seg)
            return {"entity_type": type_of_entity(e), "entity": e,
                    "level": lvl or "机构", "related": ""}
    if other_ents:
        e = other_ents[0]
        return {"entity_type": type_of_entity(e), "entity": e,
                "level": _level_of(e, person_seg), "related": ""}

    # ---- 路径3："机构+人员身份"表述（期货/证券公司从业人员被罚）----
    for mm in FIN_PERSON_PAT.finditer(person_seg or content[:600]):
        e = clean_entity(mm.group(1))
        if not e or not is_fin_entity(e):
            continue
        if BRANCH_RE.search(e):
            lvl = "分支机构"
        else:
            lvl = _level_of(e, mm.group(0))
            if lvl == "机构":
                lvl = "员工"
        return {"entity_type": type_of_entity(e), "entity": e,
                "level": lvl, "related": ""}

    # ---- 路径4：决定段主语（"XX期货有限公司：经查，..."）----
    lead = re.match(r"\s*([^\n：:。]{4,60}?)\s*[：:]", content)
    if lead:
        e = clean_entity(lead.group(1))
        if e and is_fin_entity(e):
            lvl = _level_of(e, content[:600])
            return {"entity_type": type_of_entity(e), "entity": e,
                    "level": lvl, "related": ""}

    # ---- 路径5：受处罚表述扫描 ----
    # 优先扫"决定段"——被处罚对象必然在此列出，口径最准
    decision_seg = ""
    dm = re.search(r"(我(?:会|局)决定[：:]|依据《[^》]{4,60}》[^。]{0,40}决定[：:])",
                   content)
    if dm:
        decision_seg = content[dm.start(): dm.start() + 2500]
    for seg_ in (decision_seg, content):
        if not seg_:
            continue
        for mm in re.finditer(
                r"(?:对|给予|责令)([^，。；\n]{4,50}?"
                r"(?:期货经纪有限公司|期货有限责任公司|期货股份有限公司|期货有限公司|"
                r"证券股份有限公司|证券有限责任公司|证券有限公司|"
                r"期货营业部|证券营业部|证券分公司|期货分公司))"
                r"[^。；\n]{0,80}?"
                r"(?:未勤勉尽责|违规|违法|不符合|未按规定|责令改正|给予警告|"
                r"采取|处以|予以)", seg_):
            e = clean_entity(mm.group(1))
            if e and is_fin_entity(e):
                lvl = _level_of(e, mm.group(0))
                return {"entity_type": type_of_entity(e), "entity": e,
                        "level": lvl, "related": ""}
        if decision_seg and seg_ is decision_seg:
            continue

    # ---- 兜底：正文前段出现的期货/证券机构 ----
    # 排除"作为保荐机构/受托管理人"这类角色提及（不是被处罚对象）
    seg = content[:2500]
    fin = []
    for e in _entities_in(seg):
        if is_fin_entity(e) and len(e) >= 5:
            if not _is_mentioned_only(e, seg):
                fin.append(e)
    if fin:
        e = fin[0]
        lvl = _level_of(e, seg)
        related = [x for x in fin[1:] if x != e]
        return {"entity_type": type_of_entity(e), "entity": e,
                "level": lvl, "related": ",".join(related[:3])}

    # ---- 未识别到期货/证券主体 ----
    # 可能是上市公司案或其他，但若全文明确提到期货/证券公司，记入 related
    all_ents = _entities_in(content[:3000])
    others = [x for x in all_ents if not is_fin_entity(x)]
    other = others[0] if others else ""
    otype = type_of_entity(other) if other else ""
    return {"entity_type": otype, "entity": other,
            "level": _level_of(other, person_seg) if other else "",
            "related": ""}


# 平台目标口径：仅期货公司与证券公司（含分支机构、负责人、员工）
TARGET_TYPES = ("期货公司", "证券公司")


def is_target(etype):
    """是否属于平台目标主体（期货公司 / 证券公司）。"""
    return etype in TARGET_TYPES


def detect_entity_type(title, content):
    """兼容旧接口：返回 (entity_type, entity, related)。"""
    r = detect_subject(title, content)
    return r["entity_type"], r["entity"], (
        r["related"].split(",") if r["related"] else [])
