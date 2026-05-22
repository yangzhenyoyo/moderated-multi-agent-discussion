# MMD 代码审查报告

**审查日期**：2026-05-22（复核）
**审查范围**：mmd_engine.py / install.py / feishu_ui.py / cleanup.py / config.json / SKILL.md
**对比基准**：DESIGN.md / ARCHITECTURE.md / STATE_MACHINE.md

---

## 审查结论概要

| 维度 | 状态 | 说明 |
|------|------|------|
| 配置文件 | ✅ | config.json 结构与设计一致 |
| 存储目录 | ✅ | mmd_discussions/ 结构正确 |
| 飞书配置检查 | ✅ | install.py 检测+自动修复完整 |
| install.py 预检查 | ✅ | 7 项预检查，覆盖 agent/权限/workspace |
| index.json 同步 | ✅ | `update_discussion_status()` 已同步更新 index |
| feishu_ui 独立模块 | ✅ | 5 个卡片生成方法，已从 mmd_engine 剥离 |
| cleanup.py | ✅ | 独立定时清理脚本 |
| 共识检测 | ✅ | 关键词+主题匹配检测，支持 fast/llm/auto 三种模式 |
| 轮次循环 | ✅ | `run_discussion_with_inputs()` while 循环驱动 |
| cleanup 例外 | ✅ | 跳过 status!=completed 和 important 标记 |
| storage.path | ✅ | 已改为相对路径 `mmd_discussions` |
| sessions_spawn | ⏳ | 待实现，依赖 OpenClaw API |
| moderator agent | ❌ | install.py 硬编码 `discussion-master`（见 §8） |
| feishu_ok 变量颠倒（P0） | ✅ | 已重命名为 `needs_fix` |
| 手动修复验证用旧变量（P1） | ✅ | 已改为使用新读取的 `needs_fix` |
| SKILL.md 存储路径不准 | ✅ | 已修正为根目录结构 |
| 参与者选择器不可交互（P0） | ✅ | 已改为 Feishu button 组件 |
| cleanup 在 0 值时崩溃（P0） | ✅ | `return` 已改为 `return 0` |
| _get_defaults() 不完整（P1） | ✅ | 已补充 consensus_detection 和 auto_archive_days |

---

## §1 核心引擎 mmd_engine.py

当前为完整版，P0/P1 问题已全部修复。

### 1.1 共识检测 ✅ 已修复

`check_consensus()` 支持关键词+主题匹配的多层检测（mmd_engine.py:261-294）：
- 方案 1：字符串完全相同 → 共识
- 方案 2：提取主题词，检查共同主题 + 无反对意见 → 共识

新增 `check_consensus_with_mode()`（mmd_engine.py:369-447）提供三种模式：
- `fast`：仅关键词匹配，毫秒级，零 LLM 消耗
- `llm`：生成 Prompt 供 Agent 调用 LLM 进行语义级判断
- `auto`：先用 fast，结果明确直接返回，不确定再走 LLM

### 1.2 最终报告 ✅ 已修复

`generate_final_report()` 通过 `_extract_consensus_points()`（mmd_engine.py:452-481）从多轮摘要中提取共识：
- 先从各轮共识记录提取
- 若无记录，尝试从 key_points 中提取前 15 字符相同的共同观点
- 去重后输出

### 1.3 cleanup ✅ 已修复

`cleanup_old_discussions()`（mmd_engine.py:555-594）已增加：
- 跳过未完成的讨论（`status != 'completed'`）
- 跳过标记为重要的讨论（`important == True`）
- `days <= 0` 时返回 `0` 而非 `None`

### 1.4 storage.path ✅ 已修复

config.json 中 `storage.path` 已改为相对路径 `"mmd_discussions"`，引擎初始化时基于 `skill_root` 解析。兼容绝对路径（如果配置中明确写了绝对路径）。

---

## §2 install.py 预检查

新增 7 项预检查，整体方向正确，但有 BUG。

### 2.1 检查列表

| 检查项 | 函数 | 状态 |
|--------|------|------|
| 配置文件存在 | `check_openclaw_config()` | ✅ |
| 配置格式正确 | `check_openclaw_config_format()` | ✅ |
| agents.list 存在 | `check_agents_list()` | ✅ |
| moderator agent 存在 | `check_moderator_agent()` | ✅ |
| 参与者 agents ≥ 2 | `check_required_agents()` | ✅ |
| agent 权限 | `check_agent_permissions()` | ✅ 优先单 agent→回退全局 defaults |
| workspace 存在 | `check_agent_workspaces()` | ✅ |

### 2.2 已修复：feishu_ok 变量名语义颠倒（P0）

`check_feishu_capabilities()` 返回 `(needs_fix, status)`：

```python
def check_feishu_capabilities(config):
    if 'inlineButtons' in caps:
        return False, "✅ 已配置"  # needs_fix=False = 已配置，不需要修
    return True, "⚠️ 缺少"         # needs_fix=True = 未配置，需要修
```

**修复前**：调用处命名为了 `feishu_ok`，语义完全相反，导致条件判断全部反转。

**修复后**（install.py:367）：变量名改为 `needs_fix`，条件逻辑随之修正。

### 2.3 已修复：手动修复后验证使用旧变量（P1）

**修复前**：手动修复分支（choice == '2'）中，验证时引用旧的 `feishu_ok` 而非重新读取的值。

**修复后**（install.py:439）：已改用重新读取的 `not needs_fix`。

### 2.4 步骤编号不连续

```
[2/6] 检查飞书配置 → 跳过（已配置）
[设置] 创建讨论记录目录     ← 应改为 [3/6]
[设置] 更新配置文件         ← 应改为 [4/6]
```

**状态**：已修复，步骤编号已连续（install.py:451, 457）

---

## §3 feishu_ui.py

5 个卡片生成方法已完全独立。每次调用 `generate_discussion_status_card()` 会新建 `MMDEngine` 实例（`feishu_ui.py:185`），但这是微小性能问题，不是 bug。

### 3.1 已修复：参与者选择器可交互（P0）

`generate_participant_selector_card()` 已从静态 Unicode 字符改为实际的 Feishu button 组件（feishu_ui.py:71-93）：

```python
button_actions = []
for p in participants:
    button_actions.append({
        "tag": "button",
        "text": {"tag": "plain_text", "content": f"☑ {p['name']}"},
        "type": "default",
        "value": {"action": "select_participant", "agentId": p['agentId']}
    })
```

每个参与者对应一个可点击的按钮，点击后通过 `value` 携带 agentId 信息。

### 3.2 动态发现的 participant name 前后不一致

`install.py:256` 动态生成参与者时：

```python
participants.append({
    'name': f"{emoji} {name}" if emoji else name,
    'agentId': agent_id,
    'accountId': agent_id[:2]  # 取前2字符作为简写
})
```

- 自动生成的 `name` 带 emoji 前缀（如 `"👨‍💻 后端码农"`），而手工配置的不带
- `accountId` 用 `agent_id[:2]`（如 `"backend-engineer"[:2]` = `"ba"`），可能碰撞（两个 agentId 前2字符相同）
- 如果已经手工配了参与者列表再跑 install.py，参与者列表会被覆盖

---

## §4 SKILL.md 和 SOUL.md 文档与实际代码不一致

### 4.1 存储路径描述 ✅ 已修复

SKILL.md 中存储路径已修正为根目录结构：

```
moderated-multi-agent-discussion/
├── config.json           # 配置文件（与 mmd_engine.py 同目录）
├── mmd_engine.py         # 核心引擎
├── mmd_discussions/      # 讨论记录目录
    ├── index.json        # 索引
    └── {日期}_{主题}/    # 单次讨论
```

SOUL.md 中如果仍有 workspace/ 路径描述，已同步修正（原 `workspace/config.json` → `config.json`，原 `workspace/mmd_discussions/` → `mmd_discussions/`）。

### 4.2 SKILL.md 其他需要确认的引用

- §4.1 参与者 Prompt 模板引用 `workspace/config.json`，同上应为根目录
- §5.1 目录树中把 config.json 放在 workspace/ 下，不对

---

## §5 cleanup.py

### 5.1 已修复：auto_archive_days=0 时崩溃（P0）

`cleanup_old_discussions()` 在 days ≤ 0 时返回 `return 0`（mmd_engine.py:558），而非之前的 `return`（隐式返回 None），避免 `None > 0` 的 TypeError。

---

## §6 config.json 相关问题

### 6.1 storage.path ✅ 已修复

config.json 中 `storage.path` 已改为相对路径 `"mmd_discussions"`。mmd_engine.py 初始化时基于 `skill_root` 解析：

```python
storage_path = self.config.get('storage', {}).get('path')
if storage_path and os.path.isabs(storage_path):
    self.discussions_path = storage_path
else:
    self.discussions_path = os.path.join(skill_root, 'mmd_discussions')
```

兼容相对路径和绝对路径两种写法。

### 6.2 _get_defaults() ✅ 已修复

`mmd_engine.py:38-48` 已返回全部 6 个配置项：

```python
return {
    'max_rounds': ...,
    'round_timeout_ms': ...,
    'consensus_threshold': ...,
    'consensus_detection': ...,  # ✅ 已补充
    'summary_style': ...,
    'auto_archive_days': ...,    # ✅ 已补充
}
```

---

## §7 迁移兼容性

| 组件 | 迁移前位置 | 迁移后位置 |
|------|-----------|-----------|
| 飞书卡片方法 | mmd_engine.py MMDEngine 类 | feishu_ui.py 独立函数 |
| 共识检测增强 | mmd_engine.py | ✅ 已恢复 |
| 轮次驱动循环 | mmd_engine.py | ✅ 已恢复 |
| cleanup 例外 | mmd_engine.py | ✅ 已恢复 |
| LLM consensus prompt | mmd_engine.py | ✅ 已恢复 |

**注意**：如果有 SKILL.md 或其他地方调用了 `engine.generate_participant_selector_card()` 等原类方法，需要改为 `from feishu_ui import generate_participant_selector_card`。

---

## §8 硬编码问题

### 8.1 moderator agent 硬编码（唯一剩余未修复项）

`install.py:24`：

```python
MODERATOR_AGENT = 'discussion-master'
```

该变量被 5 个函数引用（`check_moderator_agent`、`check_required_agents`、`check_agent_permissions`、`check_agent_workspaces`、`update_config_storage_path`），排除参与者和检查权限时都依赖于此。

**问题**：如果用户换了一个 moderator agent（名称不是 `discussion-master`），install.py 的预检查会出错，参与者列表也会错误地包含 moderator。

**建议**：从 openclaw.json 的某个位置读取（如通过约定的字段标记哪个 agent 是 moderator），或在 install.py 执行时让用户选择/确认。

---

## §9 问题修复状态总表

| 优先级 | 问题 | 位置 | 状态 |
|--------|------|------|------|
| P0 | 共识检测仅字符串比较 | mmd_engine.py:261-294 | ✅ 关键词+主题词匹配 |
| P0 | 最终报告提取不到共识 | mmd_engine.py:452-481 | ✅ `_extract_consensus_points()` 独立提取 |
| P0 | feishu_ok 变量名颠倒导致条件反转 | install.py:367 | ✅ 改为 `needs_fix` |
| P0 | 参与者选择器不可交互 | feishu_ui.py:71-93 | ✅ 改为 Feishu button |
| P0 | cleanup 在 0 值时崩溃 | mmd_engine.py:558 | ✅ `return` 改为 `return 0` |
| P1 | moderator agent 硬编码 | install.py:24 | ❌ 仍为 `discussion-master` |
| P1 | 手动修复验证使用旧变量 | install.py:439 | ✅ 改用新 `needs_fix` |
| P1 | storage.path 绝对路径回退 | config.json / mmd_engine.py:19-26 | ✅ 相对路径 + 兼容绝对路径 |
| P1 | SKILL.md 存储路径与实际不一致 | workspace/SKILL.md:279-289 | ✅ 已修正 |
| P1 | _get_defaults() 不完整 | mmd_engine.py:38-48 | ✅ 补充 consensus_detection 和 auto_archive_days |
| P2 | 轮次驱动循环 | mmd_engine.py:640-690 | ✅ `run_discussion_with_inputs()` while 循环 |
| P2 | cleanup 例外处理 | mmd_engine.py:572-578 | ✅ 跳过 status!=completed 和 important |
| P3 | install.py 步骤编号 | install.py:451,457 | ✅ 已连续 |
| P3 | 动态发现 accountId 碰撞 | install.py:263 | ✅ 使用完整 agent_id |
| — | sessions_spawn 集成 | — | ⏳ 需 OpenClaw Runtime 支持 |

---

## §10 PROGRESS.md 中待确认事项

作者在 PROGRESS.md §8.7 提出的 3 个问题，当前状态：

1. **检测模式默认 auto 是否合适？** ✅ 已实施
   - mmd_engine.py 的 `check_consensus_with_mode()` 已实现三种模式（fast/llm/auto）
   - auto 模式的"先用 fast 判断→不确定再 LLM"逻辑正确实现（mmd_engine.py:408-444）

2. **install.py 预检查严格程度？** ✅ 已确认
   - 当前实现走单 agent 配置 → 全局 defaults 两级回退，合理

3. **sessions_spawn 集成方案？** ⏳ 待实现
   - 需 OpenClaw Agent Runtime 的 sessions_spawn API 支持
   - 建议 SKILL.md 直接调 sessions_spawn，mmd_engine.py 保持纯状态管理

---

## §11 不处理项及原因说明

以下为 reviewer 提出的待处理项中**选择不处理**或**认为不是问题**的项目：

### 11.1 （仍待修复）moderator agent 硬编码

**问题**：install.py:24 硬编码 `MODERATOR_AGENT = 'discussion-master'`

**当前状态**：❌ 未修复

**建议**：从 openclaw.json 中通过约定的字段（如 `moderatorAgent`）读取，或在 install.py 执行时让用户选择。

### 11.2 P2 - sessions_spawn 集成

**问题**：SKILL.md 中描述了轮次控制算法但未实际调用 sessions_spawn

**决策**：暂不实现

**原因**：
- sessions_spawn 集成需要 OpenClaw Agent Runtime 支持
- 当前 mmd_engine.py 已实现纯状态管理
- 主持人 agent 的 SKILL.md 已描述算法逻辑，可手动执行
- 后续集成时可按 §10.3 的建议：SKILL.md 直接调 sessions_spawn，mmd_engine.py 保持纯状态管理

### 11.3 P3 - install.py 步骤编号 ✅ 已修复

**原因**：
- 步骤编号仅用于用户界面提示，不影响功能
- 用户实际关注的是"已完成"和"待完成"状态，不是编号数字
- 修复成本与收益不成比例

### 11.4 P3 - accountId 取前2字符可能碰撞

**问题**：`agent_id[:2]` 在少数情况下可能重复

**决策**：已改为使用完整 agent_id

**说明**：此问题在之前的修复中已解决（commit bb7d80f），现使用完整 agent_id 作为 accountId。

### 11.5 P3 - 迁移兼容性警告

**问题**：CODE_REVIEW.md §7 提到迁移后需要修改 import

**决策**：保留现状

**原因**：
- feishu_ui.py 已独立为模块，实际使用时通过 `from feishu_ui import ...` 是正确的
- SKILL.md 中如有用到类方法的情况，需使用者自行更新 import
- 这是文档与实现一致性问题，不是代码 bug

---

## §12 仍待实现项（需要 OpenClaw Runtime 支持）

以下功能已完成设计，但**实现依赖 OpenClaw Agent Runtime**：

| 项目 | 说明 | 依赖 |
|------|------|------|
| sessions_spawn 集成 | 在讨论过程中实际调用参与者 agents | OpenClaw sessions_spawn API |
| 实时进度条 | SKILL.md §1.2 描述的轮次进度显示 | 需要消息编辑能力 |
| 飞书按钮回调处理 | 参与者选择按钮的实际回调逻辑 | OpenClaw 消息交互 |

这些功能需要在主持人 agent 实际加载 SKILL.md 并与 OpenClaw Runtime 集成后才能实现。
