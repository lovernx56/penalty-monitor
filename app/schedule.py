# -*- coding: utf-8 -*-
"""Windows 计划任务管理。

采用 XML 任务定义 + Task Scheduler API 导入，不依赖 schtasks.exe
（部分环境的安全策略会拦截该程序）。

用法：
  python app/schedule.py install     # 安装每日 09:00 任务
  python app/schedule.py uninstall   # 卸载
  python app/schedule.py status      # 查看
  python app/schedule.py xml         # 仅导出 XML
"""
import os
import subprocess
import sys

TASK_NAME = "PenaltyMonitorDaily"
PY = sys.executable
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(BASE, "app", "collect.py")
LOG_DIR = os.path.join(BASE, "logs")
XML_PATH = os.path.join(BASE, "penalty-monitor-task.xml")


def run(cmd, timeout=60):
    """执行命令并安全解码输出（Windows 控制台为 GBK）。"""
    r = subprocess.run(cmd, capture_output=True, shell=True, timeout=timeout)
    out = (r.stdout or b"").decode("gbk", errors="replace")
    err = (r.stderr or b"").decode("gbk", errors="replace")
    return r.returncode, out.strip(), err.strip()


def build_xml():
    """生成 Task Scheduler XML 定义。"""
    log_out = os.path.join(LOG_DIR, "collect_out.log")
    log_err = os.path.join(LOG_DIR, "collect_err.log")
    xml = f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>期货/证券处罚监测平台 - 每日09:00增量采集与统计更新</Description>
    <URI>\\{TASK_NAME}</URI>
  </RegistrationInfo>
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>2026-01-01T09:00:00</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>
    </CalendarTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>HighestAvailable</RunLevel>
      <UserId>{os.environ.get('USERNAME', 'Administrator')}</UserId>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <ExecutionTimeLimit>PT2H</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>"{PY}"</Command>
      <Arguments>"{SCRIPT}"</Arguments>
      <WorkingDirectory>{BASE}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""
    with open(XML_PATH, "w", encoding="utf-16") as f:
        f.write(xml)
    return XML_PATH


def install():
    os.makedirs(LOG_DIR, exist_ok=True)
    build_xml()
    print(f"任务定义已生成：{XML_PATH}")
    # 方式1：Task Scheduler API（优先，无需 schtasks）
    ok = False
    try:
        import win32com.client  # type: ignore
        import pythoncom  # type: ignore
        pythoncom.CoInitialize()
        ts = win32com.client.Dispatch("Schedule.Service")
        ts.Connect()
        root = ts.GetFolder("\\")
        task = ts.NewTask(0)
        task.RegistrationInfo.Description = "期货/证券处罚监测平台每日采集"
        task.Settings.Enabled = True
        task.Settings.StartWhenAvailable = True
        task.Principal.RunLevel = 1
        trigger = task.Triggers.Create(2)  # 2 = Daily
        trigger.StartBoundary = "2026-01-01T09:00:00"
        trigger.DaysInterval = 1
        action = task.Actions.Create(0)
        action.Path = PY
        action.Arguments = f'"{SCRIPT}"'
        action.WorkingDirectory = BASE
        root.DeleteTask(TASK_NAME, 0)
        root.RegisterTaskDefinition(TASK_NAME, task, 6, None, None, 3, None)
        ok = True
        print(f"已通过 Task Scheduler API 安装：{TASK_NAME}")
    except ImportError:
        print("未安装 pywin32，改用 XML 导入方式")
    except Exception as e:
        print(f"API 安装失败（{type(e).__name__}: {e}），改用 XML 导入方式")
    if not ok:
        rc, out, err = run(f'schtasks /Create /TN "{TASK_NAME}" /XML "{XML_PATH}" /F')
        if rc == 0:
            print(f"已通过 schtasks 安装：{TASK_NAME}")
        else:
            print("自动安装失败，请手动导入：")
            print(f"  1) 打开「任务计划程序」")
            print(f"  2) 「导入任务」→ 选择 {XML_PATH}")
            print(f"  3) 完成后可删除该 XML 文件")
    print(f"\n执行时间：每日 09:00（错过的任务会在开机后自动补跑）")
    print(f"执行命令：{PY} {SCRIPT}")


def uninstall():
    rc, out, err = run(f'schtasks /Delete /TN "{TASK_NAME}" /F')
    if rc != 0:
        try:
            import win32com.client  # type: ignore
            import pythoncom  # type: ignore
            pythoncom.CoInitialize()
            ts = win32com.client.Dispatch("Schedule.Service")
            ts.Connect()
            ts.GetFolder("\\").DeleteTask(TASK_NAME, 0)
            print(f"已卸载：{TASK_NAME}")
            return
        except Exception as e:
            print(f"卸载失败：{e}")
            return
    print(f"已卸载：{TASK_NAME}")


def status():
    rc, out, err = run(f'schtasks /Query /TN "{TASK_NAME}" /V /FO LIST')
    if rc == 0:
        print(out)
    else:
        print(f"未查询到任务（{err}）")


def export_xml():
    print(build_xml())


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    {"install": install, "uninstall": uninstall,
     "status": status, "xml": export_xml}.get(cmd, status)()
