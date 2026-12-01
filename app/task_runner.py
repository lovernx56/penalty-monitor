# -*- coding: utf-8 -*-
"""定时任务入口包装器。

解决 Windows 计划任务 0xC000013A (STATUS_CONTROL_C_EXIT)：
本机环境变量同时存在 HTTPS_PROXY 与 https_proxy（大小写重复），
Windows CreateProcess 对忽略大小写的重复键会直接失败，
导致任务进程一启动就被终止。

本脚本的职责：
  1. 清理重复的环境变量键（保留大写形式）
  2. 注入 git 非交互所需的环境变量
  3. 以干净的子进程环境执行真正的业务脚本
  4. 透传退出码，并写入日志
"""
import os
import subprocess
import sys
from datetime import datetime

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG_DIR = os.path.join(BASE, "logs")
LOG_FILE = os.path.join(LOG_DIR, "task_run.log")

# 这些变量大小写重复会破坏进程创建，统一只保留大写形式
PROXY_KEYS = ["HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "ALL_PROXY"]


def dedupe_env():
    """去掉大小写重复的环境变量键。"""
    env = dict(os.environ)
    seen = set()
    for k in list(env.keys()):
        lk = k.lower()
        if lk in seen:
            # 已存在同名的（小写）版本，删掉当前这个
            del env[k]
            continue
        seen.add(lk)
    # 代理变量只留大写形式，避免 CreateProcess 报重复键
    for k in PROXY_KEYS:
        lk = k.lower()
        # 找出所有同名变体
        variants = [x for x in list(env.keys()) if x.lower() == lk]
        if len(variants) > 1:
            # 保留第一个（通常是大写），删除其余
            keep = variants[0]
            for v in variants[1:]:
                del env[v]
            env[k] = env[keep]
    return env


def main():
    os.makedirs(LOG_DIR, exist_ok=True)
    if len(sys.argv) < 2:
        print("用法: task_runner.py <目标脚本> [参数...]")
        return 1

    target = sys.argv[1]
    args = sys.argv[2:]

    # 防递归：不允许以自己为目标
    if os.path.basename(target).lower() == "task_runner.py":
        print("拒绝以 task_runner.py 自身为目标（防递归）")
        return 2

    # 目标脚本转绝对路径（工作目录可能与调用方不同）
    if not os.path.isabs(target):
        cand = os.path.join(BASE, target)
        if not os.path.exists(cand):
            cand = os.path.abspath(target)
        target = cand
    if not os.path.exists(target):
        print(f"目标脚本不存在: {target}")
        return 3

    env = dedupe_env()
    # 补齐 git 所在目录到 PATH（计划任务环境可能不含 git）
    try:
        from gitutil import path_dirs
        extra = path_dirs()
        if extra:
            cur = env.get("PATH", "")
            env["PATH"] = ";".join(extra) + (";" + cur if cur else "")
    except Exception:
        pass
    # git 非交互：禁止弹凭据窗口、禁止等终端输入
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GCM_INTERACTIVE"] = "never"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"

    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cmd = [sys.executable, target] + args
    # 用 utf-8-sig（BOM）写日志，Windows 记事本能正确识别中文
    with open(LOG_FILE, "a", encoding="utf-8-sig") as log:
        log.write(f"\n{'='*60}\n[{stamp}] 执行：{' '.join(cmd)}\n")
        log.flush()
        try:
            p = subprocess.Popen(cmd, cwd=BASE, env=env,
                                 stdout=log, stderr=subprocess.STDOUT)
            rc = p.wait()
        except Exception as e:
            log.write(f"启动失败：{type(e).__name__} {e}\n")
            rc = 1
        log.write(f"[{datetime.now():%Y-%m-%d %H:%M:%S}] 退出码 {rc}\n")
        log.flush()
    return rc


if __name__ == "__main__":
    sys.exit(main())
