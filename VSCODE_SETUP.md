# VS Code 导入说明

项目已经生成了工作区：

```text
BetterDF.code-workspace
```

## 打开方式

双击：

```text
打开BetterDF项目(VSCode).bat
```

或双击项目里的：

```text
BetterDF.code-workspace
```

VS Code 已经配置：

- Python 解释器：`delta_automation\.venv\Scripts\python.exe`
- 测试任务：`Terminal → Run Task → BetterDF: 全部测试`
- 启动任务：`Terminal → Run Task → BetterDF: 启动界面`
- 调试：`Run and Debug → BetterDF: Qt 界面`
- 推荐扩展：Python / Pylance / Debugpy

## 当前 Python 环境注意

这台机器原来的 Python 3.14 基础目录：

```text
E:\DEV\Python\python.exe
```

目前找不到了，所以旧的外层 `.venv` 可能已经损坏。

项目内已经创建了 `.venv`，但它是用 Python 3.15 创建的，依赖尚未完整安装；尤其是 `onnxruntime` 在 Python 3.15 上暂时没有对应 wheel，OCR 会不可用。

要在 VS Code 里真正运行完整功能，需要先修复 Python 3.14：

1. 安装 Python 3.14（64 位）
2. 在项目目录重新创建虚拟环境
3. 安装依赖：

```bat
E:\Code\Python\python.exe -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-ui-qt.txt -r requirements-ocr.txt
```

4. 在 VS Code 右下角选择：

```text
.venv\Scripts\python.exe
```

如果只是查看/编辑项目，当前导入已经完成，不影响打开代码。
