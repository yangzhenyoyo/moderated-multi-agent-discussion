# MMD 代码审查报告

**审查日期**：2026-05-22
**审查范围**：mmd_engine.py / install.py / cleanup.py / config.json / SKILL.md / SOUL.md
**对比基准**：DESIGN.md / ARCHITECTURE.md / STATE_MACHINE.md

---

## 审查结论概要

| 维度 | 初始状态 | 当前状态 |
|------|---------|---------|
| 配置文件结构 | ✅ 与设计一致 | ✅ 与设计一致 |
| 存储目录结构 | ✅ 与设计一致 | ✅ 与设计一致 |
| 飞书配置检查 | ✅ 实现完整 | ✅ 实现完整 |
| 共识检测 | ❌ 仅字符串比较 | 🔄 已升级为关键词+LLM双层检测（见 §1） |
| 轮次循环驱动 | ❌ 未实现 while 循环 | 🔄 已新增 run_discussion / run_discussion_with_inputs（见 §3） |
| 参与者选择器 | ❌ 无实现 | 🔄 已新增飞书卡片 payload 生成方法（见 §6） |
| cleanup 例外处理 | ❌ 无例外检查 | ✅ 已修复：跳过活跃/重要讨论（见 §4） |
| 最终报告共识提取 | ⚠️ 逻辑断裂 | 🔄 已新增 _extract_consensus_points 改进提取（见 §2） |
| storage.path | ❌ 硬编码绝对路径 | ✅ 已改为相对路径（见 §7） |
| sessions_spawn 集成 | ⏳ 待实现 | ⏳ 仍待实现（依赖 OpenClaw API） |
| 定时清理脚本 | ❌ 无 | ✅ 新增 cleanup.py |
| 飞书卡片方法重复 | ❌ 无（新增发现） | ❌ mmd_engine.py 残留与 feishu_ui.py 重复（见 §7.3） |

**状态说明**：🔄 = 修复进行中，代码已更新但需进一步验证

---

## §1 共识检测全面升级

**涉及改动**：
- `check_consensus()` — 新增主题词提取 + 正负关键词判断（`_extract_core_topic`、`_has_agreement_keywords`、`_has_disagreement_keywords`）
- `generate_llm_consensus_prompt()` + `parse_llm_consensus_response()` — LLM 深度检测接入
- `check_consensus_with_mode()` — 三种模式：fast/llm/auto
- 新增 `consensus_detection` 配置项
- DESIGN.md 新增「六、共识检测方案」章节

**测试验证**：

```
第二轮测试：后端="微服务适合复杂业务"  前端="同意采用微服务"
→ check_consensus：双方共同主题"微服务"，无反对词 → 共识 ✅
→ transcript_summary：共识 = "微服务适合复杂业务"，分歧 = "无" ✅
→ report_final：共识达成 = 是 ✅
```

**待确认**：`aut`o 模式中 LLM prompt 的 `consensus_detection` 配置项名写成了 `consensus_detection`（`mmd_engine.py:369`），DESIGN.md 中也是这个新名，但 config.json 中确认是 `consensus_detection`，一致。

---

## §2 最终报告共识提取逻辑修复

**涉及改动**：
- 新增 `_extract_consensus_points()` — 不再仅依赖 `_generate_summary` 的 `consensus` 字段，回退到跨参与者的 key_points 做前15字符匹配提取
- `generate_final_report()` 新增 `participant_inputs_all` 参数

**测试验证**：

```
第二轮测试（1轮结束）→ 共识点提取："微服务适合复杂业务" ✅
多轮测试（2轮结束） → 共识点提取："同意" ✅
```

**说明**：第2轮全部说"同意"字符串完全一致，由 fast 模式直接判定共识。第1轮三人各自说了不同的话但都同意微服务，此时 fast 模式不会判共识，需要 auto 模式走 LLM 深度判断。

---

## §3 轮次驱动循环

**涉及改动**：
- `run_discussion()` — 完整 while 循环骨架（`current_round < max_rounds && !consensus_reached`）
- `run_discussion_with_inputs()` — 带回调的测试用驱动

**测试验证**：

```
多轮测试（A/B/C 三人）：
第1轮：A="微服务适合复杂业务"  B="同意采用微服务"  C="微服务方案可行"
       → 主题词匹配"微服务"，无反对 → 共识，但字符串不完全一致 → auto 模式会走 LLM
       测试中 fast 模式下未判共识，继续下一轮 ✅
第2轮：A="同意"  B="同意"  C="同意"
       → 字符串完全一致 → 共识达成 ✅
报告：共识达成=是，共2轮 ✅
```

**说明**：`run_discussion()` 是骨架，`return None` 等待 sessions_spawn 集成。测试用的是 `run_discussion_with_inputs()`。

---

## §4 cleanup 例外处理修复

**涉及改动**：
- `cleanup_old_discussions()` 增加两个跳过条件：
  1. `d.get('status') != 'completed'` → 跳过（未完成讨论）
  2. `d.get('important', False)` → 跳过（标记为重要）
- 新增 `cleanup.py` 独立清理脚本，可挂 OpenClaw Cron

---

## §5 storage.path 修复

`config.json` 从硬编码绝对路径改为相对路径：

```json
{
  "storage": {
    "path": "mmd_discussions",  // 改为相对路径
    "format": "structured"
  }
}
```

引擎初始化 `mmd_engine.py:20-26` 兼容绝对路径和相对路径。

---

## §6 飞书交互卡片（已抽离为独立模块）

已从 `mmd_engine.py` 抽离为独立模块 `feishu_ui.py`，包含 5 个卡片生成方法：

| 方法 | 位置 | 状态 |
|------|------|------|
| `generate_participant_selector_card()` | feishu_ui.py:45 | ✅ 已实现 |
| `generate_config_card()` | feishu_ui.py:124 | ✅ 已实现 |
| `generate_discussion_status_card()` | feishu_ui.py:173 | ✅ 已实现 |
| `generate_round_summary_card()` | feishu_ui.py:226 | ✅ 已实现 |
| `generate_final_report_card()` | feishu_ui.py:267 | ✅ 已实现 |

---

## §7 仍待修复的问题

### 7.1 sessions_spawn 集成

DESIGN.md §10 已列为待实现。`run_discussion()` 中标注了 `TODO: 集成 OpenClaw sessions_spawn API`。这是 Agent 运行时层面的集成，依赖 OpenClaw 框架能力，不是纯 Python 代码改动。

### 7.2 飞书卡片实际发送

卡片 payload 已就绪，但需要集成到实际的消息发送流程中（通过飞书 API 或 OpenClaw 通道）。

### 7.3 飞书卡片方法重复（mmd_engine.py 残留 vs feishu_ui.py）

`feishu_ui.py` 已独立为模块，但 `mmd_engine.py` 末尾（行 723-931）仍保留了相同功能的卡片生成方法，未删除。两套代码逻辑有差异：

| 对比项 | mmd_engine.py（应删除） | feishu_ui.py（应保留） |
|--------|------------------------|----------------------|
| 参与者布局 | 纯文字 `☐` 每行3个 | column_set 每行2个 |
| `generate_final_report_card()` | ❌ 没有该方法 | ✅ 有 |
| 配置读取 | 通过 MMDEngine 实例 | 直接读 config.json |
| 独立性 | 耦合在 MMDEngine 类中 | 独立模块，import 即用 |

**建议修复**：删除 `mmd_engine.py` 末尾的 5 个飞书卡片方法（`generate_participant_selector_card`、`generate_config_card`、`generate_discussion_status_card`、`generate_round_summary_card` 以及 `generate_final_report_card` 如果存在），统一由 `feishu_ui.py` 提供。

### 7.4 index.json 与 meta.json 状态不同步

三个测试讨论的 meta.json 中 status 均为 `completed`，但 index.json 中 status 仍为 `initialized`。

原因是 `create_discussion` 在 `_update_index` 时写入的是初始状态，后续 `update_discussion_status` 只更新 meta.json，不会反向更新 index.json。

**建议修复**：`update_discussion_status()` 同时更新 index.json 中的对应条目。

---

## 后续测试建议

```
# 补充：共识检测验收
python3 mmd_engine.py round <id> 3 '{"A":"反对","B":"反对","C":"反对"}'
# 预期：check_consensus（字符串一致）= True

# cleanup 例外验收
index.json 中某条 discussion 设 status="active" 且超过清理期限
cleanup → 应跳过该条
```
