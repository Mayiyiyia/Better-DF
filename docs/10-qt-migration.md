# Qt 界面迁移（P6）

> 状态：**已完成**（2026-11-03）。Qt 界面已拆分到 `delta_ops/qtui/` 包，Tk 旧界面归档至 `archive/tkinter_gui/`。

## 为什么迁移

三月七小助手使用：

- PySide6
- PySide6-Fluent-Widgets
- PySideSix-Frameless-Window
- QSS 深浅色主题

Tkinter 是即时模式 + Canvas 手绘，窗口缩放时会重排大量控件；Qt 是保留模式，布局和绘制由 Qt 统一处理，所以更流畅。

## 当前进度

- 新增 `delta_ops/qtui/` 包（原 `qt_app.py` 已拆分）：`app` / `theme` / `dialogs` / `pages`（总览、流程编辑、运行日志、设置）
- 初始窗口大小固定 **1120×720**
- 默认入口统一为 `main.py`（`run.bat` 启动）；Tk 旧界面归档至 `archive/tkinter_gui/`，`tk_run.bat` 已归档
- Qt 依赖：`requirements-ui-qt.txt`
- 设置页可填写 **WeGame 启动路径** 与 **三角洲启动路径**；三角洲路径用于五账号队列
- 设置页采用 BetterGI 风格：标题 + 全宽设置卡片；左侧图标、中文标题、英文副标题、说明、右侧控件
- 侧栏默认展开，显示图标 + 文字，比例参考 BetterGI/March7
- 日志页参考 March7：标题/状态、停止/暂停/游戏内日志/定时任务工具栏、大日志区
- 截图：`ui_qt.png`、`ui_qt_flow_editor.png`、`ui_qt_settings.png`、`ui_qt_log.png`、`ui_qt_import.png`、`ui_qt_step.png`
- 账号批量导入已改为 Qt 自定义对话框，不再使用系统 QInputDialog
- 账号管理不单开页面：批量导入、新增、编辑、启停、删除全部放在总览首页账号表上方；只保存 QQ，不保存密码
- 总览账号表显示全部账号（含停用），停用行状态显示“停用”，与配置始终一致
- 源版和 EXE 共用项目 `delta_automation\data`，账号不会再出现两套
- 只保留“流程编辑”：直接编辑 scenario YAML，支持 launch/type_text/click_image/ocr_click 等传统动作与图片/OCR；任务方案页不再作为 UI 入口
- 设置页“自动模式”：到点自动上号、唤醒缓冲、合并窗口、异常重试、检查周期
- `run_accounts --daemon` 常驻队列，按设置等待到点执行；暂停/结束通过控制文件响应
- PyInstaller windowed EXE 已构建并启动验证：`dist\BetterDF\BetterDF.exe`

后续 Qt 页面统一沿用 BetterGI 风格：

1. 页面标题 + 英文副标题；
2. 全宽卡片分组，不堆表单；
3. 每张卡：左侧图标、标题/英文/说明、右侧控件；
4. 右上角固定保存；
5. 深色为默认视觉基准（浅色同结构）。

## 迁移原则

1. 核心层不依赖 UI：账号、OCR、P4/P5、存储继续复用。
2. 先迁移总览页，再迁移账号/任务/模板。
3. 主题使用 qfluentwidgets 的 Theme，不再维护两套 Canvas 绘制。
4. 自动化动作层不做“为 UI 重写”。

## 启动

```bat
run.bat
```

或：

```bat
.venv\Scripts\python.exe main.py
```
