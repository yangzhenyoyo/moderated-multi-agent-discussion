 上下文优化开发计划

**基于**：MMD_CONTEXT_OPTIMIZATION.md v3.0  
**状态**：待审批

---

## 一、目标

将 `_build_spawn_prompt()` 中同轮参与者观点的 `content[:300]` 截断替换为 LLM 摘要，提升讨论质量。

---

## 二、总体工作量估算

| 阶段 | 文件 | 改动量 | 预估工时 |
|------|------|--------|----------|
| 准备 | `config.json` | 1 行 | 0.1 天 |
| 阶段一核心 | `mmd_engine.py` | ~50 行（改 1 方法 + 增 1 方法） | 0.5 天 |
| 测试验证 | 本地跑讨论 | - | 0.5 天 |
| **合计** | | | **1.1 天** |

阶段二按需实施，暂不计入。

---

## 三、实施步骤

### 步骤 1：配置准备（0.1 天）

**文件**：`config.json`

将 `moderator_agent` 设为 `discussion-master`，作为摘要调用的目标 agent。

```json
{
  "moderator_agent": "discussion-master"
}
```

**原因**：`_summarize_single_input()` 需要调用一个 agent 做摘要，discussion-master 是主持人自身，有完整 LLM 配置。

---

### 步骤 2：新增 `_summarize_single_input()` 方法（0.3 天）

**文件**：`mmd_engine.py`  
**位置**：在 `_build_spawn_prompt()` 之前新增

```python
def _summarize_single_input(self, content: str, max_points: int = 3) -> str:
    """将单条发言提炼为核心观点"""
    if len(content) <= 100:
        return content

    prompt = f"""请将以下发言提炼为 {max_points} 条核心观点，每条不超过 50 字。

{content}

格式：
- 观点1
- 观点2"""

    moderator_id = self.config.get('moderator_agent', '')
    if moderator_id:
        result = self._call_agent(moderator_id, prompt)
        # _call_agent 返回 [错误描述] 格式时触发 fallback
        if result and not result.startswith('['):
            return result

    return content[:300]  # fallback
```

**关键设计决策**：
- 复用 `_call_agent()`，不加 `--deliver` 不发送飞书消息
- 短内容（≤100 字）直接返回，避免不必要的 LLM 调用
- 调用失败 → fallback 到原截断方式，零风险

---

### 步骤 3：修改 `_build_spawn_prompt()`（0.2 天）

**文件**：`mmd_engine.py` 第 787-791 行

```python
# 修改前
if previous_inputs:
    prompt += "## 本轮其他参与者已发表的观点\n"
    for n, content in previous_inputs.items():
        prompt += f"- {n}：{content[:300]}\n"
    prompt += "\n"

# 修改后
if previous_inputs:
    prompt += "## 本轮其他参与者已发表的观点\n"
    for n, content in previous_inputs.items():
        summarized = self._summarize_single_input(content)
        prompt += f"- {n}：{summarized}\n"
    prompt += "\n"
```

**改动量**：2 行替换，逻辑不变。

---

### 步骤 4：测试验证（0.5 天）

| 测试项 | 方法 | 预期 |
|--------|------|------|
| 正常摘要 | 发起 3 人讨论，观察同轮参与者收到的观点 | 显示结构化观点而非截断文本 |
| 短内容 | 参与者的发言 ≤100 字 | 直接返回，不调 LLM |
| 摘要失败 | 临时改错 moderator_agent 值 | fallback 到 `[:300]`，讨论不受影响 |
| 回归 | 跑一遍完整讨论流程 | 共识检测、报告生成正常 |

---

## 四、风险与应对

| 风险 | 概率 | 应对 |
|------|------|------|
| 摘要调用增加响应时间 | 中 | 每轮多 2-4 秒（2 次摘要 × 1-2 秒/次），可接受 |
| 摘要质量不佳 | 低 | 通过 prompt 优化迭代；最差情况 `[:300]` 兜底 |
| OpenClaw CLI 负载 | 低 | 摘要与讨论共用 CLI，OpenClaw 自身有并发控制 |

---

## 五、验收标准

- [ ] 同轮参与者看到的不是 `content[:300]` 截断，而是结构化的核心观点
- [ ] 短发言（≤100 字）不做摘要，原样传递
- [ ] 摘要调用失败时自动 fallback，讨论不中断
- [ ] 飞书群不出现摘要相关的额外消息
- [ ] 原有讨论流程（共识检测、轮次控制、报告生成）完全不受影响

---

## 六、阶段二说明（暂不实施）

跨轮 token 预算控制暂不纳入本次开发计划。标记为观察项：

**触发条件**（任一满足则启动阶段二）：
- 单轮上下文超过 2500 tokens
- 讨论响应时间超过 8 秒
- 用户反馈讨论变慢

**预估工作量**：2-3 天（新增 `_build_context_with_budget()` + `config.json` 新增 `max_context_tokens` 参数）
