# 开发与运行手册

- 版本：v0.1
- 最后更新：2026-11-02
- 关联：[开发计划](05-development-plan.md) · [安全](06-security-and-privacy.md)

## 1. 环境

- Windows 10/11 64 位。
- Python 3.12+（建议 3.12/3.13；开发机可用 3.14）。
- 管理员权限运行（游戏/启动器输入需要）。
- 无边框窗口，16:9；主用 1920×1080/100%，次用 2560×1440/125%。

现有原型依赖：

```text
numpy
opencv-python
Pillow
mss
```

`PyYAML` 已加入 `requirements.txt`；后续按阶段增加：`rapidocr-onnxruntime`、`pywin32`、`pyinstaller`，开发可选 `pytest`。

## 2. 首次安装

在项目根目录：

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-ui-qt.txt
```

> OCR 依赖在 `requirements-ocr.txt`，其中的 `onnxruntime` 需要 Python ≤3.14；Python 3.15 暂无对应轮子，PyYAML 也需 C 编译器。建议用 Python 3.12/3.13/3.14 建环境。

国内网络可用镜像：

```bat
.venv\Scripts\python.exe -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
```

## 3. 启动与自检

```bat
run.bat
```

或：

```bat
.venv\Scripts\python.exe main.py
```

离线自检：

```bat
self_test.bat
```

自检覆盖：配置读写、模板匹配、截图后端、输入参数链路、窗口枚举。自检不发送真实游戏输入。

> 如果在受限沙箱/临时目录权限异常的环境运行，自检可能因临时文件权限失败；请在日常 Windows 终端运行，不要忽略真实错误。

## 4. 开发日志

每天/每个开发会话结束前：

```bat
dev_log.bat add --done "完成场景 schema 校验" --todo "补 dry-run 测试"
dev_log.bat add --decision "脚本动作先只做线性步骤" --risk "模板未采集"
dev_log.bat summary
```

首次会自动创建 `dev_log/YYYY-MM-DD.md`。规则见 [../dev_log/README.md](../dev_log/README.md)。

## 5. 场景脚本与组合计划

- 原子脚本：`scenarios/scripts/`
- 组合计划：`scenarios/plans/`
- 参数预设：`scenarios/presets/`
- 私有覆盖：`scenarios/local/`（gitignore）
- 规范：[03-scenario-script-spec.md](03-scenario-script-spec.md)
- 当前示例：`scenarios/scripts/official_launcher/login.yaml`、`scenarios/plans/five_account_round.yaml`，**是草案；登录脚本需管理员权限实测**。

方案 B 五账号逐一验证（用户视频确认手动可行）：

1. 启动器登录账号 A，勾选“保存密码”，关闭重开，确认 QQ/密码自动出现。
2. 账号 B 同样保存；关闭重开，确认 B 自动出现。
3. 切回 A，确认密码框变成 A 的密码，不是 B 的。
4. 五个账号逐一验证；失败则暂停，转 C/A，不猜密码。

Phase 1 后增加：

```bat
.venv\Scripts\python.exe scripts\validate_scenarios.py
```

## 5.0 P3 登录骨架（需管理员）

方案 B 已由用户视频确认。自动点击必须在**管理员权限**下运行，否则会被 Windows UIPI 拦截。

只读检查（普通权限即可）：

```bat
.venv\Scripts\python.exe scripts\login_once.py --check
```

真实登录（右键“以管理员身份运行”终端）：

```bat
.venv\Scripts\python.exe scripts\login_once.py --launcher "E:\Tencent\Delta Force\launcher\delta_force_launcher.exe" --qq <账号> --auto-consent
```

只输入 QQ；密码由启动器回填；不保存/不读取/不输入密码。  
登录页若弹“阅读并同意”，P3 会自动点击该按钮；协议更新时暂停。

## 5.1 只读诊断（P2）

先安装 OCR 可选依赖（不装也能截图，但 OCR 不可用）：

```bat
.venv\Scripts\python.exe -m pip install -r requirements-ocr.txt
```

最简方式：双击 `diagnose.bat`，按提示把目标窗口切到前台。  
或命令行：

```bat
.venv\Scripts\python.exe main.py --diagnose --window "三角洲行动" --zip
.venv\Scripts\python.exe main.py --list-windows
```

离线分析一张已有截图（不依赖窗口，不输入）：

```bat
.venv\Scripts\python.exe scripts\analyze_image.py screenshot.png --out diagnostics/offline
```

输出：`diagnostics/<时间>/`

- `capture.png`：客户区原始截图。
- `annotated.png`：OCR 框/模板命中标注。
- `report.json`：窗口、DPI、分辨率、黑屏、OCR、模板、警告/错误。
- `ocr.txt`：有 OCR 时的识别文本（长数字已脱敏）。
- 可选 zip： `--zip` 或 `diagnose.bat`。

**诊断不会点击、不会登录、不会启动/关闭游戏。**  
仍然不要把带账号/QQ 的原始截图直接发到公开群；先检查再外发。

## 5.1b P4 单部门动作 CLI

默认只预演，不点击：

```bat
.venv\Scripts\python.exe scripts\craft_once.py --dept armor --collect
.venv\Scripts\python.exe scripts\craft_once.py --dept armor --start
.venv\Scripts\python.exe scripts\craft_once.py --dept armor --open --collect
.venv\Scripts\python.exe scripts\craft_once.py --check
:: 当前在某个部门详情页时：
.venv\Scripts\python.exe scripts\craft_once.py --check --dept work --detail
```

真实点击必须显式 `--execute`，并用管理员终端：

```bat
.venv\Scripts\python.exe scripts\craft_once.py --dept armor --open --collect --execute
.venv\Scripts\python.exe scripts\craft_once.py --dept armor --open --start --execute
```

点击前会校验当前是“待领取/空闲”，点击后会复核状态；失败不重复点。  
需要游戏窗口（`UnrealWindow`，不是启动器）在对应部门页、未最小化。

## 5.2 特勤处制造（无独立 UI 页）

特勤处制造能力由 `delta_ops/crafting/` 提供，通过总览首页四部门卡片配置物品。原 Tk 版“特勤处”页面已随 Tk 界面归档至 `archive/tkinter_gui/`；`scripts/ui_snapshot.py` 等截图脚本也已归档。

真机操作走单部门动作 CLI（见 5.1b）。

## 6. 目录

```text
delta_automation/
├─ main.py                 # 入口
├─ delta_ops/              # 核心代码
├─ scenarios/
│  ├─ scripts/             # 原子脚本（YAML）
│  ├─ plans/               # 组合计划（YAML）
│  └─ presets/             # 参数预设
├─ assets/templates/       # 模板
├─ docs/                   # 标准文档
├─ dev_log/                # 开发日志
├─ data/                   # 本地配置（gitignore）
├─ logs/                   # 运行日志（gitignore）
├─ captures/               # 诊断截图（gitignore）
├─ tests/                  # 测试
└─ scripts/                # 开发工具（日志/校验/截图）
```

## 7. 开发流程

每个阶段：

1. 读 `docs/05-development-plan.md` 当前阶段。
2. 只做当前阶段任务；不提前做下一阶段。
3. 写/改代码，补测试。
4. 跑自检/测试；失败记录原因。
5. 更新对应 docs。
6. 更新 `dev_log`。
7. 满足验收门槛后，才进入下一阶段。

## 8. 测试

Phase 1 起：

```bat
.venv\Scripts\python.exe -m unittest discover -s tests -p "test_scenario.py" -v
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe scripts\validate_scenarios.py
.venv\Scripts\python.exe scripts\validate_scenarios.py --dry-run-plan five_account_round --accounts 5
```

`pytest` 也可用（见 `requirements-dev.txt`）；P1 测试基于 `unittest`，不强制安装 pytest。

测试矩阵见 [05-development-plan.md](05-development-plan.md) 第 5 节。

## 9. 打包与发布

Phase 6 再做：

1. 清理 `build/`、`dist/`。
2. 运行测试/自检。
3. PyInstaller 打包为免安装文件夹。
4. 在干净 Win10/11 上启动。
5. 检查不包含 `data/`、`logs/`、`captures/`、`scenarios/local/`。
6. 版本号 + 更新说明 + GPL-3.0 + 免责声明。
7. 打 tag，上传 GitHub Release。

## 10. 常见问题

| 问题 | 处理 |
| --- | --- |
| 截图黑屏 | 改无边框窗口；不要用全屏独占 |
| 找不到窗口 | 重新选择窗口标题；确认游戏已启动 |
| 模板匹配低 | 重新采集按钮本体，避开动态背景；阈值 0.80–0.86 |
| 点击没反应 | 确认前台/未被遮挡；用演练模式看命中框 |
| OCR 识别错 | 检查区域/缩放；保存截图；不要降低阈值硬跑 |
| 启动器更新弹窗 | 暂停，手动更新；不自动点未知按钮 |
| 验证码/扫码 | 暂停等人工；不绕过 |
| 密码框没有回填 | 方案 B 前置验证失败；暂停，检查启动器是否保存了该 QQ 的密码；不猜密码 |
| 协议弹窗又出现 | 协议更新/版本变化；暂停，人工确认后再开启代勾选 |
| 计划引用报错 | 运行 `validate_scenarios.py`；检查脚本 id/版本/循环引用 |
| 自检失败 | 看错误；临时目录权限问题在普通终端重跑；真实错误要修 |

## 11. 数据与保密

- 不提交：`data/`、`logs/`、`captures/`、`scenarios/local/`、`secrets/`、`.venv/`、`build/`、`dist/`。
- 账号配置：`data/config.json`（gitignore）；程序不保存密码，密码由官方启动器管理。
- 诊断包：导出前检查是否含 QQ/昵称/密码框；必要时打码。
- 不在聊天/Issue 中发密码、验证码、完整 QQ 号。

## 12. 应急停止

- F10：暂停/继续。
- F12：紧急停止（可在设置改）。
- 鼠标移到屏幕角落（如启用）作为额外停止。
- 结束运行不会回滚已领取/已制造；只停止后续动作。
