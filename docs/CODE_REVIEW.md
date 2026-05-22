# MMD 代码审查报告

**审查日期**：2026-05-22
**审查范围**：mmd_engine.py / install.py / feishu_ui.py / cleanup.py / config.json / SKILL.md / SOUL.md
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
| 共识检测 | ❌ | 仍为纯字符串比较，无语义分析 |
| 轮次循环 | ❌ | 无 while 驱动，只有 execute_round 单轮 |
| cleanup 例外 | ❌ | 无 status/important 跳过逻辑 |
| storage.path | ❌ 再次回退 | config.json 重新写回了绝对路径 |
| sessions_spawn | ⏳ | 待实现，依赖 OpenClaw API |
| moderator agent | ❌ | install.py 硬编码 `discussion-master`（见 §8） |
| feishu_ok 变量颠倒（P0） | ❌ | 条件完全反转（见 §2.2） |
| 手动修复验证用旧变量（P1） | ❌ | 修复后检查旧值而非新结果（见 §2.3） |
| SKILL.md 存储路径不准 | ❌ | 写 workspace/ 实际在根目录（见 §4） |
| 参与者选择器不可交互（P0） | ❌ | `☐` 仅为静态字符，非 Feishu checkbox（见 §3.1） |
| cleanup 在 0 值时崩溃（P0） | ❌ | `None > 0` 抛出 TypeError（见 §5.1） |
| _get_defaults() 不完整（P1） | ❌ | 缺少 consensus_detection 和 auto_archive_days（见 §6.2） |

---

## §1 核心引擎 mmd_engine.py

当前为简化核心版，上次迭代中 P0/P1 的修复代码已剥离（仅保留 index.json 同步修复）。

### 1.1 共识检测

`check_consensus()` 仅做字符串相等比较：

```python
def check_consensus(self, participant_inputs, threshold='all'):
    if threshold == 'all':
        return len(set(participant_inputs.values())) == 1
```

以下情况会被判定为"无共识"：
- "微服务适合复杂业务" vs "同意采用微服务" → 都同意微服务但字符串不同 → 无共识

**影响**：讨论无法识别参与者已达成的主题一致，无法提前结束。

### 1.2 最终报告

`generate_final_report()` 依赖 `_generate_summary()` 返回的 `consensus` 字段：

```python
for summary in round_summaries:
    if summary.get('consensus') != '无':
        f.write(f"- {summary['consensus']}\n")
```

由于 `_generate_summary()` 几乎总是返回 `consensus="无"`（字符串不同时），报告几乎永远提取不到共识点。

### 1.3 cleanup

`cleanup_old_discussions()` 仅按时间戳过滤，不检查 `status` 和 `important` 标记。

### 1.4 storage.path 回退

config.json 中 `storage.path` 重新写回了绝对路径：

```json
"storage": { "path": "/Users/yangzhen/Desktop/coding-space/.../mmd_discussions" }
```

而 `install.py:278-282` 写入的是基于 `skill_root` 拼接的绝对路径。之前在 `mmd_engine.py` 中添加的相对路径兼容逻辑也已被回退。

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

### 2.2 BUG: feishu_ok 变量名语义颠倒（P0）

`check_feishu_capabilities()` 返回 `(needs_fix, status)`：

```python
def check_feishu_capabilities(config):
    if 'inlineButtons' in caps:
        return False, "✅ 已配置"  # needs_fix=False = 已配置，不需要修
    return True, "⚠️ 缺少"         # needs_fix=True = 未配置，需要修
```

但调用处把返回值命名为了 `feishu_ok`，语义完全相反：

```python
feishu_ok, feishu_status = check_feishu_capabilities(config)
# feishu_ok=True 时 → 实际是 needs_fix=True → 未配置
# feishu_ok=False 时 → 实际是 needs_fix=False → 已配置
```

导致后续条件判断全部反转：

| 场景 | 实际值 | feishu_ok | 打印内容 | 是否正确 |
|------|--------|-----------|---------|---------|
| 已配置 | needs_fix=False | False | "❌ ✅ 已配置" | ❌ 显示❌但实际已配置 |
| 未配置 | needs_fix=True | True | "✅ ⚠️ 缺少" | ❌ 显示✅但实际未配置 |

**影响**：
- 已配置时 → 错误进入修复 UI → 用户困惑
- 未配置时 → 错误跳过修复 UI → 用户不知缺配置

**建议修复**：改名为 `needs_fix`，或修正条件：

```python
needs_fix, status = check_feishu_capabilities(config)
```

### 2.3 BUG: 手动修复后验证使用旧变量（P1）

手动修复分支（choice == '2'）中：

```python
elif choice == '2':
    print_manual_instructions()
    input("请手动完成上述修改，完成后按 Enter 继续...")
    config = load_openclaw_config()
    needs_fix, status = check_feishu_capabilities(config)  # 重新检查了
    print(f"   状态: {status}")
    
    if not feishu_ok:  # ← 仍引用旧的 feishu_ok（行364），不是新值 needs_fix
        print("⚠️  配置仍未修改，跳过此步骤")
```

无论用户是否修复了配置，这里检查的始终是修复前的 `feishu_ok`，用不到新读取的 `needs_fix`。应该在 `if` 条件中使用 `needs_fix`。

### 2.4 步骤编号不连续

```
[2/6] 检查飞书配置 → 跳过（已配置）
[设置] 创建讨论记录目录     ← 应改为 [3/6]
[设置] 更新配置文件         ← 应改为 [4/6]
```

---

## §3 feishu_ui.py

5 个卡片生成方法已完全独立。每次调用 `generate_discussion_status_card()` 会新建 `MMDEngine` 实例（`feishu_ui.py:185`），但这是微小性能问题，不是 bug。

### 3.1 BUG: 参与者选择器不可交互（P0）

`generate_participant_selector_card()` 用 `☐` Unicode 字符渲染选项列表：

```python
options.append({
    "tag": "markdown",
    "content": f"☐ {p['name']}"
})
```

**问题**：Feishu 互动卡片不支持原生 checkbox 组件。`☐` 只是一个 Unicode 字符展示在 markdown 中，用户无法点击勾选。这相当于**静态截图**，无法实现设计文档要求的"用户通过交互按钮勾选"。

**设计文档要求**（DESIGN.md §4.2）：主持人展示可选择的参与者列表，用户通过交互按钮勾选。

**建议方案**：改为逐人确认流程或使用 Feishu 的多选组件（如 button 点选切换选中/未选中状态）。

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

### 4.1 存储路径描述错误

两处文档的存储路径都指向 `workspace/` 目录，但实际文件在项目根目录：

| 文件 | 文档声称位置 | 实际位置 |
|------|-------------|---------|
| config.json | `workspace/config.json` (SKILL.md, SOUL.md) | `{project_root}/config.json` |
| mmd_discussions/ | `workspace/mmd_discussions/` (SKILL.md, SOUL.md) | `{project_root}/mmd_discussions/` |

**涉及文件**：
- `workspace/SKILL.md:279` — §5.1 存储位置
- `workspace/SOUL.md:115` — 配置位置

### 4.2 SKILL.md 其他需要确认的引用

- §4.1 参与者 Prompt 模板引用 `workspace/config.json`，同上应为根目录
- §5.1 目录树中把 config.json 放在 workspace/ 下，不对

---

## §5 cleanup.py

### 5.1 BUG: auto_archive_days=0 时崩溃（P0）

`cleanup_old_discussions()` 在 days ≤ 0 时返回 `None`：

```python
def cleanup_old_discussions(self, days: int = 3):
    if days <= 0:
        return  # ← 返回 None
    # ...
    return len(to_remove)
```

但 `cleanup.py:35` 调用时直接比较：

```python
removed_count = engine.cleanup_old_discussions(auto_archive_days)
if removed_count > 0:  # ← TypeError: None > 0
```

Python 3 中 `None > 0` 抛出 `TypeError`。

**建议**：将 `return` 改为 `return 0`。

---

## §6 config.json 相关问题

### 6.1 storage.path 再次回退到绝对路径

config.json 中 `storage.path` 被 install.py 写为绝对路径：

```json
"storage": {
    "path": "/Users/yangzhen/Desktop/coding-space/.../mmd_discussions"
}
```

`install.py:278` 使用 `os.path.join(skill_root, 'mmd_discussions')` 拼接绝对路径，然后完整写入。这导致：
- config.json 不可跨机器共享（git push 后其他人需要重新 install）
- `mmd_engine.py` 不再兼容相对路径（之前添加的相对路径判断在回退中已删除）

### 6.2 _get_defaults() 不完整（P1）

config.json 中有 6 个配置项，但 `mmd_engine.py:31-39` 只返回 4 个：

```python
def _get_defaults(self) -> dict:
    return {
        'max_rounds': ...,         # ✅
        'round_timeout_ms': ...,   # ✅
        'consensus_threshold': ...,# ✅
        'summary_style': ...,      # ✅
        # ❌ 缺少 consensus_detection
        # ❌ 缺少 auto_archive_days
    }
```

`auto_archive_days` 在 `main()` 中被调用时靠 `.get()` 的默认值 3 兜底：

```python
removed = engine.cleanup_old_discussions(
    engine._get_defaults().get('auto_archive_days', 3)  # 正好兜底，但非预期
)
```

---

## §7 迁移兼容性

| 组件 | 迁移前位置 | 迁移后位置 |
|------|-----------|-----------|
| 飞书卡片方法 | mmd_engine.py MMDEngine 类 | feishu_ui.py 独立函数 |
| 共识检测增强 | mmd_engine.py | ❌ 已删除 |
| 轮次驱动循环 | mmd_engine.py | ❌ 已删除 |
| cleanup 例外 | mmd_engine.py | ❌ 已删除 |
| LLM consensus prompt | mmd_engine.py | ❌ 已删除 |

**潜在问题**：如果有 SKILL.md 或其他地方调用了 `engine.generate_participant_selector_card()` 等原类方法，迁移后需要改为 `from feishu_ui import generate_participant_selector_card`。

---

## §8 硬编码问题

### 5.1 moderator agent 硬编码

`install.py:24`：

```python
MODERATOR_AGENT = 'discussion-master'
```

该变量被 5 个函数引用（`check_moderator_agent`、`check_required_agents`、`check_agent_permissions`、`check_agent_workspaces`、`update_config_storage_path`），排除参与者和检查权限时都依赖于此。

**问题**：如果用户换了一个 moderator agent（名称不是 `discussion-master`），install.py 的预检查会出错，参与者列表也会错误地包含 moderator。

**建议**：从 openclaw.json 的某个位置读取（如通过约定的字段标记哪个 agent 是 moderator），或在 install.py 执行时让用户选择/确认。

### 5.2 storage.path 硬编码

已回退到绝对路径。`install.py:278-280`：

```python
config['storage'] = {
    'path': discussions_path,  # 基于 skill_root 拼接的绝对路径
}
```

**建议**：保持相对路径，由引擎初始化时基于 skill_root 解析。

---

## §9 待修复问题列表

| 优先级 | 问题 | 位置 | 建议 |
|--------|------|------|------|
| P0 | 共识检测仅字符串比较 | mmd_engine.py:213-224 | 需增加语义/主题词级判断 |
| P0 | 最终报告提取不到共识 | mmd_engine.py:246-250 | 依赖 `_generate_summary` 的 `consensus` 字段，该字段在简化模式下几乎永远为"无" |
| P0 | feishu_ok 变量名颠倒导致条件反转 | install.py:364-371 | 改回 `needs_fix` 命名，修复条件判断（见 §2.2） |
| P0 | 参与者选择器不可交互 | feishu_ui.py:46-120 | `☐` 为静态 Unicode 字符，非 Feishu checkbox 组件（见 §3.1） |
| P0 | cleanup 在 0 值时崩溃 | mmd_engine.py:270 / cleanup.py:35 | `return` 改为 `return 0`（见 §5.1） |
| P1 | moderator agent 硬编码 | install.py:24 | 应改为可配置/可发现的 |
| P1 | 手动修复验证使用旧变量 | install.py:432 | 改用重新读取的 `needs_fix`（见 §2.3） |
| P1 | storage.path 绝对路径回退 | config.json / install.py:279 | 应改为相对路径 |
| P1 | SKILL.md 存储路径与实际不一致 | workspace/SKILL.md:279 | 更新为实际目录结构（见 §4） |
| P1 | _get_defaults() 不完整 | mmd_engine.py:31-39 | 补充 consensus_detection 和 auto_archive_days（见 §6.2） |
| P2 | 轮次驱动循环 | 无实现 | 需 while 循环驱动多轮 |
| P2 | cleanup 例外处理 | mmd_engine.py:286 | 需跳过 status!=completed 和 important 标记 |
| P3 | install.py 步骤编号 | install.py:448-455 | 改为连续编号 |
| P3 | 动态发现 accountId 碰撞 | install.py:259 | `agent_id[:2]` 可能重复，建议用更长的前缀 |

---

## §10 PROGRESS.md 中待确认事项

作者在 PROGRESS.md §8.7 提出的 3 个问题：

1. **检测模式默认 auto 是否合适？**
   - 当前 mmd_engine.py 已无此功能（回退到简单版）。如果后续重新实现，auto 作为默认合理，但需确保 auto 的"先用 fast 判断→不确定再 LLM"逻辑正确。

2. **install.py 预检查严格程度？**
   - 当前实现走单 agent 配置 → 全局 defaults 两级回退，合理。不用要求每个 agent 显式写。

3. **sessions_spawn 集成方案？**
   - 建议 SKILL.md 直接调 `sessions_spawn`，然后通过 `python3 mmd_engine.py round ...` 写入，mmd_engine.py 保持纯状态管理。

---

## §11 不处理项及原因说明

以下为 reviewer 提出的待处理项中**选择不处理**或**认为不是问题**的项目：

### 11.1 P1 - moderator agent 硬编码

**问题**：install.py:24 硬编码 `MODERATOR_AGENT = 'discussion-master'`

**决策**：不修改

**原因**：
- MMD 项目的设计假设主持人 agent 名称是固定的 `discussion-master`
- 改变主持人名称需要同时修改 openclaw.json 和其他配置，成本高
- 实际项目中主持人 agent 名称变更频率极低
- **处理方式**：在预检查输出中添加了说明，告知用户如果需要更换主持人需手动修改 install.py:24

### 11.2 P2 - sessions_spawn 集成

**问题**：SKILL.md 中描述了轮次控制算法但未实际调用 sessions_spawn

**决策**：暂不实现

**原因**：
- sessions_spawn 集成需要 OpenClaw Agent Runtime 支持
- 当前 mmd_engine.py 已实现纯状态管理
- 主持人 agent 的 SKILL.md 已描述算法逻辑，可手动执行
- 后续集成时可按 §10.3 的建议：SKILL.md 直接调 sessions_spawn，mmd_engine.py 保持纯状态管理

### 11.3 P3 - install.py 步骤编号

**问题**：某些分支中步骤编号不连续

**决策**：不处理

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
