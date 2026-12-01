# -*- coding: utf-8 -*-
"""解析器准确性回归测试。

用真实处罚案例（2026-11-30 从证监会/中期协接口抓取）验证字段抽取，
每次改动 parser.py 后跑一遍，防止规则改动导致统计口径漂移。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from parser import (classify_entity, extract_amount, extract_people,
                    extract_laws, clean_entity, classify_category,
                    entity_from_title)

PASS, FAIL = 0, 0
FAILS = []


def check(name, got, want):
    global PASS, FAIL
    if got == want:
        PASS += 1
    else:
        FAIL += 1
        FAILS.append(f"{name}: 期望 {want!r} 实得 {got!r}")


# ---------- 标题中的机构名 ----------
check("标题-上市公司", entity_from_title(
    "关于对浙江贝尔轨道装备股份有限公司采取责令改正措施并对方建平采取出具警示函措施的决定"),
    ("上市公司", "浙江贝尔轨道装备股份有限公司"))
check("标题-期货公司", entity_from_title(
    "关于对永商期货有限公司采取责令改正的行政监管措施的决定"),
    ("期货公司", "永商期货有限公司"))
check("标题-证券公司", entity_from_title(
    "关于对上海嘉能未来材料股份有限公司及吕海军采取出具警示函措施的决定")[0],
    "上市公司")
check("标题-无机构", entity_from_title("中国证券监督管理委员会行政处罚决定书"), (None, None))

# ---------- 市场禁入认定 ----------
from parser import has_market_ban
check("禁入-采取X年市场禁入措施", has_market_ban(
    "二、依据《证券市场禁入规定》第三条，对赵叶青采取4年市场禁入措施;"), True)
check("禁入-市场禁入决定", has_market_ban(
    "中国证监会市场禁入决定书（蒋政）"), True)
check("禁入-普通处罚", has_market_ban(
    "对某某处以警告，并处罚款100万元"), False)

# ---------- 机构类型识别 ----------
check("期货公司", classify_entity("当事人:天鸿期货经纪有限公司（以下简称天鸿期货）")[0], "期货公司")
check("期货公司名", classify_entity("当事人:天鸿期货经纪有限公司")[1], "天鸿期货经纪有限公司")
check("证券公司", classify_entity("关于对国盛证券有限责任公司采取出具警示函措施的决定")[0], "证券公司")
check("证券公司名", classify_entity("国盛证券有限责任公司及相关当事人")[1], "国盛证券有限责任公司")
check("上市公司", classify_entity("当事人:上海卓然工程技术股份有限公司")[0], "上市公司")
check("剥离我会对", clean_entity("我会对和信所为青岛中资中程集团股份有限公司"),
      "青岛中资中程集团股份有限公司")
check("剥离时任", clean_entity("时任苏州清越光电科技股份有限公司"), "苏州清越光电科技股份有限公司")
check("半截名不认", clean_entity("我会对"), "")
check("无机构特征不认", clean_entity("清越科技公告"), "")

# ---------- 金额抽取 ----------
check("罚款万元", extract_amount("对某某处以警告，并处罚款100万元")[0], 1000000.0)
check("罚没合计优先", extract_amount("没收违法所得50万元，并处罚款30万元，罚没合计80万元")[0],
      800000.0)
check("没收单独标注", "没收违法所得" in (extract_amount(
    "没收违法所得116.59万元，并罚款110万元")[1] or ""), True)
check("元单位", extract_amount("处以警告，并处罚款人民币 1,000,000 元")[0], 1000000.0)
check("无金额", extract_amount("责令改正"), (None, None))
# 多主体分别罚款，需累加
check("多主体累加", extract_amount(
    "决定:一、对某公司责令改正,给予警告,并处以900万元的罚款;"
    "二、对甲给予警告,并处以1,250万元的罚款;三、对乙处以350万元的罚款。"
    "综合上述二项:一、对某公司处以22,900万元的罚款;二、对甲处以2,650万元的罚款;")[0],
      255500000.0)
check("综合段优先于分项", extract_amount(
    "一、对甲处以1,000万元的罚款;二、对乙处以2,000万元的罚款。"
    "综合上述二项:一、对甲处以1,100万元的罚款;二、对乙处以2,200万元的罚款;")[0],
      33000000.0)

# ---------- 责任人抽取 ----------
# 真实文书形态：当事人跨句号多人，后面接"依据"收尾；
# 且正文含机构全称（用于排除被误当作人名的机构简称"苏州清越"）
check("多人责任人", extract_people(
    "当事人:高裕弟,男,时任苏州清越科技股份有限公司董事长、总经理。"
    "穆欣炬,男,时任常务副总经理。张小波,男,时任财务总监。"
    "依据《中华人民共和国证券法》有关规定"),
    "高裕弟,穆欣炬,张小波")
# 无终止标记时保守截到首个句号
check("无标记保守截断", extract_people(
    "当事人:高裕弟,男,时任董事长。穆欣炬,男,时任常务副总经理。"), "高裕弟")
check("剥离职务", extract_people(
    "当事人:王某某,男,时任财务总监、董事会秘书。"), "王某某")
check("排除机构", extract_people("当事人:国盛证券有限责任公司、某甲、某乙。"), "某甲,某乙")

# ---------- 法规抽取 ----------
check("法规全称归一", extract_laws("违反了《中华人民共和国证券法》第四十条第一款的规定"), "《证券法》")
check("多条法规", extract_laws(
    "违反《中华人民共和国期货和衍生品法》第五十三条及《期货公司监督管理办法》第五十一条"),
    "《期货和衍生品法》|《期货公司监督管理办法》")
check("过滤无关法规", extract_laws("根据《公司登记管理条例》相关规定"), "")
check("全称不重复", extract_laws("违反《中华人民共和国证券法》"), "《证券法》")

# ---------- 分类 ----------
check("警示函", classify_category("关于对某某出具警示函措施的决定", "", "监管措施"), "警示函")
check("责令改正", classify_category("关于对某某采取责令改正措施的决定", "", "监管措施"), "责令改正")
check("市场禁入", classify_category("中国证监会市场禁入决定书", "", ""), "市场禁入")
check("纪律处分", classify_category("关于对某某作出纪律处分的决定", "给予公开谴责的纪律处分",
                                     "纪律处分"), "公开谴责")

print(f"\n{'='*56}")
print(f"解析器回归测试：通过 {PASS} / {PASS+FAIL}")
if FAILS:
    print("失败明细：")
    for f in FAILS:
        print("  ✗", f)
print("=" * 56)
sys.exit(1 if FAIL else 0)
