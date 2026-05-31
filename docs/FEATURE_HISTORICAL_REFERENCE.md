# 历史讨论参考引用功能设计

## 功能概述

在发起新讨论时，允许指定一个或多个历史讨论作为参考。引擎在首轮参与者 prompt 中注入历史讨论的结论摘要，供参与者参考。

## 触发路径

### 自动路径（Moderator 后台判断）

```
用户：讨论微服务选型
  │
  ├─ Moderator 调 exec("list") 获取历史讨论列表
  ├─ Moderator LLM 判断相关性
  ├─ 发现相关，调 exec("get <ref_id> report") 读结论
  ├─ exec("create '微服务选型' '后端,前端' 3 --ref <id>")
  └─ exec("spawn <did>")
      └─ 引擎首轮注入历史参考
```

### 用户驱动路径

```
用户：讨论微服务选型，参考之前单体vs微服务的结论
  │
  ├─ Moderator 解析"参考"意图
  ├─ exec("get <ref_id> report") 读结论（或按用户描述匹配）
  ├─ exec("create '微服务选型' '后端,前端' 3 --ref <id>")
  └─ exec("spawn <did>")
```

## 引擎改动

### 1. `create_discussion` 加 `references` 参数

```python
def create_discussion(self, topic, participant_ids, max_rounds=None, references=None):
```

`references`: `List[str]`，历史讨论 ID 列表。

存入 `meta.json`：
```json
{
  "references": ["2026-05-20_单体vs微服务"]
}
```

### 2. `_build_spawn_prompt` 首轮注入

当 `round_num == 1` 且 meta 中有 `references` 时，读取历史 `report_final.md`，追加如下内容：

```
## 历史参考（仅供参考，不构成约束）

以下历史讨论结论供参考：

- 📅 2026-05-20「单体 vs 微服务」
  > 结论：倾向于采用微服务架构...
```

### 3. `main()` 解析 `--ref`

```
create <topic> <participants> [max_rounds] --ref <id1,id2,...>
```

`--ref` 为可选参数，多个 ID 用逗号分隔。

### 4. `list` 命令

列出所有历史讨论（用于 Moderator 判断），已有 `index.json` 支撑。

## 边界处理

| 场景 | 处理 |
|------|------|
| 引用的历史讨论不存在 | 忽略该引用，log 警告，不中断创建 |
| 引用的历史没有 `report_final.md` | 尝试读 `transcript_summary.md`，仍没有则跳过 |
| 引用自身或循环引用 | create 时不检查（spawn 时才读报告，不存在即跳过） |
| 引用多条历史 | 全部注入，按时间倒序排列，每条控制在 200 字以内 |

## 文件改动

| 文件 | 改动类型 |
|------|----------|
| `mmd_engine.py` | 修改（~40 行） |
| `SKILL.md` | 修改（Moderator 行为） |
| `docs/FEATURE_HISTORICAL_REFERENCE.md` | 新增（本文档） |
| `tests/test_scenarios.py` | 修改（新增测试用例） |
