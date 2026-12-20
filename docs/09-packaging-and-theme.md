# 打包、主题与一键运行（v1.0.0）

## 主题

侧栏底部 → 浅色/深色切换：

- 跟随系统：使用 Windows 应用主题
- 浅色
- 深色

保存后立即生效，无需重启。主题保存在 `data/config.json`。

## 一键运行

总览页 → “开始运行脚本”：

- 源码版 `run.bat` 每次启动会请求 UAC；打包版第一次确认后创建计划任务，之后双击不再弹 UAC。
- 队列由 Qt 后台线程执行，日志实时显示在“运行日志”页与游戏内左下角悬浮窗。
- 暂停/结束按钮通过协作式控制信号生效，当前动作结束后停在安全点。
- 不再依赖桌面 `一键运行五账号.bat`。

## 免 UAC（打包版）

参考三月七小助手 `utils/uac_free.py`：

1. 第一次非管理员启动时弹窗确认；
2. 确认后提权一次，创建计划任务 `BetterDFNoUAC`：
   - 无触发器，只在需要时运行；
   - 以当前用户、交互式令牌、最高权限运行；
   - SDDL 只给当前用户读取/执行，不能修改；
3. 之后双击 `BetterDF.exe`，非管理员进程用 `schtasks /Run` 启动该任务后退出；
4. 由计划任务以管理员权限启动 `BetterDF.exe --elevated-task`，不再弹 UAC。

注意：

- 移动/重命名安装目录后，任务会失效，首次启动会提示重新创建；
- 删除任务可在“任务计划程序”里删除 `BetterDFNoUAC`；
- 源码版（`python main.py` / `run.bat`）不走这套，仍每次 UAC。

## 打包 EXE

先安装 PyInstaller：

```bat
.venv\Scripts\python.exe -m pip install pyinstaller
.venv\Scripts\python.exe scripts\build_exe.py
```

输出在 `dist\BetterDF\BetterDF.exe`，需要连同 `dist\BetterDF\_internal` 一起分发。  
打包会包含 `assets/` 和 `scenarios/`；构建脚本会把它们同时复制到 exe 顶层（PyInstaller 6 默认放进 `_internal`）。游戏模板默认只在本机，不进入 Git。

## 开源边界

- 许可证：GPL-3.0
- 不提交：`data/`、`logs/`、`captures/`、`diagnostics/`、`assets/templates/stronghold/`、`assets/templates/official_launcher/`、`assets/templates/login_*.png`、`scenarios/local/`
- 首次使用需按 [assets/templates/README.md](../assets/templates/README.md) 采集模板；登录页按钮使用 OCR 兜底。
