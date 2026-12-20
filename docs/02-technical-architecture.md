# 技术架构

- 版本：v0.1
- 状态：初稿；方案 B 已由用户视频确认，P3 自动点击需管理员权限
- 最后更新：2026-11-02
- 关联：[需求](01-product-requirements.md) · [脚本规范](03-scenario-script-spec.md) · [开发计划](05-development-plan.md)

## 1. 技术基线

### 1.1 复用现有原型，不推倒重来

工作区已有 `delta_automation` 原型，包含可用的：

- 窗口查找、DPI、前台激活（`delta_ops/windows.py`）
- 截图与 OpenCV 模板匹配（`delta_ops/vision.py`）
- Windows `SendInput` 键鼠（`delta_ops/controller.py`）
- 账号/任务/设置模型（`delta_ops/models.py`）
- JSON 原子存储与备份（`delta_ops/storage.py`）
- Qt 界面（PySide6 + Fluent Widgets，见 `delta_ops/qtui/`）、日志、离线自检

正式版**复用这些核心能力**，在它们之上增加：OCR、原子脚本、官方启动器适配、账号队列、日志与游戏内悬浮窗、诊断包。UI 统一为 Qt（PySide6 + Fluent Widgets），见 `delta_ops/qtui/`；Tkinter 旧界面已在 v2.0 移除。**核心层不依赖 UI**。

理由：

- 避免一次性重写带来的回归风险。
- 现有视觉/输入链路已有自检，可先验证。
- 先把“脚本化 + 稳定性”做出来，再投入 UI 美化，符合小步推进。

### 1.2 运行环境

- Windows 10/11 64 位。
- Python 3.12+（开发机可用 3.14；发布包用 PyInstaller）。
- 管理员权限运行（游戏/启动器输入需要）。
- 无边框窗口，16:9；第一版支持 1920×1080、2560×1440。
- 游戏分辨率与 Windows 缩放组合：1080p/100%、1080p/125%、1440p/100%、1440p/125%。

### 1.3 依赖策略

现有：`numpy`、`opencv-python`、`Pillow`、`mss`。

计划按阶段增加，不提前堆依赖：

| 阶段 | 依赖 | 用途 |
| --- | --- | --- |
| Phase 1 | `PyYAML` | 场景脚本解析 |
| Phase 1 | `pytest`（开发） | 单元测试 |
| Phase 2 | `rapidocr-onnxruntime` | 中文 OCR（离线模型） |
| Phase 3 | `pywin32` | Windows 窗口/进程 API 补充 |
| Phase 6 | `pyinstaller` | 打包 |

不在核心引入 Selenium、Playwright、浏览器自动化；不引入驱动级输入库。

## 2. 分层

```text
┌─────────────────────────────────────────────┐
│ UI 层（Qt / PySide6 + Fluent Widgets）                 │
│ 仪表盘 / 账号 / 状态表 / 日志 / 诊断         │
└──────────────────────┬──────────────────────┘
                       │ 事件 / 命令
┌──────────────────────▼──────────────────────┐
│ 应用层（Application）                        │
│ 编排器 Orchestrator / 调度器 Scheduler       │
│ 账号队列 / 阶段推进 / 暂停停止 / 熔断        │
└──────────────────────┬──────────────────────┘
                       │ 执行上下文
┌──────────────────────▼──────────────────────┐
│ 计划引擎（Plan Engine）                      │
│ 节点树 / 引用 / 预设 / 快照 / 运行记录       │
└──────────────────────┬──────────────────────┘
                       │ 执行脚本
┌──────────────────────▼──────────────────────┐
│ 场景引擎（Scenario Engine）                  │
│ 加载 YAML / 校验 / 执行步骤 / 条件 / 重试    │
└──────────────────────┬──────────────────────┘
                       │ 能力调用
┌──────────────────────▼──────────────────────┐
│ 能力层（Capabilities）                       │
│ 窗口 / 截图 / 模板 / OCR / 输入 / 启动器     │
│ 账号 / 启动器密码回填检测 / 存储 / 日志      │
└──────────────────────┬──────────────────────┘
                       │
┌──────────────────────▼──────────────────────┐
│ Windows 平台层                               │
│ Win32 API / SendInput / 进程 / 窗口          │
└─────────────────────────────────────────────┘
```

依赖规则：

- UI 只能调用应用层，不直接执行场景步骤。
- 计划引擎负责节点树/引用/快照，不直接操作键鼠。
- 场景引擎只能调用能力层，不直接操作 UI。
- 能力层不读全局配置；由应用层传入上下文。
- 方案 B 下任何层都不保存/输入密码；只检查启动器密码框是否已回填。

## 3. 目标目录

```text
delta_automation/
├─ main.py
├─ delta_ops/
│  ├─ core/                 # 配置、事件、日志、存储、数据模型
│  ├─ platform/             # Windows 窗口、截图、输入、进程
│  ├─ vision/               # 模板匹配、OCR、图像预处理
│  ├─ scenario/             # 原子脚本加载、schema、校验、执行器
│  ├─ plan/                 # 组合计划：节点树、引用、快照、运行记录
│  ├─ crafting/             # P4 四部门状态、计时、下一步（不执行输入）
│  ├─ flows/                # launcher / stronghold / craft 编排
│  ├─ scheduler/            # 到期计算、合并窗口、熔断
│  ├─ accounts/             # 账号 QQ、启用状态、计划绑定（不保存密码）
│  ├─ diagnostics/          # 诊断包、截图归档
│  └─ qtui/                  # Qt 界面（PySide6 + Fluent Widgets）
├─ scenarios/
│  ├─ scripts/              # 原子脚本（YAML）
│  ├─ plans/                # 组合计划（YAML）
│  ├─ presets/              # 参数预设
│  └─ local/                # 本机覆盖（gitignore）
├─ tests/                   # 单元/契约/回归
├─ docs/                    # 本目录
├─ dev_log/                 # 开发日志
├─ assets/                  # 图标、模板（不含游戏素材）
├─ data/                    # 本地运行数据（gitignore）
├─ logs/                    # 运行日志（gitignore）
└─ captures/                # 诊断截图（gitignore）
```

现有模块先保留，逐步迁移；不做一次性大重构。迁移一个模块，补一组测试，更新一次文档。

## 4. 场景脚本、组合计划与核心的边界

> 当前实现状态（v2.0）：运行时只执行 `scenarios/scripts/official_launcher/login.yaml`；
> 其余 `stronghold/*.yaml` 与 `plans/` 用于校验/dry-run/设计参考，不驱动正式流程。
> 正式流程由 `delta_ops/flows/desktop.py` + `delta_ops/runner.py` 编排。

**核心稳定**：窗口、截图、OCR、输入、调度、存储、日志、安全。

**脚本可变**：登录步骤、页面导航、部门点击、物品选择、等待时间、失败策略。

采用两层模型（借鉴 BetterGI 的任务/任务计划思想，不复制代码）：

```text
scripts/   原子脚本：登录、进特勤处、领取并续造一个部门、退出
plans/     组合计划：把原子脚本按顺序/分组/循环/条件组合
presets/   参数预设：超时、阈值、开关
```

核心提供：

- 脚本加载/校验/执行器；
- 计划节点树、引用解析、运行快照；
- 计划级重试/运行记录（设计层）；
- 手动队列触发账号流程。

脚本/计划是**数据**，不是任意 Python 代码：

- YAML + 白名单动作。
- 不允许 `exec`、`eval`、任意命令、任意文件/网络访问。
- 方案 B 下脚本没有密码动作；只输入 QQ，等待启动器回填。
- 复杂逻辑由计划层有限原语（`group`/`for_each`/`if`/`repeat`）提供。
- 后续如需 Python 插件，必须单独评审、签名/权限控制，不进入第一版。

### 4.1 BetterGI 概念映射

| BetterGI | 本项目 |
| --- | --- |
| 任务 | 原子脚本 `scenarios/scripts/*.yaml` |
| 任务计划/任务树 | 组合计划 `scenarios/plans/*.yaml` |
| 分组 | 计划节点 `group` |
| 引用 | 计划节点 `ref`，不复制内容 |
| 预设 | `scenarios/presets/` + 计划参数覆盖 |
| 运行快照 | 运行开始时冻结计划/脚本/参数版本 |
| 运行记录 | 每节点结果、耗时、失败截图 |
| 触发器 | `manual` / `schedule`（部门 due_at） |
| 运行账户 | 当前 `account` 上下文 |

### 4.2 运行快照

运行开始时冻结：

- 计划 id/version/解析后的节点树；
- 引用的脚本 id/version；
- 预设 + 账号变量；
- 模板路径/版本；
- 触发原因。

运行中编辑脚本/计划不影响本次；下次运行才生效。运行记录保存快照摘要，便于复现。

详见 [03-scenario-script-spec.md](03-scenario-script-spec.md)。

## 5. 应用层与状态机

### 5.1 账号级状态

```text
IDLE
  -> LAUNCHER_STARTING
  -> LOGIN_FORM
  -> LOGGING_IN
  -> GAME_STARTING
  -> GAME_LOADING
  -> DASHBOARD_NAVIGATING
  -> ACCOUNT_VERIFYING
  -> PROCESSING_DEPARTMENTS
  -> EXITING
  -> COOLDOWN
  -> IDLE
```

异常分支：`PAUSED`、`SKIPPED`、`FAILED`、`BLOCKED`。

### 5.2 部门级状态

```text
UNKNOWN
  -> IDLE
  -> CRAFTING
  -> COMPLETED
  -> COLLECTING
  -> STARTING
  -> CRAFTING
```

规则：

- `COMPLETED` 只在确认领取成功后转 `IDLE`。
- 制造按钮点击成功、倒计时读取成功后，才写入“下一次到期”。
- 读取不到倒计时：不猜测，标记 `UNKNOWN`，按异常策略处理。
- 同一部门同一轮不重复点击制造。

## 6. 账号队列（v2.0）

- 用户点击“开始运行脚本”后，`delta_ops/runner.py` 按首页表格拖动后的顺序处理所有启用账号。
- 每个账号：登录 → 空格关礼包弹窗 → 模式选择页点击“前往游玩”（烽火地带卡片）→ 正常大厅点击“进入特勤处”
  → 识别到四部门名称（进入特勤处）→ 四部门领取/续造 → 退出。
- 四部门内部仍使用 `due_at` 判断“是否到期”；未到期的部门记录“仍在制造”。
- 单账号失败记录原因并继续下一个；不自动无限重试。
- 暂停/结束通过 `delta_ops/run_control.py` 的协作式事件生效，所有等待/轮询都可 0.1 秒内中断。

## 7. 线程与事件

- UI 主线程：只做界面刷新，不执行截图/OCR/输入。
- 自动化工作线程：`delta_ops/qtui/worker.py` 中的 `RunnerWorker(QThread)`，串行执行账号队列。
- 日志：标准 `logging` → `delta_ops/logging_setup.py` 写文件，并通过 Qt 信号转发到日志页和悬浮窗。
- 暂停/停止：`RunControl`（`threading.Event`）；后台线程在每个动作边界检查。
- 退出：`closeEvent` 停止 worker 并最多等待 5 秒，随后释放截图句柄。

## 8. 数据与存储

- 配置：JSON/YAML；原子写入 + 备份；schema 校验。
- 运行状态：SQLite 或 JSON（Phase 1 定）；至少保存账号、部门、due_at、last_error、last_run。
- 账号：只保存显示名 + QQ 号 + 计划绑定；**不保存密码**。
- 密码：方案 B，由官方启动器自己保存/回填；程序只检查密码框是否已有内容。
- 日志：轮转；QQ 打码；不记录密码字段（程序也不接触密码）。
- 截图：按运行 ID 分目录；诊断包导出前提示脱敏。

## 9. 异常、重试与幂等

- 每步有超时；所有等待可取消。
- 重试只对“可重试错误”（窗口未出现、OCR 短暂失败、页面加载慢）；验证码/账号锁定/密码框未回填不重试。
- 方案 B 下登录失败最多重试 1 次/轮；仍失败则暂停，绝不尝试猜密码。
- 点击前确认目标窗口在前台；失焦则暂停。
- 制造/领取使用“状态确认”而不是“点击即成功”。
- 失败保存：步骤、截图、OCR 文本、窗口信息、账号代号；不保存密码。

## 10. 诊断与测试接口

- `--self-test`：离线检查配置/存储/模板匹配/截图/输入参数链路。
- `--diagnose`：只读模式，检查窗口、分辨率、OCR、模板、启动器页面；不发送输入。
- `--dry-run`：执行场景但所有输入变为日志。
- 诊断包：`diagnostics/<run_id>/report.json` + 截图 + 日志摘要。
- 截图回归：`tests/fixtures/` 放脱敏截图；不提交账号信息。

## 11. 与现有代码的迁移

| 现有 | 目标 | 方式 |
| --- | --- | --- |
| `vision.py` | `vision/` | 先包一层，补测试 |
| `controller.py` | `platform/input.py` | 保留 API，增加前台校验/取消 |
| `windows.py` | `platform/windows.py` | 保留 |
| `models.py` | 账号 + 设置模型 | 增加 QQ（不存密码）、全局物品 |
| `engine.py`（已删除） | `runner.py` + `run_control.py` | Qt 内后台线程执行账号队列 |
| `qtui/` | `qtui/` | Qt 界面包（app / theme / dialogs / pages / overlay / worker） |

## 12. 非目标

- 不做驱动级输入、反截图、反检测。
- 不读取游戏内存、不注入、不修改游戏文件。
- 不自动处理手机验证码/扫码。
- 不并行多开。
- 不把业务逻辑写进 UI 事件回调。

## 13. 待确认

- 方案 B 前置验证：官方启动器能否为每个 QQ 分别回填密码（见 06）。
- 启动器退出→回登录页的具体操作。
- 制造页真实布局与 OCR 区域。
- 计划层第一版是否需要 `if/repeat`，还是先线性 + `for_each`。
- 协议代勾选已获授权；仍需确认协议版本变化时暂停的行为。
