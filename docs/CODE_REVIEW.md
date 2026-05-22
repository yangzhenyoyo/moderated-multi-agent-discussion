# MMD 代码审查报告

**审查日期**：2026-05-22
**审查范围**：mmd_engine.py / install.py / config.json / SKILL.md / SOUL.md
**对比基准**：DESIGN.md / ARCHITECTURE.md / STATE_MACHINE.md

---

## 审查结论概要

| 维度 | 状态 |
|------|------|
| 配置文件结构 | ✅ 与设计一致 |
| 存储目录结构 | ✅ 与设计一致 |
| 飞书配置检查 | ✅ 实现完整 |
| 共识检测 | ❌ 仅字符串比较，缺乏语义 |
| 轮次循环驱动 | ❌ 未实现 while 循环 |
| 参与者选择器 | ❌ 未实现飞书交互 |
| cleanup 例外处理 | ❌ 未跳过活跃/重要讨论 |
| sessions_spawn 集成 | ⏳ 设计已列为待实现 |
| 最终报告共识提取 | ⚠️ 逻辑断裂，需确认 |

---

## P0 - 严重缺陷

### 1. 共识检测仅做字符串相等比较

**位置**：`mmd_engine.py:166-184` `_generate_summary()`、`mmd_engine.py:188-208` `check_consensus()`

**设计文档要求**（DESIGN.md §4.4）：主持人负责检测共识达成，语义级别判断所有人观点是否一致。

**当前实现**：

```python
def _generate_summary(self, participant_inputs):
    unique_contents = set(participant_inputs.values())
    if len(unique_contents) == 1:
        consensus = list(unique_contents)[0][:100]
    else:
        consensus = "无"
```

```python
def check_consensus(self, participant_inputs, threshold='all'):
    if threshold == 'all':
        return len(set(participant_inputs.values())) == 1
```

**问题**：纯 `set()` 字符串相等比较。以下两句会被判定为"无共识"：
- "微服务架构适合复杂业务，建议采用Spring Cloud"
- "同意采用微服务，但需要考虑前端部署复杂度"

两句都同意微服务架构，只是视角不同，但字符串不同 → 共识检测失败。

**影响**：讨论过程中主持人无法识别参与者已达成的主题一致，始终判定为分歧，导致讨论无法提前结束。

**建议修复**：
- 短期：基于关键词/主题做匹配（如检测到双方都提及"微服务"且在同意语境）
- 长期：集成 LLM 调用做语义级 consensus 判断（DESIGN.md 已标注为待实现）

---

### 2. 最终报告共识提取逻辑断裂

**位置**：`mmd_engine.py:213-247` `generate_final_report()`

**当前实现**：

```python
for summary in round_summaries:
    if summary.get('consensus') != '无':
        f.write(f"- {summary['consensus']}\n")
```

**问题**：在当前的简化模式下，`_generate_summary()` 几乎总是返回 `consensus: "无"`。这意味着 `generate_final_report()` 永远无法提取到任何共识点，最终报告的"已达成共识"部分将永远为空（或仅显示"无"）。

**测试验证**：产出文件 `report_final.md` 中显示了"采用微服务架构"作为共识点，但这与当前代码逻辑矛盾。需确认该报告是否通过其他路径生成（如手动编辑），并修复提取逻辑。

**建议修复**：`generate_final_report()` 不应依赖 `_generate_summary()` 的 `consensus` 字段，而应直接对 `participant_inputs` 做主题级聚合分析（或 LLM 总结），提取真正的共识。

---

## P1 - 设计文档明确要求但未实现

### 3. 轮次循环未实现

**位置**：`mmd_engine.py` 整体

**设计文档要求**（DESIGN.md §4.3）：

```
每轮：
1. 主持人输出上轮摘要 + 本轮问题
2. 参与者串行发言（sessions_spawn）
3. 主持人整合 → 更新共识
4. 检测共识达成 → 提前结束
5. 检查是否达到最大轮数
6. 未结束 → 进入下一轮
```

**当前实现**：`mmd_engine.py` 只有 `execute_round()` 单轮执行方法，没有 `while(not consensus and current_round < max_rounds)` 的驱动循环。`main()` CLI 只支持单轮执行。

**建议修复**：新增 `run_discussion(discussion_id)` 方法：

```python
def run_discussion(self, discussion_id: str):
    meta = self._load_meta(discussion_id)
    round_summaries = []
    while (meta['current_round'] < meta['max_rounds']
           and not meta['consensus_reached']):
        meta['current_round'] += 1
        # 收集参与者输入（sessions_spawn）
        participant_inputs = self._collect_inputs(discussion_id)
        # 执行轮次
        summary = self.execute_round(discussion_id, meta['current_round'], participant_inputs)
        round_summaries.append(summary)
        # 检测共识
        meta['consensus_reached'] = self.check_consensus(participant_inputs, ...)
        self.update_discussion_status(...)
    return self.generate_final_report(discussion_id, round_summaries)
```

---

### 4. cleanup 未跳过活跃/重要讨论

**位置**：`mmd_engine.py:271-301` `cleanup_old_discussions()`

**设计文档要求**（DESIGN.md §5.2）：

```
例外：
- 正在进行的讨论：永久保留直到显式结束
- 用户标记「重要」：跳过删除
```

**当前实现**：只按创建时间戳过滤，不做任何例外检查：

```python
def cleanup_old_discussions(self, days: int = 3):
    cutoff = datetime.now().timestamp() - days * 86400
    for d in index['discussions']:
        created = datetime.fromisoformat(d['created']).timestamp()
        if created < cutoff:
            to_remove.append(d['id'])
```

**建议修复**：增加两个例外跳过错失条件：
- `d['status']` 不是 `'completed'` → 跳过（正在进行的讨论）
- `d.get('important')` 为 `True` → 跳过

---

## P2 - 已规划但未实现（设计文档标注为待实现）

### 5. sessions_spawn 集成缺失

**设计文档要求**（DESIGN.md §4.3 + §10）：通过 OpenClaw Agent Runtime 的 `sessions_spawn` 启动参与者 subagent。

**当前实现**：`mmd_engine.py` 只是纯 Python 本地执行模块，没有集成 OpenClaw API。参与者输入通过 CLI 参数传入，而非 Agent 调度。

**依赖**：需要 OpenClaw Agent Runtime 的 sessions_spawn API 接入。这属于 Agent 层面的集成，不是纯 Python 代码改动。

---

### 6. 飞书 inlineButtons 参与者选择器未实现

**设计文档要求**（DESIGN.md §4.2）：主持人展示可选择的参与者列表，用户通过飞书 inlineButtons 交互式勾选。

**SKILL.md 中描述的 UI 原型**：

```
请选择参与讨论的专家（可多选）：
☐ 后端码农  ☐ 前端码农  ☐ 需求分析大师
☐ 产品经理  ☐ 项目经理  ☐ 测试大师
☐ 老马
已选：0人  |  [确认发起]  [取消]
```

**当前实现**：`create_discussion()` 直接接收 `participant_ids` 参数，无交互式选择。

---

### 7. config.json storage.path 使用绝对路径

**位置**：`config.json` + `install.py:147-150`

**问题**：

```json
{
  "storage": {
    "path": "/Users/yangzhen/Desktop/coding-space/moderated-multi-agent-discussion/mmd_discussions",
    "format": "structured"
  }
}
```

存储路径用了硬编码绝对路径，在另一台机器上无法直接使用。而 `mmd_engine.py:18-19` 使用 `skill_root` 作为基准：

```python
self.discussions_path = self.config.get('storage', {}).get('path',
    os.path.join(skill_root, 'mmd_discussions'))
```

**建议修复**：将 `storage.path` 改为相对路径（相对于 skill_root），或在引擎初始化时始终以 `skill_root` 为基准计算。

---

## 测试结果复核记录

### 测试用例

- 讨论主题：微服务架构选型
- 参与者：后端码农、前端码农
- 测试命令：`python3 mmd_engine.py create / round / status`

### 执行路径

| 步骤 | 实际发生 | 状态 |
|------|---------|------|
| create | 创建目录、meta.json、transcript_full.md、更新 index | ✅ current_round: 0 → initialized |
| round 1 | 追加 transcript、生成 summary、更新 status 为 active | ✅ current_round: 1 → active |
| finalize | 生成 report_final.md、更新 status 为 completed | ✅ status → completed |

### 发现的问题

1. **共识检测失准**：双方都提及"微服务"且都在同意语境，但共识 = "无"
2. **报告共识来源不可追溯**：`report_final.md` 显示"采用微服务架构"为共识，但按代码逻辑此字段应为"无"。建议确认该文件是否通过当前代码生成。
3. **仅跑了 1 轮**：未验证轮次上限逻辑和提前结束逻辑
4. **CLI 缺少 finalize 命令**：`main()` 没有 `finalize`/`report` 命令来调用 `generate_final_report()`

### 建议补充测试用例

```
# 多轮测试
python3 mmd_engine.py round <id> 1 '{"A":"观点1","B":"观点2"}'
python3 mmd_engine.py round <id> 2 '{"A":"观点1","B":"观点1"}'  # 共识达成

# 共识达成测试（相同字符串模拟）
python3 mmd_engine.py round <id> 1 '{"A":"ok","B":"ok"}'
# 预期：check_consensus = True, 提前结束

# 轮数上限测试
max_rounds=2 → 执行 round 1, round 2 → 自动结束

# cleanup 例外测试
创建两个讨论，将其中一个 status 设为 "active"
cleanup → 应只删除已完成的
```
