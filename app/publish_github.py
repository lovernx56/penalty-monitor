# -*- coding: utf-8 -*-
"""采集并推送到 GitHub（触发 Pages 自动部署）。

这是每日更新的**主路径**：
    Windows 计划任务 09:00 → collect.py → export_web_data.py → git push
    → GitHub 收到 push → Actions 自动部署 → Pages 更新

GitHub Actions 的定时任务作为**备用路径**（万一本地机器不开机）。

用法：
    python app/publish_github.py            # 采集 + 导出 + 提交 + 推送
    python app/publish_github.py --no-collect   # 只导出 + 提交 + 推送
    python app/publish_github.py --dry-run       # 只看会提交什么，不实际推送
"""
import argparse
import os
import subprocess
import sys
from datetime import datetime

from gitutil import find_git

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GIT = find_git()
sys.path.insert(0, os.path.join(BASE, "app"))


def run(cmd, cwd=BASE, check=True, timeout=3600, env=None):
    """执行命令。

    shell=False + 参数列表：避免 Windows 下多余的 cmd.exe 嵌套层，
    也避免路径含空格时的引号问题。
    """
    e = dict(os.environ)
    if env:
        e.update(env)
    # 非交互环境：禁止 git 弹凭据窗口、禁止等待终端输入
    e.setdefault("GIT_TERMINAL_PROMPT", "0")
    e.setdefault("GCM_INTERACTIVE", "never")

    if isinstance(cmd, str):
        cmd = cmd if os.name == "nt" else cmd
    print(f"$ {' '.join(cmd) if isinstance(cmd, (list, tuple)) else cmd}")
    try:
        r = subprocess.run(cmd, shell=False, cwd=cwd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout, env=e)
    except subprocess.TimeoutExpired:
        print(f"    ! 命令超时（{timeout}s）已终止")
        if check:
            raise SystemExit(f"命令超时：{cmd}")
        return 124, ""
    except FileNotFoundError as ex:
        print(f"    ! 找不到可执行文件：{ex}")
        if check:
            raise SystemExit(f"命令失败：{cmd}")
        return 127, ""
    out = (r.stdout or "") + (r.stderr or "")
    if out.strip():
        print(out.strip()[-2000:])
    if check and r.returncode != 0:
        raise SystemExit(f"命令失败（{r.returncode}）：{cmd}")
    return r.returncode, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-collect", action="store_true", help="跳过采集，只导出并推送")
    ap.add_argument("--full", action="store_true", help="全量采集（慢，首次建库用）")
    ap.add_argument("--dry-run", action="store_true", help="只做导出和 diff 检查，不推送")
    ap.add_argument("--remote", default="origin")
    ap.add_argument("--branch", default="main")
    args = ap.parse_args()

    print("=" * 66)
    print(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] GitHub 发布流程")
    print("=" * 66)

    # ---- 1. 采集 ----
    if not args.no_collect:
        print(">>> 1/5 采集数据")
        # 定时任务用增量模式（每栏目最近 15 页，约 30 秒）；
        # 全量采集耗时 24 分钟，适合首次建库，不适合每日定时。
        cmd = [sys.executable, os.path.join(BASE, "app", "collect.py")]
        if args.full:
            cmd.append("--full")
        rc, _ = run(cmd, check=False)
        if rc != 0:
            print("    采集未完全成功，仍继续导出（保留上一版数据）")

    # ---- 2. 导出分片 ----
    print(">>> 2/5 导出 Web 数据")
    run([sys.executable, os.path.join(BASE, "app", "export_web_data.py")])

    # ---- 3. 静态校验 ----
    print(">>> 3/5 校验导出结果")
    import json
    mp = os.path.join(BASE, "web", "data", "manifest.json")
    if not os.path.exists(mp):
        raise SystemExit("manifest.json 未生成，终止")
    m = json.load(open(mp, encoding="utf-8"))
    print(f"    案例 {m['total']} 条，分片 {len(m['years'])} 个，"
          f"{m['data_bytes']/1024/1024:.1f} MB")
    if m["total"] < 100:
        raise SystemExit("数据量异常，终止推送")

    # ---- 4. 提交 ----
    print(">>> 4/5 提交变更")
    # core.autocrlf=false：避免 Windows 换行符转换警告刷屏
    # （.gitattributes 已保证仓库内为 LF）
    run([GIT, "-c", "core.autocrlf=false", "-c", "core.safecrlf=false",
         "add", "-A", "web/data", "web", ".github", "app"], check=False)
    # 确保数据库与日志没被加进来（路径写法需与 git 通用）
    run([GIT, "reset", "-q", "--", "data/penalty.db", "logs",
         "penalty-monitor-offline.html"], check=False)

    rc, out = run([GIT, "status", "--porcelain"], check=False)
    changed = [l for l in out.strip().split("\n") if l.strip()]
    if not changed:
        print("    无数据变化，跳过提交")
        return
    for l in changed[:15]:
        print("    ", l[:110])
    if len(changed) > 15:
        print(f"     ... 共 {len(changed)} 个文件")

    if args.dry_run:
        print("\n[dry-run] 未实际提交推送。")
        return

    msg = f"数据更新 {datetime.now():%Y-%m-%d %H:%M}"
    run([GIT, "commit", "-m", msg], check=False)

    # ---- 5. 推送 ----
    print(">>> 5/5 推送到 GitHub")
    rc, _ = run([GIT, "remote", "get-url", args.remote], check=False)
    if rc != 0:
        print(f"    未配置远端 {args.remote}，跳过推送")
        print("    （数据已本地提交，配置远端后执行 git push 即可）")
        return
    rc, out = run([GIT, "push", args.remote, f"HEAD:{args.branch}"],
                  check=False, timeout=300)
    if rc != 0:
        # 降级：主站被代理阻断时改走 api.github.com 的 git data interface
        print("\n常规推送失败，尝试 API 通道推送…")
        api_rc, _ = run([sys.executable,
                          os.path.join(BASE, "app", "push_via_api.py"),
                          "--branch", args.branch],
                         check=False, timeout=1800)
        if api_rc != 0:
            print("\n推送失败（不影响本地采集与提交）。常见原因：")
            print("  · 未配置凭据 → 用 Personal Access Token 设置 remote url")
            print("  · 仓库不存在 → 先在 GitHub 上创建空仓库（不要勾选 README）")
            print("  · 分支名不符 → 用 --branch 指定实际分支名")
            print("  · 网络不可达 → 检查本机能否访问 github.com")
            print("  · 代理阻断主站 → 手动执行 python app/push_via_api.py")
            raise SystemExit(1)
        # API 通道会重建提交，SHA 与本地不同；把本地归一到远端
        run([GIT, "fetch", args.remote, args.branch], check=False, timeout=300)
        run([GIT, "reset", "--soft", f"{args.remote}/{args.branch}"], check=False)
    print("\n完成。GitHub Actions 将自动重新部署 Pages（约 1-2 分钟）。")


if __name__ == "__main__":
    main()
