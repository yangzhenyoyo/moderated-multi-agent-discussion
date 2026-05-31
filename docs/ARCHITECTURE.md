# MMD 系统架构设计

## 一、系统架构图

```
┌─────────────────────────────────────────────────────────────┐
│                         飞书用户                            │
│                  （私聊 / 群里 @主持人）                     │
└─────────────────────────┬───────────────────────────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│              讨论主持人 (Discussion Master)                  │
│                        Agent                                 │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  SOUL.md - 身份定义、路由规则、状态机                 │   │
│  └─────────────────────────────────────────────────────┘   │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  SKILL.md - MMD 技能实现                            │   │
│  │  ├── 讨论流程模块                                  │   │
│  │  ├── 配置管理模块                                  │   │
│  │  └── 帮助模块                                      │   │
│  └─────────────────────────────────────────────────────┘   │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  mmd_engine.py - MMD 轮次控制执行器                │   │
│  │  ├── spawn_discussion (程序化多轮讨论)              │   │
│  │  ├── step_discussion (AI 步进式单参与者)            │   │
│  │  ├── 共识检测 (fast/llm/auto)                      │   │
│  │  ├── Token 消耗统计                                │   │
│  │  ├── 历史参考引用 (--ref 注入首轮)                  │   │
│  │  └── 本地存储 (transcript + report)                │   │
│  └─────────────────────────────────────────────────────┘   │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  config.json - 配置文件                            │   │
│  │  ├── 系统默认配置 (轮数/超时/共识阈值)           │   │
│  │  ├── 参与者注册表 (agentId/accountId/aliases)    │   │
│  │  └── 存储路径配置                                 │   │
│  └─────────────────────────────────────────────────────┘   │
└─────────────────────────┬───────────────────────────────────┘
                          │
          ┌───────────────┼───────────────┐
          │    openclaw agent CLI          │
          ▼               ▼               ▼
┌─────────────┐   ┌─────────────┐   ┌─────────────┐
│  后端码农   │   │  前端码农   │   │ 需求分析大师│
│   Agent     │   │   Agent     │   │   Agent     │
└─────────────┘   └─────────────┘   └─────────────┘
                          │
                          ▼
┌─────────────────────────────────────────────────────────────┐
│                  mmd_discussions/ (本地存储)                  │
│  ├── index.json                                            │
│  ├── .spawn.lock (PID 锁文件)                               │
│  └── {discussion_id}/                                      │
│       ├── meta.json                                        │
│       ├── transcript_full.md                               │
│       ├── transcript_summary.md                            │
│       └── report_final.md                                  │
└─────────────────────────────────────────────────────────────┘
```

---

## 二、组件职责

| 组件 | 职责 |
|------|------|
| **讨论主持人 Agent** | 核心协调者，维护状态机，解析用户意图，调度子讨论引擎 |
| **主持人机器人** | 消息路由，接收用户输入，通过飞书 API 发送讨论进度和结果 |
| **MMD Engine (mmd_engine.py)** | 轮次控制执行器，负责讨论生命周期管理、参与者调度、共识检测、Token 统计、历史参考引用、本地存储 |
| **参与者 Agents** | 通过 `openclaw agent --agent <id> --message <prompt>` CLI 调用，接收指令输出观点 |
| **config.json** | 系统默认配置、参与者注册表（含别名映射） |
| **mmd_discussions/** | 讨论记录本地文件存储 |

---

## 三、MMD Engine 内部架构

### 3.1 模块分层

```
mmd_engine.py
├── 配置与参与者层
│   ├── _load_config()           - 加载 config.json
│   ├── _get_participants()      - 获取参与者列表
│   ├── _get_participant_name()  - agentId → 展示名
│   ├── _get_agent_id()          - 名称/别名 → agentId
│   ├── _lookup_participant()    - 统一查询（精确+模糊+别名匹配）
│   ├── _format_participant_display() - 格式化展示名 "飞书名 (agentId)"
│   └── _get_defaults()          - 获取默认配置
│
├── 讨论生命周期
│   ├── create_discussion()      - 创建讨论（目录+meta+初始化transcript）
│   ├── update_discussion_status() - 更新状态（同步 meta.json + index.json）
│   ├── execute_round()          - 执行单轮（写transcript+生成摘要）
│   ├── generate_final_report()  - 生成最终报告
│   ├── archive_discussion()     - 转存到 mmd_archive/
│   ├── cleanup_old_discussions() - 自动清理过期讨论
│   └── get_content()            - 获取讨论内容（transcript/report/summary）
│
├── 执行模式
│   ├── spawn_discussion()       - 程序化运行完整多轮讨论
│   │   └── 内部串行调用 _call_agent()，自动循环+共识检测
│   │
│   ├── step_discussion()        - AI 步进式讨论（每次 spawn 一个参与者）
│   │   └── 返回 action 字段（response/round_complete/complete）
│   │
│   ├── run_discussion()         - 旧版完整讨论运行（测试用）
│   └── run_discussion_with_inputs() - 带输入收集的讨论（测试用）
│
├── 参与者调度
│   ├── _acquire_spawn_lock()    - 获取 spawn 锁（PID 文件，自动杀旧进程）
│   ├── _release_spawn_lock()    - 释放 spawn 锁
│   ├── _call_agent()            - 通过 openclaw CLI 调用参与者 agent
│   ├── _build_spawn_prompt()    - 构建参与者发言提示词
│   └── _summarize_inputs()      - 将同轮已有发言批量提炼为核心观点
│
├── 共识检测
│   ├── check_consensus()        - 快速检测（关键词+主题词匹配）
│   ├── check_consensus_with_mode() - 按配置模式检测（fast/llm/auto）
│   ├── generate_llm_consensus_prompt() - 生成 LLM 深度检测 prompt
│   └── parse_llm_consensus_response()  - 解析 LLM 返回结果
│
├── 飞书消息
│   ├── _feishu_send_message()   - 通过飞书 API 实时发送消息
│   ├── _get_feishu_credentials() - 获取飞书凭据
│   └── _get_feishu_receiver()   - 获取消息接收者（群聊/私聊自动适配）
│
└── 工具方法
    ├── _get_openclaw_cmd()      - 获取 openclaw 命令路径
    ├── _load_historical_references() - 读取历史讨论结论并格式化
    ├── _log_error()             - 错误日志记录
    └── _token_usage             - Token 消耗累加器（input/output/total）
```

### 3.2 两种执行模式对比

| 维度 | spawn_discussion | step_discussion |
|------|-----------------|----------------|
| 调用方式 | 一次调用跑完整讨论 | 每次调用 spawn 一个参与者 |
| 调用者 | Python CLI / 编排脚本 | AI Agent（SOUL.md 循环调用） |
| 消息发送 | 内部自动发飞书消息 | 不发送，返回结构化结果 |
| 返回格式 | dict 含全部轮次 | 每步返回 action 字段 |
| 适用场景 | 测试/程序化运行 | 生产环境 AI 驱动 |

---

## 四、数据流

### 4.1 spawn_discussion 流程

```
spawn_discussion(discussion_id)
  │
  ├── 加载 meta.json
  ├── _acquire_spawn_lock()         ← PID 锁，旧进程自动杀
  ├── 发送飞书："讨论开始 / 继续"
  │
  └── while (未达轮数上限 && 未共识)
        │
        ├── current_round++
        ├── 构建 prev_context (上轮摘要)
        │
        ├── for 每个参与者:
        │     ├── _build_spawn_prompt()
        │     ├── _call_agent()     ← openclaw agent CLI
        │     │     └── config 超时参数
        │     ├── 立即发送飞书：发言内容
        │     └── 收集到 participant_inputs
        │
        ├── execute_round()
        │     ├── 写 transcript_full.md (立即刷盘)
        │     ├── _generate_summary()
        │     └── 写 transcript_summary.md
        │
        ├── check_consensus_with_mode()
        │     └── fast / auto / llm
        │
        ├── update_discussion_status()
        │
        └── 共识 → 提前结束
  │
  ├── generate_final_report()
  ├── 发送飞书：报告内容（前2000字符）
  └── _release_spawn_lock()
```

### 4.2 step_discussion 流程

```
step_discussion(discussion_id)  ← 每次 AI 调用
  │
  ├── 加载 meta（含步进状态 _step_round/_step_idx）
  │
  ├── 讨论完成 → 返回 {action: 'complete', report_path}
  │
  ├── 本轮全部发言完毕
  │   ├── execute_round()
  │   ├── 共识检测
  │   └── 返回 {action: 'round_complete', summary}
  │       或 {action: 'complete', report_path}（最终轮）
  │
  └── 派发下一个参与者
        ├── _build_spawn_prompt()
        ├── _call_agent()          ← config 超时参数
        ├── 保存到 meta._step_responses
        └── 返回 {action: 'response', participant, response}
```

---

## 五、关键机制

### 5.1 Spawn 锁

防止多进程并发执行讨论，通过 PID 文件机制：

```
mmd_discussions/.spawn.lock
  ├── pid: 当前持有锁的进程 ID
  ├── discussion_id: 关联讨论 ID
  └── timestamp: 创建时间

获取锁时：
  ├── 锁不存在 → 直接写入，成功
  ├── 锁存在，PID 已死 → 覆盖写入，成功
  ├── 锁存在，PID = 自己 → 覆盖（重入），成功
  └── 锁存在，PID 存活 → SIGTERM → 等1秒 → SIGKILL → 覆盖
```

### 5.2 参与者查找

统一查询支持多字段匹配，无歧义时无需精确全名：

| 输入 | 匹配字段 | 示例 |
|------|---------|------|
| 精确名 | name / agentId / feishu_name | "后端码农", "backend-engineer" |
| 别名 | aliases | "老马" → "Musk" |
| 子串 | 去 emoji 后含匹配 | "后端" → "后端码农", "需求" → "需求分析师" |

### 5.3 共识检测

三种模式按需切换：

| 模式 | 准确率 | LLM 调用 | 逻辑 |
|------|--------|---------|------|
| fast | ~80% | 0 | 关键词 + 主题词匹配 |
| auto | ~90% | ~20% | 先 fast，模糊时转 LLM |
| llm | ~95% | 100% | 全部 LLM 语义判断 |

### 5.4 超时处理

所有 agent 调用统一使用配置超时时间：

- `round_timeout_ms`（默认 120000ms）同时控制 `spawn_discussion` 和 `step_discussion`
- `_call_agent()` 的 subprocess timeout 从该配置动态计算（`// 1000` 转秒）
- 超时后返回 `[Agent (id) 响应超时（N秒）]`


### 5.5 Token 消耗统计

讨论引擎自动统计每次 spawn 的 Token 消耗，汇总到最终报告和飞书消息。

```
数据来源：openclaw --json 返回的 result.meta.agentMeta.usage
├── input:   每次 _call_agent() 的输入 Token
├── output:  每次 _call_agent() 的输出 Token
├── total:   input + output
└── 累加器:  self._token_usage（spawn_discussion 开始时重置）
```

**展示位置**：
- 最终报告（report_final.md）末尾的"资源消耗"章节
- 飞书结束消息尾部（`📊 消耗 Token：输入 X / 输出 Y / 总计 Z`）

**容错**：agent 调用失败时不统计该次消耗，不影响后续累加。

### 5.6 历史参考引用

在发起讨论时可以指定一个或多个历史讨论作为参考。引擎在首轮参与者 prompt 中注入历史结论摘要，帮助参与者了解已有进展。

**触发方式**：
- Moderator 自动检测：`exec("list")` 获取历史列表，LLM 语义判断相关性，自动传 `--ref`
- 用户主动指定：在发起讨论时提及"参考上次结论"，Moderator 按用户描述匹配

**引擎注入**：
```
参与者 prompt（第1轮）：
## 历史参考（仅供参考，不构成约束）
- 📅 2026-05-20「单体 vs 微服务」
  > 结论：倾向于采用微服务架构...
```

**CLI 调用**：
```bash
python3 mmd_engine.py create "主题" "参与者" --ref "2026-05-20_主题"
python3 mmd_engine.py list
```

**安全机制**：
- 自引用过滤（discussion_id == ref_id 时跳过）
- 单条结论截断至 500 字
- 历史目录不存在 / 无报告 → 静默跳过，log 警告


---

## 六、配置文件结构

```json
{
  "defaults": {
    "max_rounds": { "value": 5, "range": [1, 10] },
    "round_timeout_ms": { "value": 120000, "range": [30000, 600000] },
    "consensus_threshold": { "value": "all", "options": ["all", "majority"] },
    "consensus_detection": { "value": "auto", "options": ["fast", "llm", "auto"] },
    "summary_style": { "value": "brief", "options": ["brief", "detailed"] },
    "auto_archive_days": { "value": 3, "range": [0, 365] }
  },
  "participants": [
    {
      "name": "🚀 Musk",
      "agentId": "musk",
      "accountId": "musk",
      "feishu_name": "Musk-战略顾问",
      "aliases": ["老马", "马哥"]
    },
    {
      "name": "📋 需求分析师",
      "agentId": "requirements-analyst",
      "feishu_name": "需求分析大师"
    }
  ],
  "storage": {
    "path": "mmd_discussions",
    "format": "structured"
  },
  "openclaw_path": "/path/to/openclaw"
}
```

### 参与者字段

| 字段 | 用途 |
|------|------|
| name | 展示名（含 emoji 图标） |
| agentId | OpenClaw agent 标识符，路由唯一键 |
| accountId | 飞书账号映射 |
| feishu_name | 飞书展示名（优先于 name 显示） |
| aliases | 自然语言别名列表，支持模糊匹配 |

---

## 七、本地存储结构

```
mmd_discussions/
├── index.json                    # 讨论索引
├── .spawn.lock                   # PID 锁文件（运行时存在）
│
├── 2026-05-22_141259_微服务架构选型/
│   ├── meta.json                 # 元信息（状态、轮次、参与者、references[]）
│   ├── transcript_full.md        # 完整讨论记录（每轮 append）
│   ├── transcript_summary.md     # 逐轮摘要（共识/分歧/关键观点）
│   └── report_final.md           # 最终报告（共识点+分歧+主持人评议）
│
└── mmd_archive/                  # 重要讨论转存（用户触发）
```

### 存储策略

- **写入即刷盘**：transcript 使用 `flush()` + `fsync()` 防止崩溃丢失
- **先写文件后更新状态**：数据落盘后才写入 meta.json 的状态变更
- **自动清理**：超过 `auto_archive_days` 天的已完成讨论自动删除
- **归档例外**：正在进行的讨论、标记为重要的讨论跳过清理

---

## 八、关键技术点

| 技术点 | 说明 |
|--------|------|
| `openclaw agent --agent --message --json` | 通过 CLI 子进程调用参与者 agent |
| PID 文件锁 | `.spawn.lock` + `os.kill(pid, 0)` 检查，SIGTERM/SIGKILL 杀旧进程 |
| 文本字母选择器 | 参与者选择：用户回复字母（如 "ab"）或自然语言名称 |
| 飞书消息 API | 实时推送讨论进度和结果到用户会话 |
| 本地 Markdown | 讨论记录存储格式 |
| 模糊匹配 | participant 查询支持 name/agentId/feishu_name/aliases/子串 |
| 共识检测模式 | fast（关键词）/ auto（混合）/ llm（深度语义） |
| 步进式状态 | meta.json 存储 `_step_round`/`_step_idx`/`_step_responses` |

---

## 九、测试架构

```
tests/test_scenarios.py
├── TestParticipantLookup    (10) - 名称/别名/模糊匹配
├── TestDiscussionLifecycle   (4) - 创建/轮次/共识/报告
├── TestSpawnLock            (5) - 获取/释放/自持/异常
├── TestSummarizeInputs      (2) - 摘要生成/回退
├── TestBuildSpawnPrompt     (2) - 提示词构建
├── TestFeishuSendMessage    (1) - 飞书消息
├── TestGetOpenclawCmd       (2) - 命令路径
├── TestCleanup              (2) - 清理/禁用
├── TestArchiving            (1) - 归档
├── TestGetContent           (2) - 内容获取
├── TestConsensusDetection   (4) - 共识检测场景
├── TestCallAgent            (3) - 超时/错误
├── TestStatusUpdate         (1) - 状态同步
├── TestSpawnDiscussion      (6) - 多轮/共识/锁清理
└── TestStepDiscussion       (3) - 步进/未知agent
共 48 个测试用例
```
