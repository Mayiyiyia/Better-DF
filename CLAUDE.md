# BetterDF · 特勤处制造助手

《三角洲行动》(Delta Force) 游戏自动化工具：用计算机视觉（模板匹配 + OCR）识别界面，用常规键鼠输入执行任务。流程：自动打开官方启动器 → 登录 → 进入特勤处 → 领取/续造四部门物品 → 退出 → 切换账号 → 循环。UI 参考 BetterGI / 三月七小助手（March7thAssistant）。

## 代码地图（要点）

- 入口：`main.py`（`run.bat` 用 pythonw 无控制台启动）
- Qt 界面：`delta_ops/qtui/`（`app` / `theme` / `dialogs` / `pages/`{overview, flow_editor, logs, settings}）
- 核心：`delta_ops/`（`models`、`crafting/`、`scenario/`、`flows/`、`engine`、`queue_control`、`storage`、`vision`、`windows`、`controller` 等）
- 场景脚本：`scenarios/scripts/`、`scenarios/plans/`、`scenarios/presets/`
- 模板：`assets/templates/`（游戏 UI 截图，版权敏感，默认不入 git）
- 旧 Tk 界面已归档：`archive/tkinter_gui/`

## 标准文档索引（docs/）

| 文档 | 内容 |
| --- | --- |
| [01-product-requirements.md](docs/01-product-requirements.md) | 产品目标、范围、功能需求、用户偏好、验收标准 |
| [02-technical-architecture.md](docs/02-technical-architecture.md) | 技术栈、分层、模块、线程、数据流 |
| [03-scenario-script-spec.md](docs/03-scenario-script-spec.md) | 原子脚本 + 组合计划规范 |
| [04-ui-design-spec.md](docs/04-ui-design-spec.md) | 界面布局、主题、组件、交互 |
| [05-development-plan.md](docs/05-development-plan.md) | 分阶段开发步骤、验收门槛、测试矩阵 |
| [06-security-and-privacy.md](docs/06-security-and-privacy.md) | 密码方案 B、日志、截图、开源安全 |
| [07-decisions.md](docs/07-decisions.md) | 架构决策记录（ADR） |
| [08-runbook.md](docs/08-runbook.md) | 开发、运行、自检、发布、排障 |
| [09-packaging-and-theme.md](docs/09-packaging-and-theme.md) | 主题、一键运行、EXE 打包、开源边界 |
| [10-qt-migration.md](docs/10-qt-migration.md) | Qt/PySide6 界面迁移（已完成） |
| [README.md](docs/README.md) | 文档中心/地图 |

开发日志在 `dev_log/`；补充交接信息见 `HANDOFF.md`。

## 工作约定（用户偏好）

- 用户不是程序员，尽量给图形界面，不要让用户写 YAML/代码/命令行。
- UI 风格保持 BetterGI / March7thAssistant：左侧图标+文字侧栏，右侧卡片/表格，深色为主。
- 软件名保持 “BetterDF · 特勤处制造助手”，不要改回 Delta Ops。

## 不要做

- 不要恢复模板库页面、不要恢复“任务方案”侧栏入口。
- 不要点“我已详细阅读并同意”勾选框；登录靠“登录提示”弹窗里的“阅读并同意”按钮。
- 不要保存/读取密码；密码由官方启动器回填（方案 B）。
- 不要在没看日志/截图时反复猜坐标。
- 不要只分发 `BetterDF.exe`，要连同 `_internal` 目录一起分发。
- 不要改 UI 风格、不要引入第二套 UI。

## 常用命令

```bat
run.bat                                                          :: 启动 Qt 界面（无控制台）
.venv\Scripts\python.exe main.py --self-test                     :: 离线自检
.venv\Scripts\python.exe -m unittest discover -s tests -q        :: 单元测试
.venv\Scripts\python.exe scripts\validate_scenarios.py           :: 场景校验
.venv\Scripts\python.exe scripts\build_exe.py                    :: 打包 EXE
.venv\Scripts\python.exe main.py --diagnose --zip                :: 只读诊断
```

## 环境注意

- 环境已修复（2026-11-03）：`.venv` 用 Python 3.12.10 重建，依赖齐全（含 PyYAML、onnxruntime/OCR）。
- 重装环境：双击 `setup_env.bat`。本机直连 PyPI 较慢，pip 建议加国内镜像 `-i https://pypi.tuna.tsinghua.edu.cn/simple`。
- 不要用 Python 3.15（PyYAML 与 onnxruntime 没有对应轮子）。
- 自动化点击需管理员权限运行，否则被 Windows UIPI 拦截。
