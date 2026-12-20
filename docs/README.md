# 项目文档中心

- 项目：BetterDF · 特勤处制造助手
- 当前版本：**v1.1.0 测试版**
- 最后更新：2026-12-20
- 许可证：GPL-3.0

## 文档地图

| 文档 | 内容 | 状态 |
| --- | --- | --- |
| [01-product-requirements.md](01-product-requirements.md) | 产品目标、范围、功能需求、验收标准 | 参考 |
| [02-technical-architecture.md](02-technical-architecture.md) | 技术栈、分层、模块、线程、数据流 | 参考 |
| [03-scenario-script-spec.md](03-scenario-script-spec.md) | 原子脚本 + 组合计划规范（计划层为演练/设计） | 参考 |
| [06-security-and-privacy.md](06-security-and-privacy.md) | 密码方案 B、日志、截图、开源安全规范 | 参考 |
| [07-decisions.md](07-decisions.md) | 架构决策记录（ADR） | 持续更新 |
| [08-runbook.md](08-runbook.md) | 开发、运行、自检、诊断、排障 | 参考 |
| [09-packaging-and-theme.md](09-packaging-and-theme.md) | 主题、一键运行、EXE 打包、开源边界 | 参考 |
| [11-automas-integration.md](11-automas-integration.md) | 接入 AUTO-MAS：无界面运行、日志协议、General 配置、许可证 | 参考 |
| [12-ingame-flow-spec.md](12-ingame-flow-spec.md) | 游戏内流程：页面地图、主/副页面、领取、一键补齐、计时判定 | 参考 |

## 当前实现（v1.1.0）

- 界面：总览 / 流程编辑（真实生效）/ 运行日志 / 通知 / 设置，
  PySide6 + qfluentwidgets（Fluent Design）。
- 总览：四部门全局物品、多账号增删改与拖动排序、开始/暂停/结束。
- 运行：Qt 后台线程执行，日志实时进入日志页与游戏内左下角悬浮窗
  （固定尺寸、换行、排除出屏幕捕获）；AutoMAS 无界面模式不显示遮罩。
- 流程：识别启动器页面 → 输入 QQ（密码启动器回填）→ 校验后只点一次
  登录 → 阅读并同意/观察期 → 开始游戏 → 关弹窗 → 模式页前往游玩或
  主页面顶部“特勤处”（副页面才按 Tab）→ 四部门领取/补齐/生产 →
- 技术：OpenCV 模板匹配 + RapidOCR + 像素状态校验 + ctypes `SendInput`；
  动作预算与后置验证，超限停报。

## 真机待验证

1. 一键补齐/生产按钮模板采集（当前缺失，走 OCR 回退）。
2. 切号头像/退出登录定位校准（当前按配置比例点击，失败回退重启）。
3. 1440p / 125% 模板校准。
4. 登录后账号身份校验（尚未实现）。

## 开发日志

- [../dev_log/README.md](../dev_log/README.md)

## 说明

游戏 UI 截图涉及版权与账号隐私，模板默认不入库；界面截图使用假账号生成。
