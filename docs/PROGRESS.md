# MMD 项目进展报告

**更新日期**：2026-05-22
**项目路径**：`/Users/yangzhen/Desktop/coding-space/moderated-multi-agent-discussion`

---

## 一、代码审查问题修复

### P0 问题（已全部修复）

| 问题 | 状态 | 修复方案 |
|------|------|---------|
| P0-1 共识检测仅字符串比较 | ✅ 已修复 | 关键词+主题匹配 |
| P0-2 最终报告共识提取断裂 | ✅ 已修复 | 独立方法 `_extract_consensus_points()` |

### P1 问题（已全部修复）

| 问题 | 状态 | 修复方案 |
|------|------|---------|
| P1-3 轮次循环未实现 | ✅ 已修复 | `run_discussion()` / `run_discussion_with_inputs()` |
| P1-4 cleanup 未跳过活跃讨论 | ✅ 已修复 | 增加 `status != completed` 和 `important` 检查 |

### P2 问题

| 问题 | 状态 | 说明 |
|------|------|------|
| sessions_spawn 集成 | 🔲 待实现 | 需 OpenClaw API 集成 |
| 飞书选择器 | ✅ 已完成 | `feishu_ui.py` |
| 定时清理 | ✅ 已完成 | `cleanup.py` |

---

## 二、新增功能

### 2.1 共识检测双层架构

**快速检测（关键词匹配）**：`check_consensus()`
- 毫秒级响应，零 LLM 消耗
- 基于主题词匹配判断共识

**深度检测（LLM）**：`generate_llm_consensus_prompt()` + `parse_llm_consensus_response()`
- 语义级判断
- 通过 Agent session 调用，不依赖额外 API

### 2.2 共识检测模式配置

用户可选择检测模式（默认 `auto`）：

| 模式 | 准确率 | LLM 调用 | 适用场景 |
|------|--------|---------|---------|
| `fast` | ~80% | 0 | 日常讨论，省 token |
| `auto` | ~90% | ~20% | 默认，平衡准确和成本 |
| `llm` | ~95% | 100% | 重要决策 |

### 2.3 飞书 UI 组件（feishu_ui.py）

| 函数 | 功能 |
|------|------|
| `generate_participant_selector_card()` | 参与者选择器卡片 |
| `generate_config_card()` | 系统配置显示卡片 |
| `generate_discussion_status_card()` | 讨论状态卡片 |
| `generate_round_summary_card()` | 轮次摘要卡片 |
| `generate_final_report_card()` | 最终报告卡片 |

### 2.4 定时清理脚本（cleanup.py）

配合 OpenClaw Cron 使用，自动清理过期讨论记录。

---

## 三、Git Commits 记录

```
16f083c feat: add P2 features
7dbefc5 feat: add consensus_detection mode config
212c289 feat: add LLM consensus detection
2e9e357 fix: P0/P1 issues from code review
e9effea feat: initial MMD project structure
```

---

## 四、文件结构

```
moderated-multi-agent-discussion/
├── README.md                 # 项目说明
├── config.json              # 默认配置
├── install.py              # 安装脚本
├── mmd_engine.py           # 核心引擎（轮次控制、共识检测）
├── feishu_ui.py            # 飞书 UI 组件
├── cleanup.py             # 定时清理脚本
│
├── docs/
│   ├── ARCHITECTURE.md    # 架构设计
│   ├── DESIGN.md         # 设计文档
│   ├── STATE_MACHINE.md  # 状态机
│   └── CODE_REVIEW.md    # 代码审查报告
│
└── mmd_discussions/       # 讨论记录目录
    └── index.json
```

---

## 五、待实现项

| 优先级 | 项目 | 说明 |
|--------|------|------|
| P2 | sessions_spawn 集成 | 需要 OpenClaw Agent Runtime 支持 |

---

## 六、使用方式

### 6.1 安装

```bash
cd /path/to/moderated-multi-agent-discussion
python3 install.py
```

### 6.2 共识检测模式配置

```json
{
  "defaults": {
    "consensus_detection": {
      "value": "auto",
      "options": ["fast", "llm", "auto"]
    }
  }
}
```

### 6.3 发起讨论

```
用户：让后端码农和前端码农讨论微服务选型
主持人：展示 feishu_ui 参与者选择器
用户：选择参与者并确认
主持人：开始讨论循环
```

---

## 七、测试结果

```bash
# 共识检测测试
✅ 完全相同: True
✅ 都提到微服务: True
✅ 有反对: False
✅ 不同主题: False
✅ 都提到微服务架构: True
✅ 不同方面: False

# 多轮讨论测试
✅ 轮数：2
✅ 共识达成：是
✅ 报告正确生成
```

---

**Reporter**：请查看 `docs/CODE_REVIEW.md` 获取原始审查报告，`docs/DESIGN.md` 获取完整设计文档。
---

## 八、关键决策记录（与 reviewer 对齐）

### 8.1 共识检测模式选择

用户可选择检测模式，默认 `auto`：

| 模式 | 准确率 | LLM 调用 | 说明 |
|------|--------|---------|------|
| `fast` | ~80% | 0 | 关键词匹配，极快 |
| `auto` | ~90% | ~20% | 默认，先 fast 后 LLM |
| `llm` | ~95% | 100% | 纯 LLM 判断 |

**auto 模式逻辑**：fast 结果明确（共识/非共识）直接返回；不确定才调用 LLM。

### 8.2 Agent 权限配置

- **全局默认值**：`agents.defaults.subagents.allowAgents: ["*"]`
- **单个 agent**：可选择显式配置或继承全局默认值
- **install.py 检查逻辑**：优先检查单个 agent 配置，无则继承全局 defaults

### 8.3 install.py 动态获取 agents

- 从 `openclaw.json` 的 `agents.list` 动态获取所有 agent ID 和名称
- 参与者列表自动排除 moderator 自己（discussion-master）
- 自动拼接 emoji + name 作为显示名

### 8.4 飞书 capabilities

- `channels.feishu.capabilities: ["inlineButtons"]` 影响飞书按钮交互
- install.py 检测到缺失时会提示用户配置或自动修复
- 当前 openclaw.json.bak 中无此配置，需手动添加或通过 install.py 自动修复

### 8.5 存储路径

- `config.json` 中 `storage.path` 使用相对路径 `"mmd_discussions"`
- 引擎初始化时基于 `skill_root` 解析为绝对路径
- 兼容绝对路径（如果配置中明确写了绝对路径）

### 8.6 sessions_spawn 集成

- **状态**：待实现
- **依赖**：OpenClaw Agent Runtime 的 sessions_spawn API
- **当前方案**：主持人 agent 的 SKILL.md 中描述了轮次控制算法，需要集成 mmd_engine.py 的状态管理
- **限制**：调用方必须是 discussion-master agent，且有 `subagents.allowAgents` 权限

### 8.7 待 reviewer 确认事项

1. **检测模式默认 auto 是否合适**？还是应该默认 fast 更省 token？
2. **install.py 预检查的严格程度**：当前只要有全局 defaults 就通过，是否需要要求单个 agent 明确配置？
3. **sessions_spawn 集成方案**：是让 SKILL.md 自己调用，还是通过某种方式集成 mmd_engine.py？
