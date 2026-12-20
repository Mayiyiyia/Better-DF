<p align="center">
  <img src="assets/app_icon.png" alt="BetterDF" width="128">
</p>

<h1 align="center">BetterDF · 特勤处制造助手</h1>

<p align="center">《三角洲行动》四部门制造自动化 · 模板匹配 + OCR · 多账号串行 · AutoMAS 接入</p>

> 当前版本：**v1.1.0**。内部名称与数据目录为 `BetterDF`，保持不变。

《三角洲行动》桌面自动化工具：用**计算机视觉**（模板匹配 + OCR）识别游戏界面，再用**常规键鼠输入**完成登录、进入游戏、领取/续造四部门物品、切换账号。界面使用 PySide6 + qfluentwidgets，实现 Fluent Design 设计语言，浅色/深色主题可切换。

> 仅用于学习与个人自动化测试。请只在你有权限、且游戏规则允许的范围内使用。本项目不读取或修改游戏内存、不注入进程、不绕过反作弊，也不提供任何规避检测能力。账号风险由使用者自行承担。

![总览](docs/ui_qt.png)

## 下载

普通用户：到本仓库右侧 **Releases（发行版）** 下载最新便携包 zip，解压后运行文件夹内的 `BetterDF.exe`（须连同 `_internal`、`assets`、`scenarios` 一起保留，不要只复制 exe）。首次运行会请求管理员权限（自动化点击需要）。

开发者：克隆本仓库后按下方「安装」装依赖，源码运行。

## 功能

| 页面 | 内容 |
| --- | --- |
| 总览 | 四部门制造（物品设置对所有账号生效）、四张制造台卡片、账号与任务、多账号新增/编辑/删除/批量导入、按住账号行上下拖动排序（顺序即运行顺序）、每行启用/停用、开始运行 / 暂停 / 结束运行 |
| 流程编辑 | 任务流程真实生效：勾选/排序五步（登录、进入游戏、进入特勤处、四部门制造、退出游戏），保存后下一次运行立即按新顺序执行；另有“高级：登录脚本”YAML 编辑与只读画面识别 |
| 运行日志 | 实时日志（人话化、去重、级别标色，全部显示）、清空、自动滚动；“在游戏内显示日志”开关 |
| 通知 | 任务开始/结束/账号失败时推送完成报告：Windows 通知、Webhook、飞书、OneBot（QQ），默认关闭；每渠道一张可折叠卡片 |
| 设置 | 游戏路径（自动查找/手动选择，改动实时保存）、版本号；浅色/深色在左侧栏底部切换 |

运行日志页与游戏内左下角悬浮窗：

![运行日志](docs/ui_qt_log.png)

设置页：

![设置](docs/ui_qt_settings.png)

## 工作流程

概要：

```text
按总览顺序取可运行账号（跳过顶部停用，遇停用结束整个任务）
→ 识别启动器当前页面（登录提示 > 密码登录页 > 首页，多窗口扫完再定优先级）
→ 输入 QQ（键盘逐字输入，移开鼠标后 OCR 校验数字，失败重试 2 次仍失败跳下一个账号；密码由启动器回填，等 5 秒没回填跳下一个账号；出现验证码关启动器跳下一个账号）
→ 校验 QQ 已填对且密码框已有内容 → 只点击一次登录并等待状态转移
→ 处理“阅读并同意”/观察期弹窗 → 点击开始游戏（检测到游戏更新则报告并结束任务，不自动更新）→ 等待游戏窗口
→ 游戏内关礼包/观察期弹窗 → 模式页悬停“烽火地带”点“前往游玩”，
  或主页面点顶部导航“特勤处”（副页面才按 Tab 回主页面）
→ 识别到四部门总览 → 领取 / 一键补齐 / 生产（复查仍空闲的部门补造一次）
→ 退出游戏（结束进程并验证窗口消失，启动器保留）→ 下一个账号切号循环
```

- 账号串行处理，避免多个窗口争抢键鼠；运行中不能调整顺序。
- 同一时间只运行一个队列；可暂停/结束，暂停停在当前动作结束后的安全点；F11 暂停/继续，F12 结束。
- 程序**不保存、不输入、不读取密码**；只输入 QQ，密码由官方启动器自动回填，点击登录前校验 QQ 已填对且密码框非空（只判有无）。
- 全部点击/按键有次数上限与画面转移验证，超限停报并截图，不反复傻点。例外：切号点头像无 OCR/模板定位，按配置比例点击，失败回退完整重启（日志会警告）。

## 安装

环境：Windows 10 / 11、Python 3.12（不要用 3.15，PyYAML/onnxruntime 没有对应轮子）。

一键安装（推荐）：

```bat
setup_env.bat
```

或手动安装：

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-ui-qt.txt -r requirements-ocr.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
```

打包版：解压后运行文件夹内的 `BetterDF.exe`（须连同 `_internal`、`assets`、`scenarios` 一起保留，不要只复制 exe）。

## 使用

双击 `run.bat`（自动请求管理员权限，自动化点击需要），或在管理员终端运行：

```bat
.venv\Scripts\python.exe main.py
```

首次使用：

1. 打开 **设置**：游戏路径为空或失效时会自动查找官方启动器（运行进程→注册表→快捷方式→常见目录），也可点“自动查找”或手动选择 exe。
2. 先在官方启动器里逐个登录账号并保存密码（程序靠启动器回填密码）。
3. 在 **总览 → 账号与任务** 中新增账号（只填 QQ，不保存密码），按住账号行上下拖动调整运行顺序。
4. 点击四张制造台卡片里的 **选择物品**，选中游戏里显示的物品名称（对所有账号生效）。**可以留空**：留空时自动选择已解锁列表的第一个物品（顶置）制造。注意：指定了物品但物品库里没有、或列表中找不到时，该部门会跳过并记录失败，**不会**自动改选顶置物品；部门未解锁同样跳过。
5. 点击 **开始运行脚本**。模板缺失会在启动自检日志中列明并自动回退 OCR。

### 游戏内日志

在 **运行日志** 页打开“在游戏内显示日志”。运行后日志显示在游戏窗口左下角，固定尺寸 520×280、长行换行、始终滚到最新、鼠标穿透；遮罩已排除出屏幕捕获，截图识别不会拍到它，也不会因截图隐藏而冻结。AutoMAS 无界面模式不显示遮罩。

日志为结构化格式（时间含毫秒、级别、模块），文件日志最详细（含模板得分/OCR 等 DEBUG 细节），日志页只显示 INFO 及以上并做人话化/去重/标色（DEBUG 只进文件），遮罩只显示流程级日志；QQ 号自动打码，密码相关信息不进日志；失败截图中的 QQ/密码区域涂黑。

### 任务通知（可选，默认关闭）

在 **通知** 页打开总开关，再启用需要的渠道；改动实时保存，没有保存按钮。总开关和每个渠道都是一张可折叠卡片：折叠时只有一行（名称、一句说明和开关），点卡片标题或「展开」打开填写，左侧是说明、右侧是输入框；已启用的渠道默认展开。每个渠道都有「发送测试通知」按钮（不受总开关影响，用当前填写内容直接发送）。报告包含每个账号成功/失败、用时、下次处理时间与四部门领取/续造明细；QQ 号打码，不带截图，不含密码。

- **Windows 通知**：只需打开开关，本机右下角弹窗。游戏运行时弹窗可能与游戏画面重叠；AutoMAS 无界面模式自动跳过此渠道。
- **Webhook**：填你自己服务的接收地址，程序 POST JSON（`send_to` / `event` / `result` / `timestamp` / `title` / `message` / `data`）；`send_to` 可选，透传给你的服务区分接收者。
- **飞书**：在飞书群添加「自定义机器人」，把 Webhook 地址（`https://open.feishu.cn/open-apis/bot/v2/hook/…`）粘贴进来即可，不需要 AppId。机器人开启签名校验就填签名密钥，开启关键词校验就填关键词（会自动带进消息）。
- **OneBot（QQ）**：需要自己运行 OneBot 实现（如 NapCat / Lagrange）的 HTTP 服务，填服务地址（自动补 `/send_msg`）和接收 QQ 号（私聊）或群号（群聊）；服务设置了 Token 就填 Token。

时机可分别控制：任务开始、任务结束（默认开）、账号失败立即通知。如果 AutoMAS 已有推送，可保持关闭避免重复通知。飞书签名密钥、OneBot Token 等明文保存在本机 `data/config.json`，请勿把配置文件发给别人；它们不会出现在日志和通知正文里。

### AutoMAS 接入

无界面运行一次账号队列（供 AUTO-MAS 等外部调度器调用）：

```bat
BetterDF.exe --run-once
BetterDF.exe --run-once --account <账号名称或QQ>
```

- 须以管理员身份启动调度器或 BetterDF；数据目录里先配好账号与启动器路径。
- 日志标记：`[BetterDF] RUN_START … count=<可运行数>`、每 60 秒 `HEARTBEAT`、`ACCOUNT_OK/ACCOUNT_FAIL`、结束前逐账号明细 `ACCOUNT_RESULT <账号名> 成功√/失败×（原因）`、结束 `RUN_DONE ok=<成功> fail=<失败> total=<总数> stopped=yes/no`、配置失败 `RUN_FAIL <原因>`；AutoMAS 通用脚本开启「推送日志采集」并加一条 split 规则（match 与 head 都填 `ACCOUNT_RESULT`、勾选包含头部）后，逐账号明细会进入 AutoMAS 任务报告；按日日志 `logs/YYYY-MM-DD.log`，时间戳前 19 字符可解析。
- 退出码：0=全部成功，1=有失败/被停止，2=配置或权限错误。
- 登录只尝试一次，整轮重试由 AutoMAS 外层决定。
- General 配置与许可证说明见 [docs/11-automas-integration.md](docs/11-automas-integration.md)。

## 技术实现

| 能力 | 实现 |
| --- | --- |
| 模板匹配 | OpenCV `matchTemplate`，识别对象登记在 `delta_ops/template_registry.py`（ROI/阈值/回退），启动自检列缺失清单 |
| OCR 读文字 | RapidOCR + onnxruntime（`delta_ops/diagnostics/ocr.py`），区域裁剪+节流 |
| 状态校验 | 模板阈值 + OCR 文本状态 + 像素判定（黑屏、密码框非空、输入框多阈值检测 `delta_ops/login_vision.py`） |
| 动作守卫 | 次数预算+后置验证（`delta_ops/action_guard.py`），超限停报 |
| 模拟键鼠 | ctypes 调用 Windows `SendInput`（`delta_ops/controller.py`） |
| 界面 | PySide6 + qfluentwidgets，Fluent Design（`delta_ops/qtui/`，主题入口 `theme.py:apply_theme`） |
| 运行控制 | Qt 后台线程 + 协作式暂停/停止（`delta_ops/run_control.py`、`delta_ops/runner.py`） |
| 游戏内日志 | 无边框置顶、鼠标穿透、固定尺寸悬浮窗，排除出屏幕捕获 |
| 任务通知 | 纯标准库 urllib 扇出四渠道，总等待上限 12 秒，单渠道失败不影响任务与退出码（`delta_ops/notifications.py`） |
| 启动自检 | 物品库缺失登录前快速失败（`delta_ops/preflight.py`） |

制造流程的区域/物品数据来自 DeltaForceSS（GPL-3.0）并做了改造，来源说明见 `delta_ops/crafting/delta_flow.py` 文件头。

## 模板采集

识别模板随仓库与便携包一起提供（`assets/templates/`，含登录、开始游戏、一键补齐、生产等按钮图），克隆或解压即可直接使用。识别对象与阈值/回退的完整清单见 `delta_ops/template_registry.py`；模板缺失或未命中时自动回退 OCR，启动自检会在日志中列明缺失项。

- 只截按钮/图标本体，避开动态背景和倒计时。
- 不同分辨率/UI 缩放请分别采集。
- 可用 `diagnose.bat` 或 `main.py --diagnose --zip` 采集诊断截图，再裁剪成模板。

## 目录结构

```text
Better-DF/
├─ main.py                     # 入口（GUI / --run-once / --self-test / --diagnose）
├─ run.bat                     # 自提权启动
├─ setup_env.bat               # 一键安装依赖
├─ self_test.bat / diagnose.bat
├─ delta_ops/
│  ├─ qtui/                    # Qt 界面（app/theme/dialogs/pages/overlay/worker）
│  ├─ flows/desktop.py         # 登录分支 → 进游戏导航 → 特勤处 → 四部门 → 退出
│  ├─ runner.py                # 账号队列与通知触发
│  ├─ headless.py              # AutoMAS 无界面协议
│  ├─ state_machine.py         # 启动器状态机（登录闭环）
│  ├─ login_vision.py          # 输入框检测/截图遮挡/错误横幅（共享）
│  ├─ preflight.py             # 启动自检（物品库）
│  ├─ notifications.py         # 任务通知（Windows/Webhook/飞书/OneBot）
│  ├─ crafting/                # 四部门编排、制造流程、状态持久化、物品队列
│  ├─ scenario/                # 登录脚本执行器、计划校验与演练
│  ├─ template_registry.py     # 模板注册表与自检
│  ├─ action_guard.py          # 动作预算与帧龄守卫
│  ├─ vision.py / windows.py / controller.py
│  ├─ diagnostics/             # 只读诊断与 OCR
│  └─ storage.py / models.py / logging_setup.py
├─ scenarios/                  # 登录脚本（scripts/）、组合计划与预设（演练/校验）
├─ assets/templates/           # 识别模板（随仓库/便携包提供）
├─ assets/regions/             # 归一化区域配置
├─ assets/data/                # 物品库 delta_items.yaml（打包必带，勿删）
├─ scripts/                    # 打包、场景校验、离线分析等
├─ tests/                      # unittest
└─ docs/                       # 设计文档
```

## 开发与测试

```bat
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe scripts\validate_scenarios.py
.venv\Scripts\python.exe main.py --self-test
```

- 离线自检不发送真实输入，检查配置读写、模板匹配、截图后端、键鼠链路与窗口枚举。
- `python scripts/run_accounts.py` 只打印启用账号（QQ 打码），不执行；加 `--execute` 才真实运行（需管理员）。
- 打包 EXE 的唯一入口：`.venv\Scripts\python.exe scripts\build_exe.py`（相对路径生成 PyInstaller 命令，仓库里不再保留写死本机路径的 `BetterDF.spec`；打包后自动校验 `assets/data/delta_items.yaml` 已进入产物，缺失报错；复制产物时只排除顶层运行目录 `data/logs/captures/diagnostics`，禁止按裸目录名排除——会误删 `assets\data` 物品库）。

## 常见问题

**点击没反应 / 被拦截**
请以管理员身份运行 `run.bat`；普通权限会被 Windows UIPI 拦截。

**截图是黑屏**
优先使用“无边框窗口”；独占全屏可能无法被常规截图捕获。HDR、分辨率或 UI 缩放变化后请重新采集模板。

**登录校验失败 / 密码框为空**
程序只输入 QQ，密码靠启动器回填：先手动在官方启动器登录每个账号并保存密码。启动器提示登录失败/异常错误码时会立即停报，请手动处理该账号后整轮重跑。

**识别不到模式选择页 / 顶部特勤处**
确认游戏已回到正常菜单页；OCR 依赖见 `requirements-ocr.txt`。程序只按 OCR 文字/相邻锚点点击，不盲点固定坐标；失败会保存截图到 `captures/`。

**账号数据在哪里**
`data/config.json`，本地明文保存账号名/QQ/设置（被 `.gitignore` 忽略）；开启通知后，飞书签名密钥、OneBot Token 等也明文存在同一文件，请勿外发。程序不保存密码。

## 隐私与安全

- 运行时数据（账号、日志、截图、制造状态）全部保存在本机。
- 通知默认关闭，此时无任何网络请求；开启后，仅在任务开始/结束/账号失败时向你自己填写的地址发送文字报告（账号名、打码 QQ、部门明细），不带截图、不含密码；Windows 通知只在本机弹窗。
- 不保存、不读取、不输入密码；密码框只判有无，相关数值不进日志。
- QQ 在日志、通知、命令行打印中打码；失败/诊断截图无条件涂黑 QQ/密码区域。
- 输入前校验目标窗口在前台，避免误点到其它窗口。
- 日志文件：`logs/betterdf.log`（3 MB 轮转，保留 4 份；结构化格式，前 19 字符为标准时间戳，兼容 AUTO-MAS 日志监控）。

## 许可证

GPL-3.0，见 [LICENSE](LICENSE)。制造区域/物品数据来源 DeltaForceSS（GPL-3.0），见 `delta_ops/crafting/delta_flow.py` 文件头说明。
