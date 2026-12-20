# 场景脚本与组合计划规范

- 版本：v0.2
- 状态：草案；已按“BetterGI 式脚本 + 组合计划”调整。方案 B 已由用户视频确认，登录自动化需管理员权限。
- 最后更新：2026-11-02
- 关联：[技术架构](02-technical-architecture.md) · [开发计划](05-development-plan.md) · [安全](06-security-and-privacy.md) · [决策](07-decisions.md)

## 1. 目标

把“具体操作”从核心框架里拆出去，做成两层：

1. **原子脚本（scripts）**：只做一件事，例如登录、进特勤处、领取并续造一个部门、退出。可单独运行、单独测试、被多个计划引用。
2. **组合计划（plans）**：把原子脚本按顺序、分组、循环、条件组合成一次运行，例如“单账号访问”“五账号轮换”。

借鉴 BetterGI 的组织方式：任务、任务计划/任务树、分组、引用、预设、运行快照、运行记录、触发器。**只借鉴概念，不复制代码。**

好处：

- 赛季更新时，优先换某个原子脚本或模板，不动核心。
- 同一条“登录”脚本可被单账号、五账号、维护计划复用。
- 运行前冻结快照，运行中改脚本不会影响本次。
- 失败能定位到“哪个计划、哪个脚本、哪个步骤”。

## 2. 目录

```text
scenarios/
├─ README.md
├─ scripts/                       # 原子脚本
│  ├─ official_launcher/
│  │  └─ login.yaml
│  ├─ stronghold/
│  │  ├─ enter.yaml
│  │  └─ collect_and_craft.yaml
│  └─ common/
│     └─ logout.yaml
├─ plans/                         # 组合计划
│  ├─ single_account_visit.yaml
│  └─ five_account_round.yaml
├─ presets/                       # 参数预设
│  └─ default.yaml
└─ local/                         # 本机覆盖，gitignore
```

规则：

- `scripts/` 和 `plans/` 随项目发布；`local/` 是本机私有覆盖，不提交。
- 同一逻辑的不同赛季版本，用 `version`/`compat` 区分；不覆盖旧文件。
- 模板图片放 `assets/templates/`，脚本只引用路径。
- 脚本/计划中不允许出现真实 QQ 号、密码、验证码。

## 3. 原子脚本

### 3.1 结构

```yaml
id: login_official
name: 官方启动器登录
version: 1
compat: ["S11", "2026.11"]
description: 关闭游戏/启动器、输入 QQ、等待密码回填、登录、开始游戏
params:
  login_timeout: 90
steps:
  - id: close_game
    action: close_process
    label: 关闭游戏
    with:
      name: "DeltaForceClient-Win64-Shipping.exe"
      graceful: true
      timeout: 20
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `id` | 是 | 全局唯一，稳定不变；计划用它引用 |
| `name` | 是 | 界面显示名 |
| `version` | 是 | 脚本版本，整数递增 |
| `compat` | 否 | 适配的赛季/版本标签 |
| `description` | 否 | 一句话说明 |
| `params` | 否 | 默认参数，可被计划/预设覆盖 |
| `steps` | 是 | 线性步骤列表 |

### 3.2 步骤字段

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `id` | 是 | 脚本内唯一；用于日志/诊断 |
| `action` | 是 | 白名单动作 |
| `label` | 否 | 中文步骤名 |
| `with` | 否 | 动作参数 |
| `when` | 否 | 简单条件；不满足则跳过 |
| `timeout` | 否 | 覆盖默认超时（秒） |
| `retry` | 否 | `{max, interval}` |
| `on_error` | 否 | `pause` / `skip_account` / `skip_step` / `stop` |
| `screenshot` | 否 | `never` / `on_error` / `always`，默认 `on_error` |

步骤按顺序执行；第一版不做脚本内复杂分支，分支放到计划层。

## 4. 组合计划

### 4.1 结构

```yaml
id: five_account_round
name: 五账号轮换
version: 1
description: 对每个启用账号执行一次单账号访问
trigger:
  type: schedule
  when: "any_department_due"
concurrency: 1
snapshot: true
defaults:
  on_error: skip_account
  max_consecutive_failures: 2
nodes:
  - type: for_each
    id: each_account
    over: "${accounts.enabled}"
    as: account
    nodes:
      - type: plan
        ref: single_account_visit
```

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `id` | 是 | 计划唯一 id |
| `name` | 是 | 显示名 |
| `version` | 是 | 计划版本 |
| `trigger` | 否 | `manual` / `schedule`；默认手动 |
| `concurrency` | 否 | 第一版固定 `1` |
| `snapshot` | 否 | 默认 `true`；运行时冻结版本/参数 |
| `defaults` | 否 | 默认失败策略/熔断 |
| `nodes` | 是 | 组合节点 |

### 4.2 节点类型

| 类型 | 用途 | 关键字段 |
| --- | --- | --- |
| `script` | 引用一个原子脚本 | `ref`, `with` |
| `plan` | 引用另一个计划 | `ref`, `with` |
| `group` | 顺序执行子节点 | `nodes` |
| `for_each` | 遍历账号/部门/变量 | `over`, `as`, `nodes` |
| `if` | 条件分支 | `when`, `then`, `else` |
| `repeat` | 有限次数重复 | `times`, `nodes` |
| `log` | 写计划级日志 | `with.message` |
| `wait_until` | 等到某个时间/条件 | `until` |

第一版必须实现：`script`、`plan`、`group`、`for_each`、`log`。  
`if/repeat/wait_until` 可 Phase 5 再实现，但 schema 预留。

### 4.3 引用而不是复制

- 计划中的 `ref` 指向脚本/计划 id，不复制步骤。
- 修改 `login_official`，所有引用它的计划下次运行自动使用新版本（在快照允许的版本范围内）。
- 删除/改名脚本前，必须检查引用；校验器报错。
- 禁止循环引用（A 引用 B，B 引用 A）。

### 4.4 运行快照

运行开始时冻结：

- 计划 id + version + 解析后的节点树；
- 引用的脚本 id + version；
- 预设参数 + 账号变量；
- 模板版本/路径；
- 触发原因（手动/定时）。

运行中编辑脚本/计划，不影响本次；下一次运行才生效。运行记录保存快照摘要，便于复现。

### 4.5 触发器

- `manual`：用户点“开始/立即执行”。
- `schedule`：调度器按部门 `due_at` 触发；具体时间计算在核心，不在脚本里。
- 第一版不做热键触发/外部 API。

## 5. 变量与方案 B

### 5.1 变量

| 变量 | 来源 | 说明 |
| --- | --- | --- |
| `${config.launcher_path}` | 设置 | 官方启动器路径 |
| `${account.qq}` | 账号档案 | 只存 QQ；日志打码 |
| `${account.label}` | 账号档案 | `账号 01` |
| `${params.*}` | 脚本/计划参数 | 超时、部门等 |
| `${run.id}` | 本次运行 | 诊断目录 |
| `${env.TEMP}` | 环境变量白名单 | 只读 |

### 5.2 方案 B 的硬规则

- **程序不保存、不输入、不读取密码。**
- 登录脚本只做：输入 QQ → `wait_password_filled`（检查密码框已有回填内容）→ 点登录。
- 如果密码框没有回填：暂停，提示“启动器没有记住该账号密码”，不尝试猜/输入。
- 官方启动器的“保存密码”复选框保持勾选；“自动登录”不勾选。
- 如果实测发现启动器不能按 QQ 分别回填，方案 B 失败：暂停项目，回到用户选择（C 手动 / A 加密保险库），**不允许静默改用 A。**
- 脚本中不提供 `type_secret` 动作；未来若启用 A，必须单独评审并新增安全设计，不能直接复用本规范。

## 6. 动作白名单

| 动作 | 用途 | 关键参数 |
| --- | --- | --- |
| `launch` | 启动进程 | `path`, `args`, `wait_window` |
| `close_process` | 关闭游戏/启动器 | `name`/`pid`, `graceful`, `timeout` |
| `focus_window` | 激活并校验窗口 | `title`/`class`, `require_foreground` |
| `wait_window` | 等待窗口出现/消失 | `title`/`class`, `state`, `timeout` |
| `wait` | 固定等待（可取消） | `seconds` |
| `click` | 按客户区坐标点击 | `x`, `y`, `button`, `clicks` |
| `click_image` | 模板匹配后点击 | `template`, `threshold`, `timeout`, `offset`, `optional` |
| `wait_image` | 等待模板出现 | `template`, `threshold`, `timeout` |
| `type_text` | 输入普通文本（QQ） | `region`/`target`, `text`, `clear` |
| `wait_password_filled` | 只检查密码框已有内容 | `region`/`target`, `timeout` |
| `press` | 单键/组合键 | `keys`, `times`, `interval` |
| `ocr_read` | 读取文字到变量 | `region`, `variable`, `timeout` |
| `ocr_assert` | 断言文字存在/相等 | `region`, `contains`/`equals`, `timeout` |
| `ocr_click` | OCR 找到文字并点击 | `text`, `timeout` |
| `wait_text` | 等待 OCR 文字出现 | `text`, `timeout` |
| `screenshot` | 保存诊断截图 | `name`, `region` |
| `log` | 写运行日志 | `level`, `message` |
| `wait_for_user` | 暂停等用户确认（B 失败/C 回退） | `message`, `timeout` |

禁止：`exec`、`eval`、`subprocess`、任意 Python 导入、网络请求、文件读写（除模板/日志/截图白名单）。

## 7. 条件与失败

### 7.1 条件

第一版支持简单表达式：

- `"${var} contains 文本"`
- `"${var} == 值"`
- `"${config.allow_auto_consent}"`
- 复杂条件由计划层 `if` 处理。

### 7.2 失败策略

| 值 | 行为 |
| --- | --- |
| `pause` | 暂停整个队列，等用户处理 |
| `skip_account` | 当前账号标记失败，继续下一个 |
| `skip_step` | 跳过当前步骤（仅明确可忽略） |
| `stop` | 结束本次计划 |

默认：

- 密码框未回填/登录失败：`pause`，最多 1 次/轮。
- 页面导航失败：`retry` 1 次，仍失败 `skip_account`。
- 材料不足：`pause`。
- OCR 低置信度：`pause`，保存截图。
- 未知弹窗：`pause`，不点未知按钮。
- 协议变更/新条款：`pause`，不自动接受。

## 8. 协议代勾选

用户已明确允许程序代勾选登录协议。实现时仍需：

- 设置项 `allow_auto_consent` 默认 **false**（保护其他开源用户）；本机首次向导可开启。
- 只点击已知的复选框/“阅读并同意”按钮模板。
- 记录授权时间/协议版本到本地配置；协议文本/版本变化时暂停。
- 不点击未知弹窗的“同意/确定”。
- 日志记录“已按用户授权勾选协议”，不记录协议内容。

## 9. 校验与版本

Phase 1 提供 `scripts/validate_scenarios.py`：

- 解析 YAML；检查必填字段、重复 id、未知动作、模板路径。
- 检查脚本/计划引用是否存在、是否循环引用。
- 检查 `type_secret`/明文密码/验证码字段（必须为 0）。
- 检查计划是否引用已禁用/不兼容的脚本。
- 输出 `scenarios/report.json`；本地/CI 可运行。

版本规则：

- `version` 整数递增；`compat` 标赛季。
- 破坏性字段变更 -> 主版本 +1，提供迁移说明。
- 新赛季新增脚本/计划版本，不覆盖旧版；UI 可选择“稳定版/测试版”。

## 10. 执行语义

- 计划按节点顺序执行；`for_each` 串行。
- 每个脚本/步骤有超时；所有等待可取消。
- 暂停/结束 3 秒内生效。
- `click_image` 前校验目标窗口在前台；失焦暂停。
- `wait_password_filled` 只检查密码框是否有内容，不读取内容。
- `dry_run` 下所有输入动作只记录，不发送。
- 失败保存：计划/脚本/步骤 id、截图、OCR 文本、窗口信息、账号代号；不保存密码。
- 运行记录：开始/结束时间、结果、每节点耗时、重试次数、快照版本。

## 11. 与现有任务系统的关系

旧的 JSON 任务模型 `TaskProfile` 已在 v2.0 移除；YAML 计划层仅用于演练/设计，运行时主链是
`scenarios/scripts/official_launcher/login.yaml` + `delta_ops/flows/desktop.py`。新模型是：

- 原子脚本：YAML，可复用；
- 组合计划：YAML 树，引用脚本；
- 运行快照/运行记录；
- 触发器。

迁移：

1. Phase 1 新增脚本/计划引擎，不动旧任务系统。
2. Phase 2 用只读诊断验证。
3. Phase 3 起正式流程走新引擎；旧任务系统保留调试。
4. Phase 6 UI 增加“计划/脚本”选择与校验结果。
5. Phase 7 再评估是否移除旧任务系统。

## 12. 待确认

- 完整“退出→回登录页”流程（关闭启动器重开，还是点退出登录）。
- “制造”页真实布局/OCR 区域。
- 官方启动器是否能按 QQ 分别回填密码（方案 B 前置验证）。
- 计划层第一版是否需要 `if/repeat`，还是先线性 + `for_each`。
