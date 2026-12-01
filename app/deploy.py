# -*- coding: utf-8 -*-
"""部署脚本：打包项目并同步到服务器。

用法：
  python app/deploy.py pack                 # 仅打包
  python app/deploy.py upload               # 打包并上传到服务器
  python app/deploy.py restart              # 重启服务器上的服务
  python app/deploy.py status               # 查看运行状态

服务器配置在 deploy.json（首次使用请先编辑）。
"""
import json
import os
import shutil
import subprocess
import sys
import tarfile
import time

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_PATH = os.path.join(BASE, "deploy.json")
TARBALL = os.path.join(BASE, "penalty-monitor.tar.gz")

DEFAULT_CONFIG = {
    "host": "47.82.119.113",
    "user": "root",
    "port": 22,
    "remote_dir": "/opt/penalty-monitor",
    "service_port": 8001,
    "python": "python3",
    "systemd_service": "penalty-monitor",
}


def load_config():
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, encoding="utf-8") as f:
            cfg = json.load(f)
        base = dict(DEFAULT_CONFIG)
        base.update(cfg)
        return base
    return dict(DEFAULT_CONFIG)


def pack():
    """打包代码（排除数据与日志）。"""
    if os.path.exists(TARBALL):
        os.remove(TARBALL)
    with tarfile.open(TARBALL, "w:gz") as tf:
        for item in os.listdir(BASE):
            if item in ("data", "logs", "deploy.json", "__pycache__",
                        "penalty-monitor.tar.gz", ".git"):
                continue
            path = os.path.join(BASE, item)
            tf.add(path, arcname=item)
    size = os.path.getsize(TARBALL) / 1024
    print(f"已打包 {TARBALL}（{size:.1f} KB）")
    return TARBALL


def scp(cfg, src, dst):
    cmd = f'scp -P {cfg["port"]} "{src}" {cfg["user"]}@{cfg["host"]}:{dst}'
    print(f"$ {cmd}")
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr)
        raise SystemExit("上传失败")
    print("上传完成")


def ssh(cfg, cmd, show=False):
    full = f'ssh -p {cfg["port"]} {cfg["user"]}@{cfg["host"]} "{cmd}"'
    r = subprocess.run(full, shell=True, capture_output=True, text=True)
    if show:
        print(r.stdout)
    if r.returncode != 0:
        print(f"stderr: {r.stderr[:400]}")
    return r


def upload():
    cfg = load_config()
    pack()
    ssh(cfg, f"mkdir -p {cfg['remote_dir']}")
    scp(cfg, TARBALL, f"{cfg['remote_dir']}/")
    ssh(cfg, f"cd {cfg['remote_dir']} && tar xzf penalty-monitor.tar.gz")
    ssh(cfg, f"cd {cfg['remote_dir']} && "
              f"{cfg['python']} -m pip install fastapi 'uvicorn[standard]' "
              f"--quiet --break-system-packages 2>/dev/null || "
              f"{cfg['python']} -m pip install fastapi 'uvicorn[standard]' --quiet")
    print("代码已同步。重启服务：python app/deploy.py restart")


def restart():
    cfg = load_config()
    # systemd 方式（优先）
    r = ssh(cfg, f"systemctl restart {cfg['systemd_service']} 2>&1")
    if "Failed" in r.stdout or "not found" in r.stdout:
        # 回退：nohup 直接起
        print("systemd 不可用，回退 nohup 启动")
        ssh(cfg, f"pkill -f 'app/server.py' 2>/dev/null; "
                 f"cd {cfg['remote_dir']} && "
                 f"nohup {cfg['python']} app/server.py > logs/server.log 2>&1 &")
    time.sleep(3)
    ssh(cfg, f"curl -s http://127.0.0.1:{cfg['service_port']}/api/overview "
             f"| head -c 400", show=True)
    print(f"\n服务地址：http://{cfg['host']}:{cfg['service_port']}")


def status():
    cfg = load_config()
    ssh(cfg, f"curl -s http://127.0.0.1:{cfg['service_port']}/api/overview",
        show=True)
    ssh(cfg, f"ps aux | grep -c '[a]pp/server.py'", show=True)
    ssh(cfg, f"cd {cfg['remote_dir'] && ls -la data/ 2>/dev/null | tail -5",
        show=True)


def setup_systemd():
    """在服务器上生成 systemd 服务单元（需 root）。"""
    cfg = load_config()
    unit = f"""[Unit]
Description=Penalty Monitor Web Service
After=network.target

[Service]
Type=simple
WorkingDirectory={cfg['remote_dir']}
ExecStart={cfg['python']} app/server.py
Restart=always
RestartSec=10
Environment=PORT={cfg['service_port']}

[Install]
WantedBy=multi-user.target
"""
    path = os.path.join(BASE, "penalty-monitor.service")
    with open(path, "w", encoding="utf-8") as f:
        f.write(unit)
    scp(cfg, path, "/etc/systemd/system/")
    ssh(cfg, f"systemctl daemon-reload && systemctl enable {cfg['systemd_service']} "
             f"&& systemctl restart {cfg['systemd_service']}", show=True)
    print("systemd 服务已配置")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "pack"
    {"pack": pack, "upload": upload, "restart": restart,
     "status": status, "systemd": setup_systemd}.get(cmd, pack)()
