# 项目文档中心

- 项目：BetterDF · 特勤处制造助手
- 当前阶段：**P4 四部门领取+生产真机通过 · P5 队列/一键运行完成 · P6 Qt 全页面迁移完成 · EXE 已构建并启动验证 · 代码规整完成（统一 Qt、拆分 qt_app.py）**
- 文档版本：v0.1
- 最后更新：2026-11-03
- 许可证：GPL-3.0（已确认）

## 文档地图

| 文档 | 内容 | 状态 |
| --- | --- | --- |
| [01-product-requirements.md](01-product-requirements.md) | 产品目标、范围、功能需求、验收标准 | 初稿 |
| [02-technical-architecture.md](02-technical-architecture.md) | 技术栈、分层、模块、线程、数据流 | 初稿 |
| [03-scenario-script-spec.md](03-scenario-script-spec.md) | 原子脚本 + 组合计划规范：核心稳定、操作可配置 | 初稿 |
| [04-ui-design-spec.md](04-ui-design-spec.md) | 界面布局、主题、组件、交互 | 初稿 |
| [05-development-plan.md](05-development-plan.md) | 分阶段开发步骤、验收门槛、测试矩阵 | 初稿 |
| [06-security-and-privacy.md](06-security-and-privacy.md) | 密码方案 B、日志、截图、开源安全规范 | 初稿 |
| [07-decisions.md](07-decisions.md) | 已确认/待确认的架构决策（ADR） | 持续更新 |
| [08-runbook.md](08-runbook.md) | 开发、运行、自检、发布、排障 | 初稿 |
| [09-packaging-and-theme.md](09-packaging-and-theme.md) | 主题、一键运行、EXE 打包、开源边界 | 初稿 |
| [10-qt-migration.md](10-qt-migration.md) | Qt/PySide6 界面迁移、1120×720、回退方式 | 完成 |

## 推荐阅读顺序

1. 先读 [01-product-requirements.md](01-product-requirements.md)，确认“做什么、不做什么”。
2. 再读 [05-development-plan.md](05-development-plan.md)，确认当前阶段和下一步。
3. 开发前读 [02-technical-architecture.md](02-technical-architecture.md) 与 [03-scenario-script-spec.md](03-scenario-script-spec.md)。
4. 涉及账号/密码/日志时，必须读 [06-security-and-privacy.md](06-security-and-privacy.md)。
5. 改方向、改范围、加依赖，先写 [07-decisions.md](07-decisions.md)，再改代码。

## 文档规则

- **单一事实来源**：需求以 01 为准，架构以 02 为准，脚本格式以 03 为准；代码注释不替代文档。
- **代码与文档同步**：每个阶段结束必须更新对应文档和 `dev_log/YYYY-MM-DD.md`。
- **决策留痕**：影响范围、依赖、安全、许可证的决定，写入 07，写清背景、选择、后果。
- **不写敏感信息**：文档、脚本、示例、截图、日志中都不出现真实密码、验证码、完整 QQ 号。
- **先草案后确认**：标“待确认”的内容不进入实现；确认后更新状态和日期。

## 当前最重要的待确认项

1. **P3 管理员实测**：B 已由视频确认；普通权限模拟点击会被 UIPI 拦截，需要管理员权限跑登录。
2. **五账号切换验证**：逐个 QQ 确认密码回填正确。
3. 1440p/125% 真机补测未完成。
4. “制造”页的领取/开始制造按钮截图还没有，P4 前需补。

已确认：
- 协议代勾选：用户已授权；开源默认关闭，本机可开启；协议更新时暂停。
- 在密码方案重选前，不实现自动登录。

在这些确认前，Phase 1/2 可以做“脚本/计划骨架”和“只读诊断”，**不写登录/密码代码**。

## P4 真机报告

- [四部门总览只读报告](reports/2026-11-02-p4-overview-live.md)：四部门倒计时全部识别，未点击。

## P4 界面骨架

- 侧边栏“特勤处”页：四部门状态/配方/下一步 + 事件日志。
- 截图：[ui_stronghold.png](ui_stronghold.png)
- 当前只读、不执行输入；执行器待 P3 管理员实测通过。

## 最新诊断报告

- [2026-11-02 · 1920×1080 特勤处真机诊断](reports/2026-11-02-live-1080p-diagnostic.md)

## 开发日志

每日进度、完成事项、待办、风险和验证记录在：

- [../dev_log/README.md](../dev_log/README.md)
- [../dev_log/2026-11-02.md](../dev_log/2026-11-02.md)

## 说明

`docs/` 里已有的 `ui_*.png`、`demo_target.png` 是现有原型截图，仅作设计参考；正式 UI 以 04 为准。不要直接把截图中的水印、第三方 Logo、游戏素材放进开源仓库。
