# 模板目录

## 原则

- 模板随仓库与便携包一起提供，克隆或解压即可直接使用。
- 不要把带账号、QQ、密码、聊天记录的截图放进 `assets/templates/`；新增模板前先检查无隐私信息。
- 登录页的“阅读并同意”“开始游戏”优先用模板识别，模板缺失/未命中自动回退 OCR，不会阻止登录。

## 必需模板

```text
stronghold/
├─ enter_stronghold.png         # “进入特勤处”绿色按钮（可选兜底）
└─ departments/
   ├─ tech.png
   ├─ work.png
   ├─ medical.png
   └─ armor.png
```

进入游戏和判断特勤处主要通过 OCR：模式选择页点“前往游玩”（第一张
“烽火地带”卡片），进入正常大厅后点“进入特勤处”，看到
“技术中心/工作台/制药台/防具台”任一名称即认为已进入特勤处。
部门详情页里，首页填写的物品找不到或未解锁时，会点“已解锁”列表最上面的
**顶置物品**（已解锁第一个）；固定兜底点是 `FIRST_ITEM_POINT`。
若“前往游玩”识别不稳定，可在 `assets/regions/stronghold.yaml` 的
`enter_game.mode_card` / `play_button` / `fallback_click` 填写兜底坐标。

## 性能模板（P0 提速）

- `game/observation_ok.png`：游戏内账号观察期弹窗的“确定”按钮（已按 1920×1080 真机截图裁好）。命中约 3~10ms，未命中回退 OCR。
- `login_consent_button.png` / `login_start_game_button.png`：启动器“阅读并同意 / 开始游戏”按钮（已从 git 恢复旧模板；启动器 UI 改动后未命中会自动回退 OCR）。
- `login_button.png`：启动器密码登录页的“登录”按钮（已从真机截图裁好；未命中自动回退 OCR）。
- `craft/supply.png` / `craft/produce.png`：部门物品页“一键补齐 / 生产”按钮（已采集；未命中时仍走 OCR）。

## 采集建议

- 只截按钮/图标/标题条本体，避开动态背景。
- 1080p 与 1440p 分别采集；不要用拉伸后的截图。
- 同一元素不要包含倒计时/价格等会变化的文字。
- 采集后在 `--diagnose` 报告里看 `templates.matches` 的分数。
