# SOUL.md 路由修复 — Review

**日期**：2026-05-25
**审核状态**：待审核

---

## 问题背景

### 现象
第二轮出现 2 人同时发言，最后只输出 1 个人的内容。

### 根因分析
从 Trajectory 分析：
```json
"itemLifecycle":{"startedCount":0,"completedCount":0,"activeCount":0}
"toolMetas":[]
```

**Agent 没有调用任何 tool**，直接通过对话 spawn subagent，导致并发执行。

---

## 修复方案

### 分层职责

| 层 | 职责 | 实现位置 |
|----|------|---------|
| 调度编排 | 串行 spawn、yield、进度输出 | SOUL.md（执行规则） |
| 协议流程 | 触发条件、交互步骤、输出格式 | SKILL.md |
| UI 生成 | 飞书卡片、选择器、确认格式 | feishu_ui.py |
| 安装配置 | 自动修复 SOUL.md 路由 | install.py |

### 核心修改：SOUL.md MMD 路由

**MMD_SECTION_TEMPLATE**（写入 discussion-master 的 SOUL.md）：

```markdown
## MMD 讨论路由

### 触发规则
- 用户说「讨论」「发起讨论」「让XX和XX讨论XX」→ 执行 MMD 讨论流程
- 用户说「配置」「/mmd config」→ 执行 MMD 配置管理
- 其他输入 → 默认响应

### 执行规则
- 使用 `sessions_spawn(tool)` 启动参与者，**不要**通过对话 spawn subagent
- 使用 `sessions_yield(tool)` 等待结果后再启动下一个参与者
- 按顺序**串行**执行，**不要并发** spawn 多个参与者
- 每个参与者发言后立即输出「✅ XXX已发言」

### 讨论流程
1. 解析用户输入（主题、参与者）
2. 如参与者已明确 → 直接确认
3. 如参与者不明确 → 发选择器
4. 用户回复 → 解析 → 确认
5. 用户回「确认」 → 开始讨论（按上述串行规则）
```

---

## 修改文件清单

### 1. install.py

**新增函数**：

| 函数 | 说明 |
|------|------|
| `check_soul_routing()` | 检查 SOUL.md 是否有 MMD 路由 |
| `auto_fix_soul_routing()` | 移除旧内容 + 添加新内容 |
| `remove_old_mmd_section()` | 清除旧的 MMD 段落 |
| `verify_soul_routing()` | 验证配置 |
| `_handle_soul_routing()` | 用户交互处理（1自动/2手动/3跳过） |
| `get_soul_routing_preview()` | 生成改动预览 |
| `get_moderator_workspace()` | 获取 moderator workspace |
| `get_soul_path()` | 获取 SOUL.md 路径 |

**处理逻辑**：
1. 如果 SOUL.md 有旧的 MMD 内容 → 先清除
2. 如果 SOUL.md 不存在 → 创建新文件
3. 追加新的 MMD 路由内容

**新增检查项**：`soul_routing` 与 `feishu_capabilities`、`skill_binding` 并列

---

### 2. feishu_ui.py

**修复问题**：

| 问题 | 修复 |
|------|------|
| `isalpha()` 对中文返回 True | 改用 `c in letter_chars` 只匹配 a-z |
| 静默忽略未匹配输入 | 返回 `(selected, unmatched)` tuple |
| 字母解析干扰自然语言解析 | 先移除字母序列再切分 |
| 正则重复 `和与和` | 改成 `和与和`（去重） |

**函数变更**：`parse_participant_input()` 返回值从 `list` 改为 `tuple(list, list)`

---

### 3. SKILL.md

**简化内容**：只描述协议流程，不写 Tool 调用细节

---

### 4. config.json

**新增字段**：`name_aliases` 别名映射

```json
{
  "后端": "后端码农",
  "前端": "前端码农",
  "需求分析": "需求分析大师",
  "项目管理": "项目经理",
  "测试": "测试大师"
}
```

---

## Commit 记录

| Commit | 说明 |
|--------|------|
| `9cfd45f` | feat: 交互设计v2 |
| `95f799d` | feat: 实现参与者输入解析逻辑（NOT PUSHED） |
| `ed5f5e8` | fix: parse_participant_input 修复中文和未匹配处理 |
| `ede9615` | feat: install.py 添加 SOUL.md 路由检查和自动修复 |

---

## 待审核项

1. **install.py 的 SOUL.md 路由逻辑**是否正确？
2. **MMD_SECTION_TEMPLATE** 的执行规则是否足够强制？
3. **feishu_ui.py** 的解析修复是否正确？

---

## 测试建议

```
1. 运行 install.py，确认 SOUL.md 路由检查通过
2. 测试 discussion-master：
   - 用户说"讨论架构师能力"
   - 应该输出确认卡片（不是4连问）
   - 用户说"ab"
   - 应该输出"✅ 已确认：后端码农 + 前端码农"
3. 测试并行发言是否解决：
   - 开启讨论
   - 应该串行执行，不是并发
```
