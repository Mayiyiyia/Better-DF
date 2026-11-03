# 打包、主题与一键运行

## 主题

设置页 → “界面主题”：

- `system`：跟随 Windows 应用主题
- `light`：浅色
- `dark`：深色

主题在启动时读取，修改后需要重启软件生效。  
启动参数也可覆盖：

```bat
.venv\Scripts\python.exe main.py --theme dark
```

## 一键运行

软件“特勤处”页 → “自动运行五账号”，会启动桌面的 `一键运行五账号.bat`，需要 UAC 管理员授权。

## 打包 EXE

先安装 PyInstaller：

```bat
.venv\Scripts\python.exe -m pip install pyinstaller
.venv\Scripts\python.exe scripts\build_exe.py
```

输出在 `dist\BetterDF\BetterDF.exe`，需要连同 `dist\BetterDF\_internal` 一起分发。  
已在本机实际构建并启动验证；`qt_app.py` 对 windowed 模式下 stdout/stderr 为 None 做了兜底。  
打包会包含 `assets/` 和 `scenarios/`；游戏模板默认只在本机，不进入 Git。

## 开源

- 许可证：GPL-3.0
- 不提交：`data/`、`logs/`、`diagnostics/`、`assets/templates/stronghold/`、`assets/templates/official_launcher/`、`scenarios/local/`
