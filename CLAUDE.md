# BetterDF · 特勤处制造助手

《三角洲行动》(Delta Force) 游戏自动化工具：用计算机视觉（模板匹配 + OCR）识别界面，用常规键鼠输入执行任务。流程：自动打开官方启动器 → 登录 → 进入游戏（空格关礼包弹窗 → 模式选择页悬停“烽火地带”并点“前往游玩”）→ 主页面点击**顶部导航的“特勤处”** → 待四部门名称出现即进入制造总览 → 领取/一键补齐/生产 → 退出 → 按列表顺序下一个账号；下一个停用/没有下一个则整个任务结束。UI 使用 PySide6 + qfluentwidgets，实现 Fluent Design 设计语言。

## 代码地图（要点）

- 入口：`main.py`（`run.bat` 自动提权后用 pythonw 无控制台启动）
- Qt 界面：`delta_ops/qtui/`（`app` / `worker` / `overlay` / `theme` / `dialogs` / `pages/`{overview, flow_editor, logs, notifications, settings}）
- 核心：`delta_ops/`（`models`、`runner`、`run_control`、`notifications`、`login_vision`、`preflight`、`template_registry`、`action_guard`、`crafting/`、`scenario/`、`flows/`、`queue_control`、`storage`、`vision`、`windows`、`controller` 等）
- 登录视觉共享层：`delta_ops/login_vision.py`（输入框多阈值检测、失败截图无条件遮挡、登录错误横幅识别，executor 与 state_machine 共用）；启动自检：`delta_ops/preflight.py`（物品库缺失登录前快速失败）；任务通知：`delta_ops/notifications.py`（四渠道扇出，见下）
- 制造旧动作层 `crafting/actions.py` 已退役删除（2026-12-20 阶段 4）：实际制造只走 `crafting/delta_flow.py` + `crafting/cycle.py`，不要恢复 ActionPlan/CraftActionRunner
- OCR/模板层：`delta_ops/ocr_rules.py`（文字规则）；`delta_ops/page_detector.py`（当前页面优先、区域 OCR、命中即停）。页面判断模板优先：`stronghold/departments/tech.png`（总览）、`mode/play.png`（模式页）、`stronghold/stronghold_marker.png`（主页面）、`stronghold/start_game.png`（副页面）；按钮模板可选 `craft/supply.png`、`craft/produce.png`，缺失自动回退 OCR。
- 制造流程：`delta_ops/crafting/delta_flow.py`（总览状态、列表找物品、一键补齐、生产、领取）；`crafting/queue.py` 单物品选择；`crafting/cycle.py` 每轮四部门编排
- 截图/无界面：`delta_ops/window_capture.py`（PrintWindow 优先）、`delta_ops/headless.py`（AUTO-MAS `--run-once` 协议）
- 区域/物品数据：`assets/regions/delta_ss.yaml`（16:9 制造页）、`assets/regions/stronghold.yaml`（登录/进游戏/大厅）、`assets/data/delta_items.yaml`（229 个物品）
- 场景脚本：`scenarios/scripts/`、`scenarios/plans/`、`scenarios/presets/`
- 模板：`assets/templates/`（游戏 UI 截图，版权敏感，默认不入 git；登录按钮用 OCR 兜底）
- 旧 Tk 界面已在 v2.0 删除，不再保留 archive/

## 标准文档索引（docs/）

| 文档 | 内容 |
| --- | --- |
| [01-product-requirements.md](docs/01-product-requirements.md) | 产品目标、范围、功能需求、用户偏好、验收标准 |
| [02-technical-architecture.md](docs/02-technical-architecture.md) | 技术栈、分层、模块、线程、数据流 |
| [03-scenario-script-spec.md](docs/03-scenario-script-spec.md) | 原子脚本 + 组合计划规范 |
| [06-security-and-privacy.md](docs/06-security-and-privacy.md) | 密码方案 B、日志、截图、开源安全 |
| [07-decisions.md](docs/07-decisions.md) | 架构决策记录（ADR） |
| [08-runbook.md](docs/08-runbook.md) | 开发、运行、自检、发布、排障 |
| [09-packaging-and-theme.md](docs/09-packaging-and-theme.md) | 主题、一键运行、EXE 打包、开源边界 |
| [11-automas-integration.md](docs/11-automas-integration.md) | 接入 AUTO-MAS：无界面运行、日志协议、General 配置、许可证 |
| [12-ingame-flow-spec.md](docs/12-ingame-flow-spec.md) | 游戏内流程：页面地图、主/副页面、领取、一键补齐、计时判定 |
| [README.md](docs/README.md) | 文档中心/地图 |

开发日志在 `dev_log/`。

## 游戏内流程要点（2026-11-22 视频校准）

- **模式选择页**：只认“前往游玩/全面战场/黑潮爆破/红鼠窝竞技场”；**“前往游玩”在左下角，不能排除左侧**；只有“烽火地带”要排除世界聊天区域。
- **主页面**（图一，顶部有 开始游戏/仓库/特战干员/部门/交易行/特勤处/改枪台）：按 OCR 找到的**顶部“特勤处”文字**点击；OCR 漏字时用“交易行/部门 → 改枪台”相邻文字推位置，不写死坐标。
- **副页面特勤处**（图二，底部“Tab 开始游戏”）：按一下 **Tab** 回主页面；主页面不要按 Tab，Tab 也会进副页面。
- **总览**：四部门 `技术中心/工作台/制药台/防具台`；`00:00:00` 先等 1 秒重读，仍为 0/空白才判待领取；非 0 计时不额外等待。
- **领取**：点物品卡/物品名文字 → 出现“获得奖励”等提示 → **统一按一次空格继续**，不要鼠标点“继续”。
- **空闲制造**：点部门卡片里的**“空闲中”/“+”**（部门标题只用于识别，不点标题）→ 选物品 → 右下“一键补齐” → 清单底部**纯数字总价**（排除材料名）→ 同位置变“生产” → Esc → 验证倒计时。
- **材料只走一键补齐**，不再打开交易行；每个部门只选一个物品。
- **F11** 暂停/继续，**F12** 结束；`delta_ops/hotkeys.py` 用独立 50ms 线程全局轮询，不依赖界面定时器。左下角日志悬浮窗常驻，暂停时显示徽章。
- **悬浮窗（1.1.0 改造）**：固定尺寸 520×280 逻辑像素，不随游戏窗口/内容变化，视觉风格不变；正文 QPlainTextEdit 任意位置换行、限 200 行丢旧保新、增量追加合批后滚到底，始终显示最新日志；只显示 INFO 及以上。截图防污染首选 WDA_EXCLUDEFROMCAPTURE 把遮罩排除出屏幕捕获（`windows.exclude_from_capture`，回读校验），截图前不再隐藏窗口——真隐藏/恢复曾导致进游戏后遮罩冻结在旧帧（2026-12-19 真机实测）；排除不可用才回退隐藏/恢复，恢复经 Qt 信号回 GUI 线程强制重绘+滚到底，位置定时器周期失效重绘区并修复 Qt/Win32 可见状态脱节。遮罩自检计数（收到/已渲染行数）任务结束写一条 DEBUG。纯逻辑在 `delta_ops/overlay_buffer.py`。
- **账号队列**：先跳过顶部停用账号，从第一个启用账号开始；之后按顺序跑，遇到停用或没有下一个 → 整个任务结束。
- **中途开始**：先识别启动器/游戏当前页面；密码登录页优先输入**当前账号 QQ**，首页直接开始游戏，登录提示直接处理；只有启动器不存在且游戏未运行才完整启动；游戏已运行且启动器不在登录页时跳过登录。
- **切换账号**：游戏退出后启动器停在密码登录窗口时输入**当前账号 QQ**；如果启动器在首页切号，先点右上角账号头像→退出登录→密码登录页；头像/退出失败才回退完整重启。
- **观察期弹窗**：进入游戏后、模式选择页前若出现 G.T.I. 账号观察期提示，OCR 同时命中“观察期”和“确定”时才点“确定”（不要按空格），点完继续识别模式页；启动器侧也有同样的兜底。
- **账号 UI**：按住账号行上下拖动排序，表格顺序就是运行顺序（从上到下，运行中禁止拖动）；启用/停用用表格里的滑动开关；编辑账号不再重复“加入自动队列”复选框。
- `delta_ss.yaml` 按 16:9（1920×1080，参考 1280×720/1918×1078 视频）校准，不要改回旧 1918×1028 的值。
- **识别节奏**：模板优先（页面判断约 20ms），模板失败才 OCR；OCR 时当前页面优先、区域裁剪；点完立即快速检查，未出现再逐渐放慢。制造总览只 OCR 左侧，按钮/弹窗/领取提示按区域 OCR；模板缺失/未命中必须回退 OCR，不能因缺模板卡住。
- **日志（1.1.0 改造）**：结构化格式 `YYYY-MM-DD HH:MM:SS,毫秒 | 级别 | [模块] 消息`（前 19 字符兼容 AutoMAS 时间戳解析）；文件 DEBUG 起全量、日志页 INFO 起、遮罩 INFO 精简三级；阶段标题、状态-动作-验证-耗时埋点，模板得分/阈值与 OCR 结果进 DEBUG；QQ 打码、密码相关数值不进日志，普通日志不带 `[BetterDF] RUN_*` 协议标记。暂停状态每 150ms 同步；启动时恢复最近 100 行；日志页显示层清洗（delta_ops/log_display.py：英文阶段名/wait/AutoMAS标记人话化、DEBUG不进界面、连续重复合并计数、级别中文标色、全部显示无筛选，文件格式与标记不变）+换行+限行+合批滚到底；失败写截图路径。
- **登录闭环（1.1.0 改造）**：方案 B 不变（只输入 QQ、密码启动器回填）；状态机点登录前复核 QQ 已填对且密码框非空（只判有无），未填好禁止点击；consent 页回登录页先补填再校验，不能裸点；确认后只点一次（“登录中”不可点），等待转移到登录提示/首页/游戏，超时停报并截图（QQ/密码区域无条件遮挡，检测 0 候选也涂黑），绝不连点；QQ 输入 OCR 校验前先移开鼠标防指针遮挡数字；不轮换输入法，校验失败重试共 2 次仍失败该账号失败跳下一个；密码回填等 5 秒，没回填日志写“密码没有回填成功”、该账号失败跳下一个。运行器登录只尝试一次，整轮重试交 AutoMAS 外层。AutoMAS 无界面模式不显示遮罩，启动即写 RUN_START（count=真实可运行队列数）并 flush。
- **任务通知（阶段 2，2026-12-20）**：侧边栏「通知」页（FluentIcon.RINGER，折叠卡片：总开关卡在最上、四渠道各一张，折叠时一行图标+名称+一句说明+开关+展开按钮，已启用默认展开，展开区只有左标题一句小说明+右短输入框 260px（无大段说明），卡片/行间距 14px，测试按钮在展开区右下；通知页与设置页无保存按钮，改动实时保存（600ms 防抖写盘，失败记日志））；`delta_ops/notifications.py` 纯标准库 urllib（不引 requests、不带截图）。配置 `settings.notifications`：总开关默认关、时机三布尔（开始默认关/结束默认开/账号失败即时默认关）、内容两开关（账号明细/部门明细）、四渠道各自开关与字段，旧 config 无键取默认。渠道：Windows 通知（GUI 托盘 `QSystemTrayIcon.showMessage`，headless 跳过记日志，可能与游戏画面重叠）、Webhook POST JSON（send_to/event/result/timestamp/title/message/data）、飞书自定义机器人（交互卡片按结果变色、可选签名 HMAC 与关键词、无 AppId）、OneBot（补 `/send_msg`，私聊/群聊，Bearer Token 可选）。报告埋点：`CraftResult.action/item/error`、`CraftCycle.department_reports`、`DesktopFlow.cycle` 返回 `CycleOutcome`（下次处理+部门明细）、runner 每账号 `AccountReport`（状态/阶段/用时/下次处理/部门明细，验证码/停止/未运行正确落状态）。触发：runner 注入 notifier，开始异步、结束同步恰好一次（所有返回/异常路径），账号失败即时异步；GUI worker 与 headless 都构造注入，headless 结束通知在 RUN_DONE 前、心跳仍跑；headless 前置校验失败（管理员/账号不存在/未设路径/无启用/物品库）在进 runner 前返回、不发通知（AutoMAS 自身推送），runner 内未设启动器/物品库/无可运行账号发结束通知。四渠道 ThreadPool 扇出总等待上限 12 秒，单渠道失败只记日志、不影响任务与退出码；正文脱敏（QQ 打码、密钥/URL 抹除）后截断 3500 字。密钥明文存本机 `data/config.json`，永不进日志/通知正文；AutoMAS 已有推送时可保持关闭避免重复。测试按钮不受总开关影响、后台发送、InfoBar 显示结果。
- **AutoMAS 接入修复（2026-12-20）**：① 打包 robocopy 只按全路径排除顶层 `data/logs/captures/diagnostics`，禁止裸目录名 `/XD data`（任意层级匹配曾删掉 `assets/data/delta_items.yaml`）；`build_exe.py`/`build_test2.bat` 打包后校验物品库存在，缺失报错；启动自检（`delta_ops/preflight.py`，headless/runner/`--self-test`）缺物品库在登录前快速失败。② 输入框检测共享 `delta_ops/login_vision.py`（executor 与 state_machine 共用），多阈值 170→160→150 回退 + 4 秒轮询重试，防动态亮背景（面板灰度 153-162、输入框 ~196）冲掉旧阈值 150。③ 状态机识别登录失败/异常错误码横幅立即停报（`LoginRejectedError`），不连点、不等 45 秒。④ 失败/诊断截图无条件遮挡 QQ+密码相对区域。⑤ 报告逐账号明细（2026-12-20）：headless 在 RUN_DONE 前逐行写 `[BetterDF] ACCOUNT_RESULT <账号名> 成功√/失败×（原因）`（runner.account_results()，账号名不含完整 QQ，普通日志协议标记保护含 ACCOUNT_RESULT，日志页人话化剥标记）；AutoMAS 通用脚本需开启推送日志采集 PushLogEnabled 并配 split 规则 match/head=ACCOUNT_RESULT、headInclude=true，明细才进任务报告（原生适配器如 BetterGI/ZZZ 一条龙有专属节点解析，通用脚本靠此规则）；不配不影响 RUN_DONE/RUN_FAIL 判定与退出码。
- **启动器更新（2026-12-20 用户决定）**：首页检测到“更新游戏/立即更新/下载更新/更新中”只日志报告“游戏需要更新”并结束整轮任务，不点更新按钮（`GameUpdateRequired`，通知写明需手动更新）。
- **动作预算（1.1.0 第二阶段）**：全部点击/按键都有次数上限与后置验证（`delta_ops/action_guard.py`）：礼包/领取空格≤3、前往游玩≤3、顶部特勤处≤3、副页面 Tab≤2、观察期确定≤2、开始游戏≤3（60 秒无窗口停报）、价格变动确认≤2；超限停报并截图，不无限傻点。退出只 taskkill 并验证游戏窗口消失（重试一次），不再点击界面退出。安全验证弹窗（扫码/限制）检测到即跳过该部门，不继续购买/生产；登录验证码检测到关启动器、该账号失败、继续下一个账号，不停整轮等人工。领取无奖励提示且已在总览时不盲按空格。
- **模板注册表（1.1.0 第二阶段）**：全部模板点登记在 `delta_ops/template_registry.py`（ROI/阈值/用途/回退）；启动与 `--self-test` 列出缺失清单并警告，不再静默回退 OCR。`craft/supply.png`、`craft/produce.png` 已于 2026-12-20 由用户 1920×1080 截图裁文字紧框补齐（自匹配 1.000、交叉 0.43/0.49，阈值 0.78），清单页不做模板（总价数字每次变，靠 OCR 纯数字按钮判定）。点击前帧龄检查（>0.5s 重新识别）、坐标钳制、定周期轮询（wait_round_time）、暂停顺延超时预算。
- **点击一律优先 OCR 文字/相邻锚点**；找不到文字就等待、重试、保存截图，不盲点固定坐标。固定比例区域只允许用于读取状态/列表，不用于盲点。

## 工作约定（用户偏好）

- 用户不是程序员，尽量给图形界面，不要让用户写 YAML/代码/命令行。
- UI 风格为 Fluent Design（qfluentwidgets）：左侧图标+文字侧栏（总览/流程编辑/运行日志/通知/设置全部在上方），右侧卡片/表格，深色为主；浅色/深色切换在侧栏底部。文档与代码注释中用 Fluent Design/qfluentwidgets 本名，不借用其他项目名表述风格（来源/许可证说明除外，如 DeltaForceSS）。
- 总览页不显示“总览”大标题；“四部门制造”和“账号与任务”用 26px 大标题；“制造物品（对所有账号生效）”是“四部门制造”右侧的 13px 说明。
- 深浅色唯一入口 `delta_ops/qtui/theme.py:apply_theme`（`setTheme` + `styleHints().setColorScheme` + 延迟刷新 Mica）；页面/滚动区透明，设置页用 `ScrollArea.enableTransparentBackground()`；自定义样式用 `setCustomStyleSheet(light, dark)`；标题栏在 `resizeEvent` 里 `move(0,0)` 铺满、左边距 14。
- 窗口标题/对外名称：`Better · 三角洲自动特勤处 · v1.1.0`（v1.1.0 正式版）；内部 `APP_NAME=BetterDF` 保持不变（数据目录兼容），不要改回 Delta Ops。
- 设置页只保留：游戏路径（`delta_ops/launcher_finder.py` 自动查找：运行中启动器进程→注册表卸载信息→桌面/开始菜单快捷方式→常见安装目录，只认 `delta_force_launcher.exe` 且验证文件存在；设置页路径为空/失效时自动找并实时保存，另有“自动查找”按钮；总览开始与 headless 路径失效时同样兜底自动找，找不到才报错手动选）、版本号；浅色/深色切换放侧栏底部；不要恢复自动模式/WeGame 等多余项。通知配置只放「通知」页，不要塞回设置页。

## 不要做

- 不要恢复模板库页面、不要恢复“任务方案”侧栏入口。
- 不要点“我已详细阅读并同意”勾选框；登录靠“登录提示”弹窗里的“阅读并同意”按钮。
- 不要保存/读取密码；密码由官方启动器回填（方案 B）。
- 不要把通知密钥/Token/Webhook 地址写进日志或通知正文；不要给通知带截图。
- 不要在没看日志/截图时反复猜坐标。
- 不要只分发 `BetterDF.exe`，要连同 `_internal` 目录一起分发。
- 不要改 UI 风格、不要引入第二套 UI。
- 不要用裸 `setStyleSheet` 覆盖 `TextEdit` 等 Fluent 控件的主题 QSS（用 `setCustomStyleSheet`）；不要给页面写死深色背景，也不要用固定近白色 `#DCE7F5` 作正文颜色。
- 不要在主页面按 Tab 或点屏幕下方“特勤处”（都会进副页面）；只点顶部“特勤处”。
- 不要恢复交易行买材料逻辑；材料不足只走“一键补齐 → 清单 → 生产”。
- 不要再给导航/按钮加固定坐标兜底；OCR 找不到就报截图，不要盲点。
- 不要把 `delta_ss.yaml` 的 16:9 区域改回旧 1918×1028 校准值。

## 常用命令

```bat
run.bat                                                          :: 启动 Qt 界面（无控制台）
.venv\Scripts\python.exe main.py --self-test                     :: 离线自检
.venv\Scripts\python.exe -m unittest discover -s tests -q        :: 单元测试
.venv\Scripts\python.exe scripts\validate_scenarios.py           :: 场景校验
.venv\Scripts\python.exe scripts\build_exe.py                    :: 打包 EXE（唯一入口，相对路径；仓库不保留写死本机路径的 BetterDF.spec，PyInstaller 生成的 spec 勿提交/勿改回绝对路径）
.venv\Scripts\python.exe main.py --diagnose --zip                :: 只读诊断
```

## 环境注意

- 环境已修复（2026-11-03）：`.venv` 用 Python 3.12.10 重建，依赖齐全（含 PyYAML、onnxruntime/OCR）。
- 重装环境：双击 `setup_env.bat`。本机直连 PyPI 较慢，pip 建议加国内镜像 `-i https://pypi.tuna.tsinghua.edu.cn/simple`。
- 不要用 Python 3.15（PyYAML 与 onnxruntime 没有对应轮子）。
- 自动化点击需管理员权限运行，否则被 Windows UIPI 拦截。
- 打包版首次确认后创建无触发器计划任务 `BetterDFNoUAC`（最高权限、当前用户可读/执行），之后双击不再弹 UAC；源码 `run.bat` 仍每次 UAC。相关实现：`delta_ops/elevation.py`。

## 打包风险（2026-12-20 阶段 4 整理）

- 唯一打包入口 `scripts/build_exe.py`（相对路径）；旧 `BetterDF.spec` 写死
  旧副本绝对路径已删除，PyInstaller 运行时生成的 spec 不要当配置维护。
- 复制产物只按全路径排除顶层 `data/logs/captures/diagnostics`，禁止裸
  目录名 `/XD data`（任意层级匹配会删 `assets/data/delta_items.yaml`）。
- 打包后必须校验 `dist/BetterDF/assets/data/delta_items.yaml` 存在；
  启动自检（preflight）是第二道防线，缺失登录前快速失败。
- 分发须连同 `_internal`、`assets`、`scenarios`，不要只发 exe；
  `data/`（用户配置）与 `dist/`（测试版产物来源）不要随手删除。
