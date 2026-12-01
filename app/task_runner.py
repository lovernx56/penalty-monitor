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
    target = sys.argv[1] if len(sys.argv) > 1 else os.path.join(BASE, "app", "collect.py")
    args = sys.argv[2:]

    env = dedupe_env()
    # git 非交互：禁止弹凭据窗口、禁止等终端输入
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GCM_INTERACTIVE"] = "never"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUNBUFFERED"] = "1"

    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cmd = [sys.executable, target] + args
    with open(LOG_FILE, "a", encoding="utf-8") as log:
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
    sys.exit(rc)


if __name__ == "__main__":
    main()
