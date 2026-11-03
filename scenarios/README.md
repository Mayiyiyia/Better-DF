# 场景脚本目录

这里放“具体操作脚本”和“组合运行计划”，与 `delta_ops/` 核心框架分离。

## 两层模型

```text
scripts/   原子脚本：登录、进特勤处、领取、续造、退出
plans/     组合计划：把原子脚本按顺序/分组/循环组合成一次运行
presets/   参数预设：超时、阈值、开关，可被计划/脚本复用
local/     本机私有覆盖（gitignore）
```

例如：

- `scripts/official_launcher/login.yaml`：只负责登录。
- `scripts/stronghold/enter.yaml`：只负责进特勤处。
- `scripts/stronghold/collect_and_craft.yaml`：只负责一个部门的领取/续造。
- `plans/single_account_visit.yaml`：登录 → 进特勤处 → 四部门 → 退出。
- `plans/five_account_round.yaml`：对五个启用账号循环执行 `single_account_visit`。

## 借鉴 BetterGI 的部分

只借鉴“任务 + 任务计划/任务树 + 引用 + 预设 + 运行快照”的组织方式，不复制代码：

- 原子脚本可单独运行、单独测试、被多个计划引用。
- 计划是组合层，不复制脚本内容；改脚本，引用它的计划一起生效。
- 运行开始时冻结一份快照（计划 + 脚本版本 + 参数），运行中编辑不影响本次。
- 触发器：手动 / 到点调度。
- 运行记录：每个节点/脚本的结果、耗时、失败截图。

## 规则

- 第一版只支持官方启动器。
- **不写真实账号、密码、QQ 号、验证码。** 只引用 `${account.qq}`。
- 密码方案 B 已由用户视频确认；P3 自动点击需管理员权限（UIPI）。
- 脚本是 YAML 数据，不是任意 Python 代码；动作白名单见规范。
- 赛季更新优先新增脚本版本，不覆盖旧版本。
- 模板图片放在 `assets/templates/`，脚本只引用路径；游戏 UI 模板仅本机采集，不提交 Git。
- 当前已用 1918×1078 视频帧采集 `stronghold/` 模板并验证；真机 1080p/1440p 仍需复测。

## 当前状态

这些 YAML 是**设计示例**，模板尚未采集，不能直接运行。

- Phase 1：实现脚本/计划数据模型、加载、校验、dry-run。
- Phase 2：采集模板/OCR 区域，把示例变成可运行。
- Phase 2.5：人工验证官方启动器“每个 QQ 自动回填密码”。
- Phase 3：验证通过后，再接自动登录。

完整规范见 [../docs/03-scenario-script-spec.md](../docs/03-scenario-script-spec.md)。
