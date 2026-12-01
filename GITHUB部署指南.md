# GitHub 部署指南

## 零、当前部署状态（已上线）

| 项 | 值 |
| --- | --- |
| 仓库 | `https://github.com/lovernx56/penalty-monitor` |
| 站点 | `https://lovernx56.github.io/penalty-monitor/` |
| 分支 | `main` |
| Pages Source | GitHub Actions（`deploy-pages.yml`） |
| 可见性 | Public（免费账号发布 Pages 的要求） |
| 每日更新 | 本地计划任务 09:00 为主，Actions cron 01:00 UTC 为备 |

首次部署曾失败一次，原因：Pages 站点是在首次 push **之后**才启用的，
`configure-pages` 步骤取不到站点报 404。启用 Pages 后重跑工作流即成功。
**新仓库首次部署务必先开 Pages，再 push。**

---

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
- 仓库名：`penalty-monitor`
- **不要**勾选 "Add a README"（本地已有）
- 可见性：**Public**（免费账号发布 Pages 的要求；
  Private 仓库发布 Pages 需 Pro 计划）

本次实际创建的仓库：`lovernx56/penalty-monitor`（Public）。
也可以用 API 建：

```bash
curl -X POST -H "Authorization: Bearer $TOKEN" \
  -H "Accept: application/vnd.github+json" \
  https://api.github.com/user/repos \
  -d '{"name":"penalty-monitor","private":false,"auto_init":false}'
```

### 2. 生成访问令牌

本次实际使用的是 **classic token**（权限 `gist, repo, workflow`），
已存入 Windows 凭据管理器，`git credential fill` 可直接取出，无需再配 remote URL。

新建 token：GitHub → Settings → Developer settings → Personal access tokens →
Tokens (classic) → Generate new token：

| 权限 | 范围 | 说明 |
| --- | --- | --- |
| repo | Full control | 推送数据更新、创建仓库 |
| workflow | 勾选 | 推送含工作流文件时必需 |
| gist | 勾选 | 无实际依赖，留着方便 |

Fine-grained tokens 需要额外单独授予 Pages 权限；用 classic token 更省事。

### 3. 配置远端并推送

```bash
cd C:\Users\Administrator\WorkBuddy\2026-11-30-11-02-34\penalty-monitor

# 远端（凭据由 Windows 凭据管理器提供，不写进 URL）
git remote add origin https://github.com/lovernx56/penalty-monitor.git

# 首次提交
git add -A
git commit -m "初始化：期货/证券处罚监测平台"
git push -u origin main
```

> token 不要写进 remote URL——会留在 `.git/config` 里。
> 用 Windows 凭据管理器（`git config --global credential.helper manager`），
> 推送时输入用户名 + token，之后自动保存。

### 4. 开启 GitHub Pages

**顺序很重要：先开 Pages，再 push。**
（反过来会导致首次 `deploy-pages.yml` 在 `configure-pages` 步骤报
`Get Pages site failed ... Not Found`，因为推送时 Pages 站点还不存在。）

方式一（网页）：仓库 → Settings → Pages → Build and deployment →
Source 选 **GitHub Actions**。

方式二（API，一条命令搞定）：

```bash
curl -X POST -H "Authorization: Bearer $TOKEN" \
  -H "Accept: application/vnd.github+json" \
  https://api.github.com/repos/lovernx56/penalty-monitor/pages \
  -d '{"build_type":"workflow"}'
```

开启后 `push` 触发 `deploy-pages.yml`，约 1-2 分钟发布到
`https://lovernx56.github.io/penalty-monitor/`。

若已先 push 过才发现 404，手动重跑一次工作流即可：
Actions → 对应运行 → Re-run，或调用 API：
```bash
curl -X POST -H "Authorization: Bearer $TOKEN" \
  https://api.github.com/repos/lovernx56/penalty-monitor/actions/runs/<run_id>/rerun
```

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
延迟较高（实测单次请求 1-3 秒）。
工作流已改为**增量采集**（与本地主路径一致），实测约 10-20 分钟；
若遇网络波动可能失败，失败时会保留上一版数据，次日自动重试。

> 实测记录：2026-12-01 首次跑 Actions 时用的是全量采集（`--full`），
> 采集步骤跑了 30 分钟仍未结束；改增量后更适合每日兜底。
> 首次建库（全量）请在本地跑：`python app/collect.py --full`。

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
