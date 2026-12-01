# -*- coding: utf-8 -*-
"""构建静态站点：把 data-loader.js 内联进 index.html。

为什么要内联：
    1. 消除加载顺序竞态（外链 script 异步加载时主脚本可能先执行）
    2. 消除路径问题（服务端 /static/ 与静态托管相对路径不同）
    3. 单文件更利于 GitHub Pages 部署

服务端模式下同样适用——内联后不需要额外的静态资源请求。
"""
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(BASE, "web")
SRC = os.path.join(WEB, "index.src.html")
OUT = os.path.join(WEB, "index.html")
LOADER = os.path.join(WEB, "data-loader.js")

MARK_START = "<!-- ===== 分片数据层（构建时内联） ===== -->"
MARK_END = "<!-- ===== /分片数据层 ===== -->"


def build():
    if not os.path.exists(SRC):
        print(f"未找到 {SRC}")
        return False
    with open(SRC, encoding="utf-8") as f:
        html = f.read()
    with open(LOADER, encoding="utf-8") as f:
        loader = f.read()

    if MARK_START in html and MARK_END in html:
        s = html.index(MARK_START) + len(MARK_START)
        e = html.index(MARK_END)
        html = html[:s] + f"\n<script>\n{loader}\n</script>\n" + html[e:]
    else:
        # 首次：把外链 script 替换为内联块
        html = html.replace(
            '<script src="data-loader.js"></script>',
            f"{MARK_START}\n<script>\n{loader}\n</script>\n{MARK_END}")
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(html)
    print(f"已构建 {OUT}（{os.path.getsize(OUT)/1024:.1f} KB，内联数据层 {len(loader)/1024:.1f} KB）")
    return True


if __name__ == "__main__":
    ok = build()
    sys.exit(0 if ok else 1)
