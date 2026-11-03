# BetterDF 交接文档

最后更新：2026-11-03 12:20（Asia/Shanghai）

## 1. 项目位置

```text
C:\Users\Mayiy\Documents\deepseek-harness\default-workspace\delta_automation
```

虚拟环境（注意：原 Python 3.14 基础目录 `E:\DEV\Python` 已丢失，旧的外层 `.venv` 可能损坏）：

```text
C:\Users\Mayiy\Documents\deepseek-harness\default-workspace\.venv
```

项目内已创建 Python 3.15 的 `.venv`，但依赖不完整；VS Code 配置指向它。详见 `VSCODE_SETUP.md`。完整运行需要先修复 Python 3.14 并重装依赖。

软件名：**BetterDF · 特勤处制造助手**（游戏名是《三角洲行动》，软件名不要改回 Delta Ops。）

用户偏好：

- 用户不是程序员，要尽量给图形界面，不要要求写 YAML/代码。
- UI 风格保持 BetterGI / March7thAssistant 风格：左侧图标+文字侧栏，右侧卡片/表格，深色为主。
- 不需要模板库页面；模板文件仍用于识别。
- 账号功能放在总览首页，不单独开账号管理页面。
- 只需要一个“流程编辑”入口，不要再加“任务方案”页面。
- 不要点“我已详细阅读并同意”勾选框；直接点登录，触发“登录提示”弹窗，再点“阅读并同意”按钮。
- 用户会自己决定是否继续修自动登录；不要在没有日志/截图时反复猜。

## 2. 当前 UI

侧栏：

```text
总览
流程编辑
运行日志
设置
```

总览包含：

- 四个部门卡片：技术中心 / 工作台 / 制药台 / 防具台
- 每个部门现在是**手动输入物品名称**的文本框
- 输入后失焦/回车自动保存到配方
- 账号表、批量导入、新增、编辑、启停、删除
- 开始 / 暂停 / 结束
- 窗口初始 1120×720

流程编辑包含：

- 简单模式：步骤表格，不需要看 YAML
- 支持动作：启动程序、关闭程序、等待窗口、激活窗口、等待、输入文字、点击、图片点击/等待、OCR 点击/等待、按键、截图、写日志、等待密码回填
- 高级 YAML 标签页仍保留
- 保存前自动 `.bak` 备份，保存后校验全部场景；失败自动恢复

运行日志/设置：已迁移 Qt，设置包含主题、WeGame 路径、三角洲路径、自动模式参数。

截图：

- `docs/ui_qt.png`
- `docs/ui_qt_flow_editor.png`
- `docs/ui_qt_settings.png`
- `docs/ui_qt_log.png`

## 3. 关键代码地图

```text
delta_ops/qtui/                        Qt 主界面（app/theme/dialogs/pages）
delta_ops/models.py                    账号、任务、设置数据模型
delta_ops/state_machine.py             启动器/游戏状态机
delta_ops/flows/desktop.py             登录、进特勤处、制造、退出
delta_ops/crafting/actions.py          OCR 找物品、领取、开始制造
delta_ops/crafting/cycle.py            四部门循环
scripts/run_accounts.py                五账号队列（含 --daemon）
scripts/build_exe.py                   PyInstaller 打包
scenarios/scripts/official_launcher/login.yaml  登录场景（已不点勾选框）
assets/templates/login_consent_button.png        “阅读并同意”按钮模板
assets/templates/login_start_game_button.png     “开始游戏”按钮模板
assets/templates/stronghold/                    进特勤处/四部门模板
```

## 4. 已实现的功能

### 账号

- 批量导入 QQ
- 新增/编辑/启停/删除
- 总览表显示全部账号（含停用），停用行状态显示“停用”
- 只保存 QQ；不保存/不输入密码
- 源版和 EXE 共用 `delta_automation\data`

### 制造物品

- 首页四部门手动输入游戏内物品名称
- 保存到 `CraftState.plan.specs[department].item`
- `CraftActionRunner.start_department(..., item=...)` 在部门详情页 OCR 查找这段文字并点击
- 找不到时回退默认图纸，并在计划文本中记录
- 还没实现“物品列表滚动查找”和名称别名映射

### 启动器/进入特勤处

- `LauncherStateMachine` 识别：
  - 游戏窗口
  - 登录提示弹窗
  - 启动器首页
  - 登录页
  - 未知
- 点击“阅读并同意”按钮模板
- 点击“开始游戏”按钮模板
- 首页停 8 秒会重点开始游戏，最多等 180 秒
- 超时保存截图到 `captures/state_timeout_*.png`
- 登录 YAML 只做到“输入 QQ、等待密码、点登录”
- 后半段交给状态机

进特勤处：

```text
DesktopFlow.enter_stronghold()
→ 按 Tab
→ 匹配 stronghold/enter_stronghold.png
→ 点击
→ 匹配 stronghold/department_page.png
```

相关模板已经存在。

### 队列

- `scripts/run_accounts.py`
- `--daemon` 常驻队列
- 源版/EXE 共用数据
- 暂停/结束写 `queue_control.json`
- 单账号 dry-run 可输出 login/cycle/logout

### 打包

- `scripts/build_exe.py`
- 输出：`dist\BetterDF\BetterDF.exe`
- 分发必须带整个 `dist\BetterDF` 目录（含 `_internal`）
- 已修复 windowed 模式 stdout/stderr 为 None 的崩溃

## 5. 未解决 / 需要优先处理

### A. 自动登录最后一次仍未验证通过

最近用户实测卡在“登录提示”弹窗的“阅读并同意”点击。

已做：

- 去掉“我已详细阅读并同意”勾选
- 登录 YAML 直接点登录
- 状态机识别弹窗
- 按钮模板从实际 1400×720 客户区截图重新裁剪
- 新模板在当前截图上匹配 0.9998

但**还没有在用户最新一次运行中确认通过**。  
下一步必须先跑一次并读取：

```text
delta_automation\logs\admin_accounts.log
```

如果继续失败，先看日志里 `LauncherStateMachine` 的状态序列（consent/home/login/game/unknown），不要直接改坐标。

### B. 可能卡住的点

- 启动器窗口不是前台时 `ScreenCapture` 抓到桌面/浏览器，状态机会判断 unknown。
- 状态机需要管理员权限下运行才能稳定把启动器置前。
- `find_window("三角洲行动")` 可能抓到启动器；游戏窗口用 `UnrealWindow` 判断。
- `login_consent_button.png` 是 1400×720 客户区裁图；换分辨率要重新裁。
- `login_start_game_button.png` 是较早的全窗截图裁图，理论上在 1400×720 客户区仍匹配；换分辨率要重裁。

### C. 物品识别

- 目前是 OCR 精确子串匹配
- 物品可能不在当前可见列表，需要滚动
- 游戏内名称可能和输入不完全一致，需要别名表
- 没有真实游戏画面验证
- 进入部门后的点击位置依赖 OCR，可能点到标题/其他文字

### D. 流程编辑

- 简单模式保存会重写 YAML，顶部注释会丢
- “校验”按钮校验的是已保存的场景，不是未保存编辑内容
- 简单模式只覆盖常用字段；`when/on_error/retry` 等高级字段要进高级 YAML

### E. 任务方案

- 任务方案 UI 已从侧栏/首页移除
- `TasksPage`/`TemplatesPage` 等未挂载页面的废代码已删除
- 后端 `TaskProfile` 仍保留
- 五账号队列仍走 `DesktopFlow`，不读取任务方案

### F. 未做

- 1440p / 125% 缩放模板校准
- 五账号完整实机通宵
- 模板库页面（用户明确不需要）
- WeGame 登录（只保存路径）
- GitHub / Release / 安装器 / 代码签名

## 6. 运行环境与命令

测试：

```bat
cd /d C:\Users\Mayiy\Documents\deepseek-harness\default-workspace\delta_automation
C:\Users\Mayiy\Documents\deepseek-harness\default-workspace\.venv\Scripts\python.exe -m unittest discover -s tests -q
```

注意：当前 DSH 是 `workspace-write`，测试里 `tempfile.TemporaryDirectory()` 可能因沙箱权限在 AppData/Temp 失败。  
本次验证时：

- 早期正常环境：77/77 通过
- 当前沙箱：3 个 storage/vision 测试因临时目录写权限失败，不是业务断言失败
- 解决方式：在允许的 workspace 临时目录/关闭沙箱限制后重跑，或改测试使用固定 workspace 临时目录

启动源版：

```bat
run.bat
```

启动 Tk 旧版（回退）：

```bat
tk_run.bat
```

打包：

```bat
C:\Users\Mayiy\Documents\deepseek-harness\default-workspace\.venv\Scripts\python.exe scripts\build_exe.py
```

场景校验：

```bat
C:\Users\Mayiy\Documents\deepseek-harness\default-workspace\.venv\Scripts\python.exe scripts\validate_scenarios.py
```

单账号预演：

```bat
C:\Users\Mayiy\Documents\deepseek-harness\default-workspace\.venv\Scripts\python.exe scripts\run_accounts.py
```

## 7. 当前数据

路径：

```text
delta_automation\data\config.json
delta_automation\data\craft_state.json
```

当前账号：

```text
账号 5196
QQ：3762105196
启用
```

三角洲启动路径：

```text
E:\Tencent\Delta Force\launcher\delta_force_launcher.exe
```

当前 `AppSettings.department_items` 字段存在，但四部门 UI 已改为手动输入，不再依赖列表。

## 8. 新聊天启动建议

新窗口第一句话可以直接发：

```text
读取 C:\Users\Mayiy\Documents\deepseek-harness\default-workspace\delta_automation\HANDOFF.md，
先检查当前代码和最新 admin_accounts.log。不要改 UI 风格。
优先确认登录状态机，再验证四部门手动物品名称的 OCR 选择；
如果继续失败，先读日志/截图，不要直接改坐标。
```

## 9. 不要做的事

- 不要恢复模板库页面。
- 不要恢复“任务方案”侧栏入口。
- 不要点“我已详细阅读并同意”勾选框。
- 不要把软件名改回 Delta Ops。
- 不要保存或读取密码。
- 不要在未看日志的情况下反复猜坐标。
- 不要只复制 `BetterDF.exe`，分发要带 `_internal`。
