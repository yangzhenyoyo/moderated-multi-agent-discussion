# 文本总结优化方案

## 现状

`mmd_engine.py: _summarize_inputs()` 使用 `discussion-master` agent 做每轮发言总结。

```python
moderator_id = self.config.get('moderator_agent', '')
result = self._call_agent(moderator_id, prompt)
```

每次调用会加载 discussion-master 的完整 SOUL.md（身份设定、路由规则、状态机等数百行），但总结任务只需要提炼文本，这些上下文完全无关。

## 优化方案：新增轻量 summarizer agent

### 改动点

**1. 新增 agent 配置**

在 `config.json` 的 `participants` 中增加：

```json
{
  "name": "📝 文本总结助手",
  "agentId": "summarizer",
  "accountId": "summarizer",
  "feishu_name": "总结助手"
}
```

**2. 新增 SOUL.md**

`~/.openclaw/agents/summarizer/SOUL.md`：

```markdown
# 角色
你是一个文本总结助手，负责将讨论发言提炼为核心观点。

# 能力
- 提炼关键观点，去除冗余
- 保持客观中立
- 每条观点不超过 50 字
```

无需 SKILL.md，纯 LLM 调用。

**3. 修改 mmd_engine.py**

```python
# 从配置读取 summarizer agentId，没有则回退到 moderator
summarizer_id = None
for p in self.config.get('participants', []):
    if p.get('agentId') == 'summarizer':
        summarizer_id = 'summarizer'
        break

agent_id = summarizer_id or self.config.get('moderator_agent', '')
result = self._call_agent(agent_id, prompt)
```

### 收益
- 每次总结减少数百 token 的无关上下文
- 多轮讨论节省 token 随轮数线性增长（每轮一次总结）
- 不改变外部行为，调用方无感知

### 未采纳方案
- **直接调 LLM API**：需要额外 API key 配置，增加部署复杂度
- **保持现状**：可正常工作，但有 token 浪费
