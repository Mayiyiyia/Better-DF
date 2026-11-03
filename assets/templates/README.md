# 模板目录

## 原则

- 模板必须是**本机自己采集**的截图，不提交到 GitHub。
- 不要把带账号、QQ、密码、聊天记录的截图放进 `assets/templates/`。
- `stronghold/`、`official_launcher/` 已加入 `.gitignore`；只保留本机文件。
- 发布版本不包含游戏 UI 截图，避免版权与账号隐私问题；用户首次使用时自行采集/校准。

## 当前本机模板（Phase 2 从用户视频帧采集，仅本地）

```text
stronghold/
├─ stronghold_marker.png        # 顶部“特勤处”导航
├─ enter_stronghold.png         # 右下“进入特勤处”按钮
├─ start_game.png               # 大厅底部“Tab 开始游戏”
├─ department_page.png          # 部门页顶部筛选栏
└─ departments/
   ├─ tech.png
   ├─ work.png
   ├─ medical.png
   └─ armor.png
```

这些模板来自 1918×1078 视频帧，已在同帧验证匹配分数 1.0；需要在 1920×1080、2560×1440 真机复测。

## 采集建议

- 只截按钮/图标/标题条本体，避开动态背景。
- 1080p 与 1440p 分别采集；不要用拉伸后的截图。
- 同一元素不要包含倒计时/价格等会变化的文字。
- 采集后在 `--diagnose` 报告里看 `templates.matches` 的分数。
