# 真机诊断报告 · 1920×1080 特勤处

- 日期：2026-11-02
- 阶段：P2 只读诊断
- 环境：Windows 11 · 1920×1080 · 100% 缩放 · 无边框 · DPI 96
- 窗口：`三角洲行动` / `UnrealWindow` / `DeltaForceClient-Win64-Shipping.exe`
- 客户区：1920×1080，位置 (0,0)
- 采集后端：mss
- 诊断目录（本机，不提交）：`diagnostics/live_clean_20261102_023212/`

## 结果

- 截图非全黑：mean=36.481，dark_ratio=0.334。
- RapidOCR：56 个文本块。
- 特勤处页面标记、四部门标题、进入按钮均匹配。
- 四部门计时器 OCR 全部成功：

| 部门 | 计时器 | 置信度 |
| --- | --- | --- |
| 技术中心 | 03:43:36 | 1.0000 |
| 工作台 | 05:43:34 | 1.0000 |
| 制药台 | 05:43:38 | 1.0000 |
| 防具台 | 05:43:29 | 1.0000 |

- 区域基线 `assets/regions/stronghold.yaml` 在真机截图上直接可用：四个 timer 区域裁剪后 OCR 均返回正确时间。

## 模板匹配

| 模板 | 分数 | 位置 |
| --- | --- | --- |
| `stronghold/departments/tech.png` | 0.9990 | (86,206) |
| `stronghold/departments/work.png` | 0.9962 | (456,206) |
| `stronghold/departments/medical.png` | 0.9988 | (86,556) |
| `stronghold/departments/armor.png` | 0.9950 | (456,556) |
| `stronghold/enter_stronghold.png` | 0.9899 | (1577,859) |
| `stronghold/stronghold_marker.png` | 0.9577 | (781,33) |

## 结论

- **主用环境 1080p/100% 的 P2 只读诊断通过**。
- 仍需补测：2560×1440/125%（次要环境）以及 1080p/125%、1440p/100%。
- 仍未采集：登录页模板、领取按钮、开始制造按钮、材料不足状态。
- 本报告不包含账号、QQ、密码或原始截图；原始截图留在本机 `diagnostics/`，已 gitignore。
