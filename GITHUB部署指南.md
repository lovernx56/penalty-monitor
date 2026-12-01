# GitHub 部署指南

## 一、整体架构

```
                     ┌─────────────────────────────────────┐
   每天 09:00        │  路径 A（主）：本地 Windows 机器      │
   ──────────►      │  计划任务 → 采集 → 导出分片 → git push│
                     └──────────────┬──────────────────────┘
                                    │ push
                                    ▼
                     ┌─────────────────────────────────────┐
                     │  GitHub 仓库（main 分支）             │
                     │  web/data/  ← 分片数据（按年）        │
                     └──────────────┬──────────────────────┘
                                    │ push 触发
                                    ▼
                     ┌─────────────────────────────────────┐
                     │  GitHub Actions → Pages 自动部署      │
                     │  → https://<user>.github.io/<repo>/   │
                     └─────────────────────────────────────┘

                     ┌─────────────────────────────────────┐
   备用路径          │  路径 B：GitHub Actions 定时任务       │
   ──────────►      │  cron 01:00 UTC（= 北京 09:00）       │
                     │  机器不开机时由它兜底                 │
                     └─────────────────────────────────────┘
```

## 二、前置准备

### 1. 创建仓库

在 GitHub 上新建仓库：
- 仓库名建议：`penalty-monitor`
- **不要**勾选 "Add a README"（本地已有）
- 可见性：**建议 Private**（Pages 对 Private 仓库需 Pro 计划；
  若用免费账号则选 Public）

### 2. 生成访问令牌

GitHub → Settings → Developer settings → Personal access tokens →
Fine-grained tokens → 新建：

| 权限 | 范围 | 说明 |
| --- | --- | --- |
| Contents | Read and write | 推送数据更新 |
| Actions | Read and write | 查看工作流运行状态 |
| Pages | Read and write | 部署到 Pages |

勾选后复制 token（只显示一次）。

### 3. 配置远端并推送

```bash
cd C:\Users\Administrator\WorkBuddy\2026-11-30-11-02-34\penalty-monitor

# 设置远端（把 <user> 和 <repo> 换成实际值）
git remote add origin https://<user>:<token>@github.com/<user>/<repo>.git

# 首次提交
git add -A
git commit -m "初始化：期货/证券处罚监测平台"
git push -u origin main
```

> 推送后 token 会留在 remote URL 里。建议改用凭据管理器：
> ```bash
> git config --global credential.helper manager
> git remote set-url origin https://github.com/<user>/<repo>.git
> ```
> 推送时输入用户名和 token，之后凭据由系统管理保存。

### 4. 开启 GitHub Pages

仓库 → Settings → Pages → Build and deployment →
Source 选 **GitHub Actions**。

首次 push 后 Actions 会自动跑 `deploy-pages.yml`，
约 1-2 分钟后站点地址显示在 Pages 设置页，形如
`https://<user>.github.io/<repo>/`。

## 三、每日更新怎么跑

### 主路径（推荐）：本地机器

已注册 Windows 计划任务 `PenaltyMonitorDaily`（每日 09:00），
它跑的就是完整发布脚本（采集 → 导出 → 提交 → 推送）。

任务通过 `run_task.bat` 启动而非直接调 Python——本机同时存在
`HTTPS_PROXY` 与 `https_proxy`（大小写重复），Windows CreateProcess
会直接失败导致任务被 `0xC000013A` 终止；`cmd.exe` 重建环境块可规避。

如需重建任务，用下面命令（保持 `cmd.exe` + `run_task.bat` 两层）：

```powershell
$wd  = 'C:\Users\Administrator\WorkBuddy\2026-11-30-11-02-34\penalty-monitor'
$bat = Join-Path $wd 'run_task.bat'
$app = Join-Path $wd 'app\publish_github.py'
$arg = '/c ""' + $bat + '" "' + $app + '""'

$act = New-ScheduledTaskAction -Execute 'C:\WINDOWS\system32\cmd.exe' `
       -Argument $arg -WorkingDirectory $wd
$trg = New-ScheduledTaskTrigger -Daily -At 9:00am
$st  = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries `
       -DontStopIfGoingOnBatteries -ExecutionTimeLimit (New-TimeSpan -Hours 3)
$prn = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Highest

Register-ScheduledTask -TaskName 'PenaltyMonitorDaily' -Action $act -Trigger $trg `
  -Settings $st -Principal $prn -Force
```

脚本会依次完成：采集 → 导出分片 → 校验 → git commit → git push
→ 触发 Actions 重新部署 Pages。

### 备用路径：GitHub Actions 定时

`.github/workflows/daily-update.yml` 已配置 cron `0 1 * * *`
（UTC 01:00 = 北京 09:00），本地机器不开机时由它兜底。

**注意**：GitHub 托管的 runner 在美国机房，访问 csrc.gov.cn
延迟较高（实测单次请求 1-3 秒），全量采集约 25 分钟；
若遇网络波动可能失败，失败时会保留上一版数据，次日自动重试。

### 手动触发

GitHub 仓库 → Actions → "每日采集更新" → Run workflow

本地手动发布：

```bash
python app/publish_github.py              # 采集 + 导出 + 提交 + 推送
python app/publish_github.py --no-collect  # 只导出 + 提交 + 推送
python app/publish_github.py --dry-run    # 只看会提交什么，不推送
```

## 四、数据体积控制

| 内容 | 体积 | 是否入库 |
| --- | ---: | --- |
| 完整 SQLite 数据库 | 197 MB | ❌ `.gitignore` 排除 |
| 目标案例分年 JSONL（含全文） | 23 MB | ✅ 按年 10 个文件 |
| 每年增量 | 2-4 MB | 每日只改当年 + 去年两个文件 |

分片的意义：每次 push 的 diff 稳定在 2-3 MB，
git 历史不会因为全量数据而膨胀。

前端按需加载：启动只拉当年 + 去年分片，
用户检索跨年范围时才补载对应年份。

## 五、常见问题

**Q：Actions 访问证监会网站超时？**
A：工作流已设 90 分钟超时、失败自动保留旧数据。
可改用本地主路径（路径 A），不依赖 Actions 采集。

**Q：Pages 显示 404？**
A：检查 Settings → Pages 的 Source 是否选了 "GitHub Actions"；
再看 Actions 里 `deploy-pages.yml` 是否跑成功。

**Q：数据没更新？**
A：Actions → "每日采集更新" 看运行日志；
本地查 `python app/publish_github.py --dry-run` 看 diff。

**Q：想改成私有部署？**
A：不用 GitHub Pages，把 `web/` 目录传到服务器（Nginx/静态托管），
再把 `web/data/` 目录挂到服务器的定时任务上更新即可。
