# 开发日志

> 历史记录：2026-11-02 的日志提到的一些临时脚本/目录（如 `craft_once.py`、`archive/`）已在 v2.0 清理，仅作为开发过程留档。

这里记录每天的开发事实、决策、风险和待办，避免“做了很多但说不清做到哪”。

## 文件约定

- 一天一个文件：`dev_log/YYYY-MM-DD.md`
- 首次运行/当天第一次记录时自动创建。
- 只追加，不覆盖历史；需要更正时在同一天文件里写明“更正”。
- **不要写入**：账号密码、QQ 号、验证码、Cookie、完整日志中的个人信息。
- 账号统一用“账号 01”这类代号；QQ 号如需出现，必须打码。

## 固定栏目

| 栏目 | 用途 |
| --- | --- |
| 今日目标 | 今天准备完成什么，最多 3 条 |
| 已完成 | 有明确结果的事项，带时间 |
| 进行中 | 尚未收尾的事项 |
| 待办 | 下一步要做的事，按优先级 |
| 决策与变更 | 改了什么方向、为什么改 |
| 风险与阻塞 | 需要用户确认、外部依赖、可能返工 |
| 验证与测试 | 跑过什么命令、结果如何 |
| 明日计划 | 下一次开发会话的起点 |

## 使用方式

在项目根目录运行：

```bat
dev_log.bat ensure
dev_log.bat add --done "完成脚本引擎接口草案" --todo "补单元测试"
dev_log.bat add --decision "第一版只支持官方启动器" --risk "方案 B 待验证"
dev_log.bat summary
```

也可以直接调用 Python：

```bat
python scripts\dev_log.py add --done "完成文档骨架"
```

## 自动化边界

- 每次开发会话开始/结束，由开发脚本写入当天文件；当天第一次运行时自动创建。
- 当前由开发者在每个阶段结束时调用；等 Phase 1 建立开发入口后，再加入“启动/结束自动写入”的包装脚本。
- 日志脚本只使用 Python 标准库，不依赖项目运行环境。

## 关联文档

- 需求：[../docs/01-product-requirements.md](../docs/01-product-requirements.md)
- 开发计划：[../docs/05-development-plan.md](../docs/05-development-plan.md)
- 安全与隐私：[../docs/06-security-and-privacy.md](../docs/06-security-and-privacy.md)
