# MMD (Moderated Multi-Agent Discussion) 系统分析报告

## 📋 问题分析

### 一、核心问题概述

| 问题现象 | 严重程度 | 影响范围 |
|---------|---------|---------|
| 调度顺序混乱 | 🔴 高 | 讨论流程完整性 |
| 只输出一个人的内容 | 🔴 高 | 讨论参与度 |
| 参与者同时发言 | 🟡 中 | 讨论秩序 |

### 二、根本原因诊断

#### 1. 调度顺序混乱 & 同时发言

**问题位置**：`mmd_engine.py:610-646`

```python
def run_discussion(self, discussion_id: str) -> str:
    # ...
    while (meta['current_round'] < meta['max_rounds']
           and not meta.get('consensus_reached')):
        meta['current_round'] += 1

        # 注意：这里需要调用 sessions_spawn 获取参与者输入
        # 当前版本需要外部传入 participant_inputs
        # TODO: 集成 OpenClaw sessions_spawn API

        # 暂无可收集的输入，跳过本轮
        self.update_discussion_status(discussion_id, 'waiting_input',
                                      current_round=meta['current_round'])
        break  # ← 直接跳出循环！
```

**原因分析**：
- `run_discussion()` 方法中的核心多轮调度逻辑实际上**未实现**
- 由于缺少 `sessions_spawn` 集成，每轮都会直接 `break` 退出
- 没有状态机控制（DISCUSSION_START → DISCUSSION_ACTIVE → DISCUSSION_ENDED）

#### 2. 只输出一个人的内容

**问题位置**：`mmd_engine.py:660-722`

```python
def run_discussion_with_inputs(self, discussion_id: str, 
                                get_input_fn=None) -> str:
    # 该方法依赖外部传入的 get_input_fn 获取参与者输入
    # 但在实际使用中，这个回调函数没有正确实现串行调度
```

**原因分析**：
- 缺少 `sessions_yield` 等待机制
- 多个 agent 可能被同时 spawn，导致并发执行
- 没有按顺序等待每个参与者完成发言

### 三、架构设计与实际实现差距

#### 设计文档定义的流程（SKILL.md）

```
Step 1: 主持人输出「上轮摘要 + 本轮问题」
Step 2: 参与者按顺序发言
        - sessions_spawn 启动参与者
        - 等待每个参与者发言
        - 每收到一个发言立即输出"✅ XXX已发言"
Step 3: 主持人整合本轮发言，输出本轮摘要
Step 4: 检查轮数是否达到上限
Step 5: 若未结束，进入下一轮
```

#### 实际实现状态

| 阶段 | 设计要求 | 实际状态 |
|------|---------|---------|
| 参与者调度 | 按顺序串行调度 | ❌ 未实现 |
| 异步等待 | 使用 sessions_yield | ❌ 未实现 |
| 进度反馈 | 实时输出状态 | ⚠️ 部分实现 |
| 状态机 | DISCUSSION_START/ACTIVE/ENDED | ❌ 未实现 |

---

## 🛠️ 修复建议

### 一、状态机实现

```python
# 状态定义
class DiscussionState(Enum):
    INITIALIZED = "initialized"
    ACTIVE = "active"
    WAITING_INPUT = "waiting_input"
    COMPLETED = "completed"
    ARCHIVED = "archived"

# 状态流转
STATE_TRANSITIONS = {
    DiscussionState.INITIALIZED: [DiscussionState.ACTIVE],
    DiscussionState.ACTIVE: [DiscussionState.WAITING_INPUT, DiscussionState.COMPLETED],
    DiscussionState.WAITING_INPUT: [DiscussionState.ACTIVE],
    DiscussionState.COMPLETED: [DiscussionState.ARCHIVED]
}
```

### 二、串行调度实现

```python
def execute_round_with_spawn(self, discussion_id: str, round_num: int):
    """
    使用 sessions_spawn 按顺序调度参与者
    
    Args:
        discussion_id: 讨论ID
        round_num: 当前轮次
    
    Returns:
        dict: {participant_id: 发言内容}
    """
    disc_dir = os.path.join(self.discussions_path, discussion_id)
    meta_path = os.path.join(disc_dir, 'meta.json')
    
    with open(meta_path, 'r', encoding='utf-8') as f:
        meta = json.load(f)
    
    participants = meta.get('participants', [])
    participant_inputs = {}
    
    # 按顺序调度每个参与者
    for participant_id in participants:
        # 1. 构建发给参与者的 prompt
        prompt = self._build_participant_prompt(
            discussion_id, 
            round_num, 
            participant_id,
            participant_inputs  # 已收集的发言，用于上下文
        )
        
        # 2. Spawn 子 agent 会话
        session_id = sessions_spawn(
            agent_id=participant_id,
            message=prompt,
            context="fork",  # 使用 fork 模式共享上下文
            timeout=self._get_defaults().get('round_timeout_ms', 120000)
        )
        
        # 3. 等待该参与者完成发言（关键！）
        result = sessions_yield(session_id)
        
        # 4. 收集发言内容
        if result and result.get('output'):
            participant_inputs[participant_id] = result['output']
        
        # 5. 实时输出进度
        print(f"✅ {self._get_participant_name(participant_id)} 已发言")
    
    # 6. 执行轮次处理
    summary = self.execute_round(discussion_id, round_num, participant_inputs)
    
    return summary, participant_inputs

def _build_participant_prompt(self, discussion_id, round_num, participant_id, 
                               previous_inputs):
    """构建参与者发言的 prompt"""
    prompt = f"""## 当前讨论主题
{self._get_discussion_topic(discussion_id)}

## 本轮轮次
第 {round_num} 轮

## 其他参与者已发言：
"""
    for pid, content in previous_inputs.items():
        if pid != participant_id:
            prompt += f"- {self._get_participant_name(pid)}: {content[:100]}...\n"
    
    prompt += """
## 请发表你的观点
基于以上讨论，请简明扼要地发表你的观点。
如同意他人观点，简短支持即可。
如不同意，明确说明理由。
"""
    return prompt
```

### 三、完善主循环

```python
def run_discussion(self, discussion_id: str) -> str:
    """
    运行完整讨论（多轮循环）- 修复后版本
    
    流程：
    1. 加载讨论元数据
    2. while (未达轮数上限 且 未达成共识):
       - 按顺序调度参与者发言（使用 sessions_spawn + sessions_yield）
       - 执行轮次处理
       - 检测共识
       - 更新状态
    3. 生成最终报告
    """
    disc_dir = os.path.join(self.discussions_path, discussion_id)
    meta_path = os.path.join(disc_dir, 'meta.json')
    
    with open(meta_path, 'r', encoding='utf-8') as f:
        meta = json.load(f)
    
    round_summaries = []
    threshold = self._get_defaults().get('consensus_threshold', 'all')
    
    while (meta['current_round'] < meta['max_rounds']
           and not meta.get('consensus_reached')):
        meta['current_round'] += 1
        
        # 更新状态为活跃
        self.update_discussion_status(discussion_id, 'active',
                                      current_round=meta['current_round'])
        
        # 实时通知进度
        print(f"📢 第 {meta['current_round']} 轮 ({meta['current_round']}/{meta['max_rounds']})")
        
        # 执行本轮讨论（使用串行调度）
        summary, participant_inputs = self.execute_round_with_spawn(
            discussion_id, 
            meta['current_round']
        )
        round_summaries.append(summary)
        
        # 检测共识
        detection_mode = self._get_defaults().get('consensus_detection', 'auto')
        consensus_result = self.check_consensus_with_mode(participant_inputs, detection_mode)
        meta['consensus_reached'] = consensus_result.get('consensus_reached', False)
        
        # 更新共识状态
        self.update_discussion_status(
            discussion_id, 
            'active',
            current_round=meta['current_round'],
            consensus_reached=meta['consensus_reached']
        )
        
        # 输出本轮摘要
        print(f"\n📋 第 {meta['current_round']} 轮摘要：")
        print(f"   共识: {summary.get('consensus', '暂无')}")
        print(f"   分歧: {summary.get('divergence', '暂无')}")
        
        # 检查共识达成
        if meta['consensus_reached']:
            print("\n✅ 讨论结束 - 共识达成！")
            break
    
    # 生成最终报告
    if len(round_summaries) > 0:
        self.update_discussion_status(discussion_id, 'completed')
        report_path = self.generate_final_report(discussion_id, round_summaries)
        self.archive_discussion(discussion_id)
    else:
        report_path = None
    
    return report_path
```

---

## 📊 实现优先级

| 优先级 | 任务 | 说明 |
|-------|------|------|
| P0 | 状态机实现 | 确保讨论流程状态流转正确 |
| P0 | 串行调度 | 按顺序 spawn 并等待每个参与者 |
| P1 | 实时进度输出 | 提升用户体验 |
| P1 | 异常处理 | 处理参与者超时、无响应等情况 |
| P2 | 性能优化 | 支持并发但有序的调度 |

---

## 🔍 验证测试用例

### 测试用例1：正常讨论流程
```
输入: /mmd start 架构师能力讨论 参与者:后端码农,前端码农 轮数:2

预期输出:
📢 第 1 轮 (1/2)
✅ 后端码农 已发言
✅ 前端码农 已发言
📋 第 1 轮摘要：
   共识: 暂无
   分歧: 存在观点差异，需要继续讨论

📢 第 2 轮 (2/2)
✅ 后端码农 已发言
✅ 前端码农 已发言
📋 第 2 轮摘要：
   共识: 架构师需要具备技术深度和沟通能力
   分歧: 无

✅ 讨论结束 - 共识达成！
```

### 测试用例2：超时处理
```
输入: /mmd start 测试超时 参与者:后端码农,前端码农 轮数:1

预期输出（前端码农超时）:
📢 第 1 轮 (1/1)
✅ 后端码农 已发言
⏰ 前端码农 超时，跳过本轮
📋 第 1 轮摘要：
   共识: 暂无
   分歧: 部分参与者未发言

⚠️ 讨论结束 - 未达成共识
```

---

## 📝 总结

### 核心问题
MMD 系统的**核心调度逻辑尚未实现**，导致讨论无法正常进行多轮交互。

### 解决方案
1. **实现状态机**：添加 DISCUSSION_START/ACTIVE/WAITING_INPUT/COMPLETED/ARCHIVED 状态流转
2. **串行调度**：使用 `sessions_spawn + sessions_yield` 按顺序调度参与者
3. **实时反馈**：在每个参与者发言后立即输出进度
4. **异常处理**：添加超时、重试机制

### 预期效果
修复后，讨论主控机器人将能够：
- ✅ 按顺序协调参与者发言
- ✅ 实时显示讨论进度
- ✅ 正确检测共识达成
- ✅ 生成完整的讨论报告

---

## 🔎 交叉审核意见（2026-05-25，第二次更新）

### 事实确认

调度未实现、`run_discussion()` 有 `break` + TODO、多轮循环未走通——这些事实正确。这是从项目第一个 review 就记录在案的已知缺口。

### 重新评估：Trae 的方案更合理

第一次审核时我判断 `sessions_spawn` 不是 Python API，应该写在 SKILL.md 里。重新审视后，修正这个判断：

代码库中的线索表明 OpenClaw 的 tool 在 Python 层面是可调用的：
- `feishu_ui.py` 注释里写了 `message(action="reactions", message_id=消息ID)` —— 说明 OpenClaw tool 以 Python 可调用的方式存在
- `CLAUDE.md` 中 OpenClaw 被列为 "Agent Runtime"，而不是纯粹的 markdown 解释器

如果 `sessions_spawn` 是 Python 可调的，那放入 `mmd_engine.py` 是合理的工程选择。SKILL.md 应该描述**协议流程**，而不是塞满 Python 调用细节。

### 修正后的分层建议

| 层 | 职责 | 实现位置 |
|----|------|---------|
| 调度编排 | 串行 spawn、yield、进度输出 | mmd_engine.py（sessions_spawn 集成） |
| 状态管理 | 讨论创建、轮次记录、共识检测、文档存储 | mmd_engine.py |
| UI 生成 | 飞书卡片、选择器、确认格式 | feishu_ui.py |
| 协议流程 | 触发条件、交互步骤、输出格式 | SKILL.md（简化，只描述意图） |

SKILL.md 简化：
```
Step 1: 主持人输出「上轮摘要 + 本轮问题」
Step 2: 调用 engine.run_discussion() 执行调度
Step 3: 主持人输出结果
```

### 建议调整

| 项目 | 判断 |
|------|------|
| `sessions_spawn` 放到 mmd_engine.py | ✅ 合理，将调度与状态管理统一 |
| 状态机增加流转校验 | ⚠️ 可以加，作为 defensive check |
| 串行调度概念设计 | ✅ 方向正确，Trae 的伪代码可作参考 |
| 超时处理 | ✅ 加到 `execute_round_with_spawn()` 中 |
| SKILL.md 减轻实现细节 | ✅ 只保留协议意图，具体调用下沉到引擎 |

---

## 📌 关键补充：工具调用机制说明

### sessions_spawn 的调用方式

经过深入分析，`sessions_spawn` 是 OpenClaw 框架提供的**工具（Tool）**，其调用机制如下：

```
┌─────────────────────────────────────────────────────────────┐
│                    OpenClaw 运行时                          │
├─────────────────────────────────────────────────────────────┤
│  1. LLM 接收系统提示词，其中包含可用工具列表                 │
│     └── sessions_spawn、sessions_yield、subagents 等        │
│                                                             │
│  2. LLM 根据对话上下文决定是否调用工具                       │
│     └── 生成工具调用 JSON                                   │
│                                                             │
│  3. OpenClaw 运行时解析并执行工具                           │
│     └── 实际调用 sessions_spawn 启动子 agent                 │
│                                                             │
│  4. 工具执行结果返回给 LLM                                  │
│     └── LLM 继续处理后续逻辑                                 │
└─────────────────────────────────────────────────────────────┘
```

### 当前问题的核心

从 trajectory 记录分析，**根本没有调用任何工具**：

```json
"itemLifecycle":{"startedCount":0,"completedCount":0,"activeCount":0}
"toolMetas":[]
```

**解决方案选择**：

| 方案 | 描述 | 适用场景 |
|------|------|---------|
| **方案A** | 在 SOUL.md 中强制工具调用指令 | 需要 LLM 正确理解并执行 |
| **方案B** | 使用 exec 工具调用外部 Python 脚本 | 完全可控，适合生产环境 |
| **方案C** | 修改 mmd_engine.py 集成 sessions_spawn | 代码层面实现，最可靠 |

**推荐方案**：方案C + 方案B组合
- 在 `mmd_engine.py` 中实现调度逻辑框架
- 通过 `exec` 工具调用外部脚本实际执行 `sessions_spawn`

---

## 🔄 已实施的修复

### mmd_engine.py 修复内容

**文件位置**：`/Users/yangzhen/.openclaw/skills/moderated-multi-agent-discussion/mmd_engine.py`

**修改内容**：
1. ✅ 移除 `run_discussion()` 中的 `break` 语句
2. ✅ 添加 `spawn_fn` 参数支持外部调度函数
3. ✅ 实现串行调度逻辑
4. ✅ 添加辅助方法：`_build_round_prompt()`、`_build_participant_prompt()`、`_generate_demo_response()`
5. ✅ 添加模拟响应生成（用于测试）

**修复后代码结构**：
```python
def run_discussion(self, discussion_id: str, spawn_fn=None) -> str:
    # 多轮循环
    while (未达轮数上限 且 未达成共识):
        # 按顺序调度每个参与者
        for participant_id in participants:
            # 构建个性化提示
            prompt = self._build_participant_prompt(...)
            
            # 使用 spawn_fn 调度（测试用模拟响应）
            if spawn_fn:
                response = spawn_fn(participant_id, prompt)
            else:
                response = self._generate_demo_response(...)
        
        # 执行轮次处理
        summary = self.execute_round(...)
        
        # 检测共识
        consensus_result = self.check_consensus_with_mode(...)
        
        # 达成共识则提前结束
        if consensus_reached:
            break
```

---

## 📝 审核状态

| 审核项 | 状态 | 说明 |
|-------|------|------|
| 问题分析 | ✅ 已确认 | 核心调度逻辑未实现 |
| 根本原因 | ✅ 已定位 | `run_discussion()` 中有 `break`，未调用 `sessions_spawn` |
| 修复方案 | ✅ 已实施 | 修改了 `mmd_engine.py`，移除 `break`，实现串行调度 |
| 测试验证 | ⏳ 待执行 | 需要测试实际调度效果 |
| SOUL.md 更新 | ⏳ 待实施 | 见下方 install.py 建议 |

---

## 💡 建议：在 install.py 中追加 SOUL.md 路由

用户通过自然语言触发讨论（如"讨论架构师能力"）需要 SOUL.md 做意图路由。建议在 install.py 中增加自动处理，避免用户手动编辑。

### 新增函数

**`check_soul_routing(config)`** — 检查 moderator 的 SOUL.md 是否已含 MMD 路由规则

```python
def check_soul_routing(config):
    moderator_id = MODERATOR_AGENT
    agents_list = config.get('agents', {}).get('list', [])
    for agent in agents_list:
        if agent.get('id') == moderator_id:
            workspace = agent.get('workspace', '')
            if not workspace:
                return True, "workspace 未配置"
            soul_path = os.path.join(workspace, 'SOUL.md')
            if not os.path.exists(soul_path):
                return True, "SOUL.md 不存在"
            with open(soul_path, 'r') as f:
                content = f.read()
            if 'MMD' in content or '/mmd' in content:
                return False, "SOUL.md 已有 MMD 路由"
            return True, "SOUL.md 缺少 MMD 路由"
    return True, "未找到 moderator agent"
```

**`auto_fix_soul_routing(config)`** — 向 SOUL.md 追加 MMD 路由规则

```python
def auto_fix_soul_routing(config):
    moderator_id = MODERATOR_AGENT
    agents_list = config.get('agents', {}).get('list', [])
    for agent in agents_list:
        if agent.get('id') == moderator_id:
            workspace = agent.get('workspace', '')
            soul_path = os.path.join(workspace, 'SOUL.md')
            os.makedirs(os.path.dirname(soul_path), exist_ok=True)
            
            routing = """
## MMD 讨论路由
- 用户说"讨论"/"发起讨论"/"/mmd start" 意图发起讨论 → 执行 MMD 讨论流程
- 用户说"配置"/"/mmd config" 意图查看或修改配置 → 执行 MMD 配置管理
- 用户说"让XX和XX讨论XX" 意图指定参与者 → 执行 MMD 讨论流程
- 其他输入 → 默认响应
"""
            with open(soul_path, 'a') as f:
                f.write(routing)
            return True
    return False
```

### 集成到 main() 流程

在现有检查链中新增 `soul_routing` 项，与 `feishu_capabilities`、`skill_binding` 并列：

```python
# Step 2 中收集 items_to_fix 时增加：
needs_soul, soul_status = check_soul_routing(config)
if not needs_soul:
    print("  ✅ SOUL.md 路由已配置")
else:
    print(f"  ⚠️  {soul_status}")
    items_to_fix.append({'name': 'soul_routing'})

# items_to_fix 循环中处理：
for item in items_to_fix:
    if item['name'] == 'feishu_capabilities':
        _handle_feishu_capabilities(config, backup_path)
    elif item['name'] == 'skill_binding':
        _handle_skill_binding(config, backup_path)
    elif item['name'] == 'soul_routing':
        _handle_soul_routing(config, backup_path)
```

模式完全一致，约 40 行代码。

---

**文档版本**：v1.2  
**最后更新**：2026-05-25  
**审核状态**：待审核 | 已完成代码修复