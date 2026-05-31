# MMD 项目设计文档

**项目名称**：MMD (Moderated Multi-Agent Discussion)
**项目路径**：`~/projects/moderated-multi-agent-discussion`
**讨论日期**：2026-05-22
**参与角色**：用户 + 架构师

---

## 一、核心发现

### 1.1 串行讨论的必要性

**观点**：讨论必须是串行阻塞模式，原因：
- 批驳必须基于对方完整观点
- 并行会导致"各说各的"，无法真正交汇
- 有序的目的是"先听前面人怎么说"

**结论**：
```
A发言 → B必须等A说完，基于A的完整上下文发言 →
C必须等A+B说完 → 如此串行下去
```

### 1.2 批驳的本质

- 批驳依赖完整上下文（前提、论据、结论）
- 不知道对方说什么就去反驳 = 打空气
- 并行讨论看起来热闹，实际是各自回应"想象中的对方"

### 1.3 循环控制

- 用 while 循环控制即可：while(未达成共识) { 轮流发言 }
- 简单有效，可预测、可中断

---

## 二、系统架构

### 2.1 角色分工

| 角色 | 职责 |
|------|------|
| 主持人（Host/Moderator） | 整理上文、维护共识、引导推进 |
| 参与者（Participants） | 基于摘要发言，专注内容本身 |
| 用户（User） | 最终裁决权 |

### 2.2 主持人核心价值

- 维护「当前共识」
- 识别「核心分歧」
- 过滤「重复观点」
- 控场推进

### 2.3 参与者视角简化

```
Before（要操心整理）：
"我刚才说的A观点，B可能会质疑，我组织一下防御..."

After（主持分担了）：
"我只管说，主持人会帮我结构化"
```

### 2.4 Hub-Spoke 架构

```
用户只跟主持人对话
主持人内部调度各 subagent
所有消息通过主持人的机器人路由

┌─────────────────────────────────────────────────────────────┐
│      主持人 Agent (Moderator)                              │
│  - 负责讨论逻辑                                            │
│  - 维护共识/分歧/轮次状态                                  │
│  - 生成摘要                                                │
│  - 调度 subagents                                          │
│  - 主持人的机器人负责所有通讯路由                          │
└─────────────────────────────────────────────────────────────┘
```

### 2.5 用户交互入口

| 入口 | 效果 |
|------|------|
| 私聊主持人 | 对话在私聊窗口 |
| 群里 @主持人 | 对话在群聊里，用户只感知到主持人 |

用户只需要跟主持人说话，主持人把事儿办了，不需要知道背后调了多少 subagent。

---

## 三、协议定义：MMD

**全称**：Moderated Multi-Agent Discussion

**核心要素**：
| 要素 | 说明 |
|------|------|
| Moderator | AI Agent，负责上下文整理、共识检测、总结归纳 |
| Participants | 领域 Agents，串行发言，基于主持人整理的摘要 |
| Termination | 提前共识结束 OR 轮数上限结束 |
| Output | 结构化报告：共识点、分歧点、主持人评议 |
| User | 最终裁决者 |

---

## 四、讨论流程

### 4.1 初始化

用户发起讨论，提供：
- 讨论主题
- 参与者列表（Agent IDs）
- 最大轮数（默认 5 轮）

### 4.2 参与者选择

主持人展示可选择的参与者列表（从 config.json 读取），用户通过回复字母选择。

### 4.3 轮次循环

```
每轮：
1. 主持人输出「上轮摘要 + 本轮问题」给所有参与者
2. 参与者串行发言（按设定顺序）
3. 主持人整合本轮所有发言 → 更新共识状态
4. 检测共识达成 → 提前结束
5. 检查是否达到最大轮数 → 达到则进入总结
6. 若未结束，进入下一轮
```

### 4.4 提前结束（共识达成）

```
触发：某轮所有人观点一致
→ 主持人宣布共识
→ 生成最终报告
→ 通知参与者讨论结束
```

### 4.5 正常结束（达轮数上限）

```
→ 主持人生成综合报告：
   - ✅ 已达成共识的点
   - ❌ 分歧点（谁 vs 谁）
   - 📝 主持人评议（客观分析利弊）
→ 报告提交用户
→ 用户做最终裁决
```

---

## 五、本地存储设计

### 5.1 目录结构

```
moderated-multi-agent-discussion/workspace/
├── config.json                    # 配置文件
├── SOUL.md                        # 主持人角色定义
├── SKILL.md                       # MMD 技能实现
└── mmd_discussions/
    ├── index.json
    ├── {日期}_{讨论主题}/
    │   ├── meta.json           # 元信息
    │   ├── transcript_full.md  # 完整讨论记录
    │   ├── transcript_summary.md  # 摘要版本
    │   └── report_final.md     # 最终裁决报告
    └── mmd_archive/            # 重要讨论转存
```

### 5.2 自动清理机制

```
触发条件：讨论创建时间 < 前天 00:00
处理：删除整个文件夹 + 从 index.json 移除
例外：
- 正在进行的讨论：永久保留直到显式结束
- 用户标记「重要」：跳过删除
```

### 5.3 转存指令

用户说「把这个讨论转存」：
```
→ 移动到 mmd_archive/
→ 路径格式：{原名}_archived_{日期}
→ 保留原结构
```

---

## 六、配置文件设计

### 6.1 存储位置

`~/.openclaw/agents/discussion-master/workspace/config.json`

### 6.2 配置结构

```json
{
  "defaults": {
    "max_rounds": {
      "value": 5,
      "description": "最大讨论轮数",
      "range": [1, 10],
      "type": "integer"
    },
    "round_timeout_ms": {
      "value": 120000,
      "description": "单轮超时时间（毫秒）",
      "range": [30000, 600000],
      "type": "integer"
    },
    "consensus_threshold": {
      "value": "all",
      "description": "共识达成条件",
      "options": ["all", "majority"],
      "type": "enum"
    },
    "summary_style": {
      "value": "brief",
      "description": "摘要风格",
      "options": ["brief", "detailed"],
      "type": "enum"
    },
    "auto_archive_days": {
      "value": 3,
      "description": "自动清理天数（0=禁用）",
      "range": [0, 365],
      "type": "integer"
    }
  },
  "participants": [
    { "name": "后端码农", "agentId": "backend-engineer", "accountId": "be" },
    { "name": "前端码农", "agentId": "frontend-engineer", "accountId": "fe" },
    { "name": "需求分析大师", "agentId": "requirements-analyst", "accountId": "ra" },
    { "name": "产品经理", "agentId": "product-manager", "accountId": "pm" },
    { "name": "项目经理", "agentId": "project-manager", "accountId": "pmgr" },
    { "name": "测试大师", "agentId": "test-engineer", "accountId": "qa" },
    { "name": "老马", "agentId": "musk", "accountId": "musk" }
  ]
}
```

### 6.3 配置修改方式

**当次讨论临时调整**（不影响系统默认值）：
```
@主持人 这次讨论用10轮
```

**修改系统默认值**（主持人引导交互）：
```
@主持人 修改默认轮数
  → 主持人展示当前配置
  → 用户选择要修改的项（交互确认）
  → 输入新值
  → 确认保存
  → 自动备份配置文件
```

---

## 七、飞书消息配置

### 7.1 配置要求

```json
{
  "channels": {
    "feishu": {
      "capabilities": []  // 仅文本消息推送，无需 inlineButtons
    }
  }
}
```

**配置位置**：`~/.openclaw/openclaw.json` 的 `channels.feishu` 下

飞书仅用于讨论进度和结果的消息推送（`_feishu_send_message`），参与者选择完全通过文本交互完成，不需要 inlineButtons 能力。

### 7.2 安装检测

技能安装时执行 `install.py`，检测配置：
- 已配置 → 直接完成
- 未配置 → 显示选项
  - [1] 自动修复（备份 → 修改 → 验证 → 输出备份路径）
  - [2] 手动修改（显示步骤，等待用户按 Enter 后重新检查）
  - [3] 取消

---

## 八、已创建文件清单

| 文件 | 状态 |
|------|------|
| `SKILLS/mmd/SKILL.md` | ✅ 已创建 |
| `SKILLS/mmd/install.py` | ✅ 已创建 |
| `agents/discussion-master/workspace/config.json` | ✅ 已创建 |
| `openclaw.json` capabilities 配置 | ✅ 已添加 |
| Gateway restart | ✅ 已完成 |

---

## 九、主持人技能路由设计

### 9.1 路由架构

讨论主持人（discussion-master）会挂载多个技能，需要通过路由机制区分：


```
用户输入 ──▶ 主持人 Agent
                │
                ▼
          解析用户输入
                │
                ├── 匹配 /mmd 开头 ──▶ MMD 技能
                ├── 匹配 "讨论" 关键词 ──▶ MMD 技能
                ├── 匹配 "修改配置" 关键词 ──▶ MMD 配置技能
                ├── 匹配 "帮助" ──▶ 通用帮助
                └── 其他 ──▶ 默认响应
```

### 9.2 技能触发模式

| 技能 | 触发模式 | 说明 |
|------|---------|------|
| MMD 讨论 | `/mmd start`、含「讨论」「发起讨论」 | 发起多Agent讨论 |
| MMD 配置 | `/mmd config list`、含「修改配置」「查看配置」 | 管理默认配置 |
| MMD 帮助 | `/mmd help`、含「帮助」「怎么用」 | 显示使用指南 |

### 9.3 触发判断优先级

```
1. 精确命令：/mmd start, /mmd config list
   ↓ 不匹配
2. 关键词：含「讨论」「发起讨论」
   ↓ 不匹配
3. 配置相关：含「修改配置」「查看配置」
   ↓ 不匹配
4. 帮助相关：含「帮助」「怎么用」
   ↓ 不匹配
5. 默认响应：请用 /mmd help 查看可用命令
```


### 9.4 SOUL.md 结构

```
discussion-master/SOUL.md
├── 身份定义：我是讨论主持人（Moderator）
├── 技能路由规则：检测到 /mmd 或特定关键词触发对应技能
├── 默认响应：未知命令提供帮助
└── 包含 MMD 技能模块
    ├── MMD 讨论流程
    ├── MMD 配置管理
    └── MMD 帮助信息
```


### 9.5 私聊 vs 群聊 @主持人

**私聊主持人**：
- 直接对话，主持人响应所有有效输入
- 讨论输出在私聊窗口

**群里 @主持人**：
- 通过 @触发，主持人解析群聊中的意图
- 讨论输出在群聊
- 需要 requireMention: true（已配置）

**两种场景一致性**：
- 用户只跟主持人交互
- 主持人统一调度 subagents
- 讨论过程对用户透明
- 输出结果通过主持人的机器人发送

---

## 十、已实现项

| 组件 | 状态 | 说明 |
|------|------|------|
| discussion-master SOUL.md + SKILL.md | ✅ | 已创建，含完整讨论流程和路由 |
| mmd_engine.py 轮次控制逻辑 | ✅ | spawn_discussion + step_discussion 双模式 |
| 讨论摘要生成 | ✅ | _summarize_inputs() LLM 总结 |
| 共识检测 (fast/llm/auto) | ✅ | 三层检测模式，可按需配置 |
| 参与者选择（文本交互） | ✅ | 字母 + 自然语言模糊匹配 |
| 防重复启动锁 | ✅ | PID 文件 + 自动杀旧进程 |
| 自动清理历史讨论 | ✅ | cleanup_old_discussions() |
| Token 消耗统计 | ✅ | 汇总到最终报告和飞书消息 |
| 历史参考引用 | ✅ | --ref 注入首轮 + Moderator 自动判断 |
| 讨论历史列表 | ✅ | mmd_engine.py list 命令 |
| 70 个场景测试 | ✅ | tests/test_scenarios.py |
---

## 十一、新增功能

### 11.1 Token 消耗统计

**实现方式**：解析 `openclaw agent --json` 返回结果中的 `result.meta.agentMeta.usage` 字段。

```python
# _call_agent() 中累加
data = json.loads(result.stdout)
usage = data['result']['meta']['agentMeta']['usage']
self._token_usage['input']  += usage.get('input', 0)
self._token_usage['output'] += usage.get('output', 0)
self._token_usage['total']  += usage.get('total', 0)
```

**展示**：
- 最终报告末尾"资源消耗"章节（千分位格式化）
- 飞书结束消息尾部

**重置时机**：`spawn_discussion()` 开始时重置为 `{'input': 0, 'output': 0, 'total': 0}`

### 11.2 历史参考引用

**设计目标**：当前讨论涉及的话题与历史讨论相关时，自动注入历史结论供参考。

**两种触发路径**：

| 路径 | 说明 |
|------|------|
| Moderator 自动检测 | SKILL.md 中调 `exec("list")`，LLM 语义判断相关性，传 `--ref` |
| 用户主动指定 | 用户说"参考上次结论"，Moderator 解析后走同一条路径 |

**引擎实现**：

```
create_discussion(topic, participants, max_rounds, references=[...])
  └── references 存入 meta.json

spawn_discussion()
  └── _load_historical_references(discussion_id)
       ├── 遍历 meta.references[]
       ├── 读取对应历史讨论的 report_final.md（前 500 字）
       ├── 格式化后传入 _build_spawn_prompt(history_ref=...)
       └── 仅首轮注入

_build_spawn_prompt() 当 round_num==1 且 history_ref 非空时追加：
  ## 历史参考（仅供参考，不构成约束）
  - 📅 {topic}
    > {结论摘要}
```

**CLI 新增**：

```bash
mmd_engine.py list                                    # 列出历史讨论
mmd_engine.py create "主题" "参与者" --ref "id1,id2"  # 带引用创建
```

**安全机制**：
- 自引用过滤（discussion_id == ref_id 时跳过）
- 单条结论截断 500 字
- 历史目录不存在 → log 警告，不中断

### 11.3 命令行参数改进

`create` 命令改用 `argparse` 结构化解析，支持参数任意顺序：

```bash
# 以下两种写法等价
mmd_engine.py create "主题" "参与者" 3 --ref "id1"
mmd_engine.py create --ref "id1" "主题" "参与者" 3
```

---



## 六、共识检测方案

### 6.1 双层检测架构

MMD 采用两层共识检测机制：

```
第一层：快速检测（关键词匹配）
  ↓ 不确定
第二层：深度检测（LLM 语义分析）
```

### 6.2 第一层：快速检测（关键词匹配）

**实现**：`check_consensus()` 方法

**优点**：毫秒级响应，无需 LLM 调用

**判断逻辑**：
1. 字符串完全相同 → 共识
2. 有共同主题词（关键词匹配）且无反对意见 → 共识
3. 否则 → 未共识

**主题词列表**：
```python
topics = ['微服务', '单体', '架构', '前端', '后端', '数据库', '云', '部署', '服务', '模块']
```

### 6.3 第二层：深度检测（LLM 语义分析）

**触发条件**：快速检测无法确定时，由主持人 agent 调用

**实现方法**：
- `generate_llm_consensus_prompt()` - 生成 LLM 判断 prompt
- `parse_llm_consensus_response()` - 解析 LLM 返回结果

**LLM Prompt 示例**：
```
判断以下讨论参与者是否达成共识：

A: 微服务适合复杂业务
B: 同意采用微服务

请分析并简短回答：
1. 参与者是否在讨论同一主题？
2. 是否存在实质性的同意或反对？
3. 是否达成共识？

回复格式：
- 如果达成共识：CONSENSUS｜<共识内容>
- 如果未达成共识：NO_CONSENSUS｜<分歧点>
```

**使用方式（主持人 agent）**：
```python
prompt = engine.generate_llm_consensus_prompt(participant_inputs)
# Agent 调用自己的 LLM
result = engine.parse_llm_consensus_response(llm_output)
# result['consensus_reached'] - bool
# result['content'] - 共识内容或分歧描述
```

### 6.4 方案对比

| 维度 | 快速检测 | LLM 检测 |
|------|---------|---------|
| 速度 | 毫秒级 | 秒级 |
| 准确性 | 中等（~80%） | 高（~95%） |
| 成本 | 0 | LLM quota |
| 适用场景 | 日常讨论 | 重要决策 |

### 6.5 设计原则

- **先用快速检测**：节省 LLM 调用
- **不确定时再用 LLM**：确保准确性
- **Agent session 方式**：不依赖额外 API，利用主持人已有的 LLM 能力
- **结构化输出**：确保结果可解析

### 6.6 检测模式配置

用户可在系统配置中选择共识检测模式，默认 `auto`：

```json
{
  "consensus_detection": {
    "value": "auto",
    "options": ["fast", "llm", "auto"]
  }
}
```

**各模式说明**：

| 模式 | 准确率 | LLM 调用 | 适用场景 |
|------|--------|---------|---------|
| `fast` | ~80% | 0 | 日常讨论，极端省 token |
| `auto` | ~90% | ~20% | 默认，平衡准确和成本 |
| `llm` | ~95% | 100% | 重要决策，保证准确 |

**auto 模式判断逻辑**：

```
输入发言
    ↓
完全一致 → 直接共识 ✅
    ↓
完全不同/有反对 → 直接非共识 ✅
    ↓
模糊（共同主题但不确定）→ LLM 深度判断
```
