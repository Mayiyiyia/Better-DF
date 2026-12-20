# 接入 AUTO-MAS

- 版本：v1.0
- 最后更新：2026-11-22
- 关联：[技术架构](02-technical-architecture.md) · [运行手册](08-runbook.md) · [打包](09-packaging-and-theme.md)

## 1. 目标

让 AUTO-MAS 负责“多账号排队、定时、通知、失败重试”，BetterDF 只负责“一个账号的一次特勤处制造”。

分两步：

1. **通用脚本接入（推荐先做）**：不改 AUTO-MAS 代码，用它的 General 通用脚本任务把 BetterDF 当成外部程序调用。
2. **第一方任务接入（可选）**：仿照 AUTO-MAS 的 BetterGI 任务，写 `app/task/BetterDF/`，在前端增加专属配置页。工作量大，且要遵守 AGPL-3.0。

BetterDF 已提供无界面入口：

```bat
BetterDF.exe --run-once
```

默认读取 EXE 旁边的 `data\`；需要自定义目录时可加 `--data-dir <目录>`，但不要把带反斜杠的路径放进 AUTO-MAS 的“启动参数”（见 3.2 的说明）。

- 不创建 Qt 窗口、不弹窗、不启动日志悬浮窗。
- 运行结束后退出，退出码：`0` 全部成功，`1` 有失败/被停止，`2` 权限或配置错误。
- 一次只处理数据目录里**启用的账号**；配合 AUTO-MAS 的“每用户一份配置”，就能实现一人一号。
- 需要管理员权限；请让 AUTO-MAS 也以管理员身份启动，否则 BetterDF 会直接写失败日志并退出。

## 2. 日志协议

主日志是 `logs/betterdf.log`，AUTO-MAS 直接监控它即可（`LogPathFormat` 留空）。

无界面模式还会额外写一份按日期命名的备份日志 `logs/YYYY-MM-DD.log`，方便排障或给别的工具用；AUTO-MAS 不需要它。

每行格式：

```text
2026-11-22 08:23:47  INFO      [BetterDF] RUN_DONE ok=1 fail=0 total=1 stopped=no
```

关键标记：

| 标记 | 含义 |
| --- | --- |
| `[BetterDF] RUN_START account=... count=...` | 开始运行 |
| `[BetterDF] ACCOUNT_OK ...` | 单个账号完成 |
| `[BetterDF] ACCOUNT_FAIL ...` | 单个账号失败（**不要**用它判最终失败，后面还有退出清理） |
| `[BetterDF] RUN_FAIL ...` | 权限/配置/运行异常 |
| `[BetterDF] ACCOUNT_RESULT <账号名> 成功√` / `失败×（原因）` | 逐账号结果明细，RUN_DONE 前逐行输出，供推送日志采集进任务报告 |
| `[BetterDF] RUN_DONE ok=N fail=M total=T stopped=yes/no` | 整轮结束，AUTO-MAS 用它判定最终结果 |

## 3. AUTO-MAS General 配置

### 3.1 准备 BetterDF

1. 用 `scripts\build_exe.py` 打包，得到 `dist\BetterDF\BetterDF.exe`；连同 `_internal` 目录一起使用。**不要用 `run.bat` 作为主程序**，它 `start` 后立刻返回，AUTO-MAS 会以为脚本已退出。
2. 先手动运行一次 `BetterDF.exe --run-once`，确认：
   - `C:\BetterDF\logs\` 和 `C:\BetterDF\data\` 目录已创建；
   - `logs\betterdf.log` 里出现 `[BetterDF] RUN_START` / `[BetterDF] RUN_DONE`；
   - 账号能正常登录并进入特勤处。
3. 确认 AUTO-MAS 以管理员身份运行。

### 3.2 新建通用脚本

在 AUTO-MAS：`脚本 → 新建 → General（通用脚本）`，按下表填写。

| AUTO-MAS 字段 | 建议值 |
| --- | --- |
| 脚本名称 | `BetterDF 特勤处` |
| 脚本根目录 `Info.RootPath` | `C:\BetterDF` |
| 主程序路径 `Script.ScriptPath` | `C:\BetterDF\BetterDF.exe` |
| 启动参数 `Script.Arguments` | `--run-once`（**不要**在参数里放 Windows 反斜杠路径，AUTO-MAS 用 POSIX `shlex.split` 会吃掉反斜杠） |
| 追踪子进程 `Script.IfTrackProcess` | 否 |
| 配置路径 `Script.ConfigPath` | `C:\BetterDF\data\config.json` |
| 配置路径模式 `Script.ConfigPathMode` | 文件 |
| 更新配置模式 `Script.UpdateConfigMode` | 从不（`Never`） |
| 日志路径 `Script.LogPath` | `C:\BetterDF\logs\betterdf.log` |
| 日志路径格式 `Script.LogPathFormat` | **留空**（UI 默认 `%Y-%m-%d` 会让固定文件名匹配失败） |
| 时间戳起止 `Script.LogTimeStart/End` | `1` / `19` |
| 时间戳格式 `Script.LogTimeFormat` | `%Y-%m-%d %H:%M:%S` |
| 成功日志 `Script.SuccessLog`（正则） | `\[BetterDF\] RUN_DONE ok=\d+ fail=0 total=\d+ stopped=no` |
| 错误日志 `Script.ErrorLog`（正则） | `\[BetterDF\] (RUN_FAIL\|RUN_DONE [^\r\n]*(fail=[1-9]\d*\|stopped=yes))` |
| 是否由 MAS 管理游戏 `Game.Enabled` | 否（BetterDF 自己启动官方启动器/游戏） |
| 单次运行超时 `Run.RunTimeLimit`（分钟） | `20`（登录+启动+四部门，含验证码处理时间） |
| 运行次数重试 `Run.RunTimesLimit` | `2` |
| 单账号总时限 `Run.HardTimeLimit`（分钟） | `60` |
| 推送日志采集 `Script.PushLogEnabled` | 是（开启后逐账号明细进任务报告） |
| 推送日志规则 `Script.PushLogPatterns` | `[{"type":"split","match":"ACCOUNT_RESULT","head":"ACCOUNT_RESULT","headInclude":true}]` |

说明：

- `Game.Enabled=否`：BetterDF 必须通过官方启动器登录（密码由启动器回填），如果 AUTO-MAS 再启动一次游戏会冲突。
- `IfTrackProcess=否`：主进程就是 BetterDF 本身，它会一直存活到整轮结束。
- 成功/失败必须用 **Regex**。若成功只写 `RUN_DONE`，失败轮也会先命中并被判成功；错误日志不要用 `ACCOUNT_FAIL`，它在退出清理之前出现，AUTO-MAS 会提前杀进程。
- 推送日志采集：BetterGI/ZZZ 一条龙在 AUTO-MAS 里有原生适配器专属解析日志节点，所以报告有明细；通用脚本没有专属解析，靠「推送日志采集」规则从日志里提取。开启上表两项后，报告里每个用户下会出现 `HH:MM - 账号123 成功√` / `账号23 失败×（原因）`。不开启不影响成功/失败判定。
- `ConfigPathMode=文件` 只注入 `config.json`；`craft_state.json` 留在 `data\` 下按账号名分桶，不会因为切换用户丢失。
- 如果不想让 AUTO-MAS 注入配置，也可以把 `ConfigPathMode` 设为“原生”，每个用户手动维护 `data\config.json`。

### 3.3 每个账号一份配置

AUTO-MAS 的多账号机制是“每个 User 一份配置副本，运行时下发到 `ConfigPath`”。BetterDF 需要：

1. 每个 User 的 `config.json` 里 **只启用一个账号**；
2. `settings.launcher_path` 指向该机器的官方启动器；
3. `settings.department_items` 填好四部门物品（可留空，留空用顶置物品）。

在 AUTO-MAS 的 BetterDF 脚本下为每个 QQ 建一个 User：

1. 点该用户的“通用配置”按钮，AUTO-MAS 会无参启动 BetterDF GUI；
2. 在 BetterDF 里只保留/启用该账号，填好启动器路径和物品，保存并关闭；
3. 回 AUTO-MAS 保存配置，AUTO-MAS 会把 `data\config.json` 复制成该用户的配置副本。

这样每个用户运行时：

```text
用户 A → 注入 A 的 config.json → BetterDF --run-once → 只跑 A 一个账号
用户 B → 注入 B 的 config.json → BetterDF --run-once → 只跑 B 一个账号
...
```

`craft_state.json` 不需要按用户复制：它就在 `data\` 下，按账号名分桶；AUTO-MAS 只替换 `config.json`，不会动它。

**为什么必须“只启用一个账号”**：General 的启动参数是脚本级静态参数，不能按用户传 `--account`；如果某个用户的 `config.json` 里有多个启用账号，BetterDF 会在这一轮里连续跑多个账号，破坏 AUTO-MAS 的一人一号映射。

### 3.4 建议加一个清理批处理

AUTO-MAS 超时/失败时是强杀进程，BetterDF 的 `finally` 可能来不及执行，游戏/启动器会残留。建议建 `C:\BetterDF\mas_cleanup.bat`：

```bat
@echo off
taskkill /F /IM DeltaForceClient-Win64-Shipping.exe >nul 2>&1
taskkill /F /IM delta_force_launcher.exe >nul 2>&1
exit /b 0
```

在 AUTO-MAS 用户配置里把“任务前脚本 / 任务后脚本”都指向它。这样每个用户开始前、结束后都会清一次游戏进程。

### 3.5 验证

1. 在 AUTO-MAS 里单独运行一个用户，确认：
   - 游戏被启动并登录；
   - 日志页能看到 `[BetterDF] RUN_START`；
   - 结束后能看到 `[BetterDF] RUN_DONE ok=1 fail=0 total=1 stopped=no`；
   - AUTO-MAS 显示成功。
2. 故意把 `launcher_path` 写错，确认 AUTO-MAS 能读到 `[BetterDF] RUN_FAIL` 并显示失败。
3. 故意以非管理员启动 AUTO-MAS，确认报错是 `RUN_FAIL 需要管理员权限`。
4. 再跑第二个用户，确认两个账号的数据互不覆盖。

## 4. 第一方任务接入（后续可选）

如果以后要做成 AUTO-MAS 内置脚本（像 MAA/BetterGI 那样），参考：

- `app/task/BetterGI/manager.py`：脚本级管理器、用户列表、检查逻辑；
- `app/task/BetterGI/AutoProxy.py`：单用户运行、日志协议、进程/游戏管理、失败重试；
- `app/task/BetterGI/ScriptConfig.py`：配置下发/回写；
- `frontend/src/views/EditView/Script/GeneralScriptEdit.vue` 与 `BetterGI` 相关页面：前端配置表单。

BetterDF 侧需要提前稳定这些接口：

1. `--run-once --account <QQ>`、`--data-dir`、`--launcher`；
2. 每账号独立数据目录；
3. 固定日志标记与退出码；
4. 可选的 JSON 结果文件（账号、四部门状态、失败原因）。

## 5. 许可证

- BetterDF：GPL-3.0。
- AUTO-MAS：AGPL-3.0。
- 三月七小助手：GPL-3.0。

**进程级接入**（General 通用脚本）只是调用外部程序，不复制 AUTO-MAS 代码，边界最清晰。

**代码级接入**（新增 `app/task/BetterDF/`）意味着把 BetterDF 的适配代码放进 AUTO-MAS 仓库；分发时整个组合要遵守 AGPL-3.0 的源代码提供义务。不要把 AUTO-MAS 的代码直接复制进 BetterDF 的 GPL 部分。

## 6. 常见问题

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| AUTO-MAS 一直等日志 | 当天 `logs\YYYY-MM-DD.log` 还没生成 | 先手动运行一次 `--run-once`，或确认 `logs` 目录存在 |
| 日志读到了但判失败 | 成功/错误正则写错 | 用 Split 模式先填 `RUN_DONE` 验证，再换正则 |
| BetterDF 启动即退出 | 未以管理员运行 | 让 AUTO-MAS 以管理员身份启动 |
| 启动器被重复拉起 | AUTO-MAS 的 `Game.Enabled` 开了 | 关掉，交给 BetterDF |
| 制造状态丢失 | `UpdateConfigMode` 不是“成功时” | 改成 `Success` 或 `Always` |
| 第二个账号数据串了 | 所有用户共用同一份 `data` | 每个 User 放独立的配置副本 |
