# -*- coding: utf-8 -*-
"""SQLite 数据模型。

设计要点：
- cases 为处罚案例主表，source+source_key 唯一，保证增量去重。
- 保留原文全文 content，支持全文检索（LIKE + 索引优化）。
- 抽取字段冗余存储（机构、金额、当事人），供统计聚合用，避免每次聚合都解析全文。
"""
import os
import sqlite3
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.path.join(BASE_DIR, "data", "penalty.db")

SCHEMA = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS cases (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    source         TEXT NOT NULL,          -- csrc / csrc-local / cfachina / shfe ...
    source_label   TEXT NOT NULL,          -- 来源名称（证监会 / 浙江证监局 ...）
    source_key     TEXT NOT NULL,          -- 来源内唯一键（manuscriptId 或 docId 或 url）
    url            TEXT,                   -- 原文链接
    title          TEXT NOT NULL,          -- 标题
    doc_no         TEXT,                   -- 文号，如 〔2026〕59号 / 中期协字〔2026〕215号
    category       TEXT,                   -- 处罚类型：行政处罚/市场禁入/监管措施/纪律处分
    publish_date   TEXT,                   -- 发布日期 YYYY-MM-DD
    year           INTEGER,                -- 发布年份（便于按年统计）
    entity         TEXT,                   -- 涉及机构
    entity_type    TEXT,                   -- 机构类型：证券公司/期货公司/上市公司/基金/其他
    people         TEXT,                   -- 当事人（自然人，逗号分隔）
    amount         REAL,                   -- 罚款金额（元），无法解析为 NULL
    amount_text    TEXT,                   -- 原始金额表述
    laws           TEXT,                   -- 违反法律条文
    summary        TEXT,                   -- 违法事实摘要
    content        TEXT,                   -- 原文全文
    keyword        TEXT,                   -- 关键词标签（"|" 分隔，同时写入 keyword_json）
    keyword_json   TEXT,                   -- 关键词标签 JSON 数组（供 json_each 聚合）
    laws_json      TEXT,                   -- 法律法规 JSON 数组
    ban_involved   INTEGER DEFAULT 0,      -- 是否含市场禁入认定（2024起并入行政处罚决定书）
    is_target      INTEGER DEFAULT 0,      -- 是否为期货/证券公司主体（平台目标口径）
    related        TEXT,                   -- 文中出现的其他期货/证券机构（非处罚主体）
    level          TEXT,                   -- 责任层级：机构/分支机构/负责人/员工
    created_at     TEXT,
    updated_at     TEXT,
    UNIQUE(source, source_key)
);

CREATE INDEX IF NOT EXISTS idx_cases_date   ON cases(publish_date);
CREATE INDEX IF NOT EXISTS idx_cases_year   ON cases(year);
CREATE INDEX IF NOT EXISTS idx_cases_cat    ON cases(category);
CREATE INDEX IF NOT EXISTS idx_cases_entity ON cases(entity);
CREATE INDEX IF NOT EXISTS idx_cases_type   ON cases(entity_type);
CREATE INDEX IF NOT EXISTS idx_cases_src    ON cases(source);

CREATE TABLE IF NOT EXISTS crawl_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_date    TEXT,
    source      TEXT,
    target      TEXT,
    fetched     INTEGER DEFAULT 0,
    inserted    INTEGER DEFAULT 0,
    updated     INTEGER DEFAULT 0,
    status      TEXT,
    message     TEXT,
    created_at  TEXT
);

CREATE TABLE IF NOT EXISTS daily_digest (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    digest_date TEXT UNIQUE,
    stats_json  TEXT,
    new_cases   INTEGER DEFAULT 0,
    training    TEXT,          -- 每日培训内容
    created_at  TEXT
);

CREATE TABLE IF NOT EXISTS training_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    train_date  TEXT,
    content     TEXT,
    created_at  TEXT
);
"""


def get_conn(path=DB_PATH):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db(path=DB_PATH):
    conn = get_conn(path)
    conn.executescript(SCHEMA)
    conn.commit()
    conn.close()


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


if __name__ == "__main__":
    init_db()
    print("DB initialized:", DB_PATH)


def migrate():
    """为已存在的库补充新字段。"""
    conn = get_conn()
    existing = {r["name"] for r in conn.execute("PRAGMA table_info(cases)")}
    for col, ddl in (("keyword_json", "TEXT"), ("laws_json", "TEXT"),
                     ("ban_involved", "INTEGER DEFAULT 0"),
                     ("is_target", "INTEGER DEFAULT 0"),
                     ("related", "TEXT"), ("level", "TEXT")):
        if col not in existing:
            conn.execute(f"ALTER TABLE cases ADD COLUMN {col} {ddl}")
    conn.commit()
    conn.close()


def purge_out_of_range(start_year=2017):
    """删除起始年之前的记录（历史库口径以 start_year 为界）。"""
    conn = get_conn()
    n = conn.execute("DELETE FROM cases WHERE year IS NOT NULL AND year < ?",
                     (start_year,)).rowcount
    conn.commit()
    conn.close()
    return n
