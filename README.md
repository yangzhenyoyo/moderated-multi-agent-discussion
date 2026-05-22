# MMD - Moderated Multi-Agent Discussion

**项目名称**：MMD (Moderated Multi-Agent Discussion)

**项目路径**：`/Users/yangzhen/Desktop/coding-space/moderated-multi-agent-discussion`

---

## 项目概述

MMD 是一个基于 OpenClaw 的多 Agent 讨论协议，通过 AI 主持人（Moderator）协调多个领域 Agent 进行串行讨论，确保讨论有序、上下文完整、结论可追溯。

---

## 核心特性

| 特性 | 说明 |
|------|------|
| 串行讨论 | 参与者按顺序发言，确保上下文完整性 |
| AI 主持 | 主持人负责整理摘要、维护共识、控场推进 |
| 提前结束 | 共识达成时可提前结束讨论 |
| 用户裁决 | 未达成共识时，用户做最终决策 |
| 本地存储 | 讨论记录本地化，自动清理历史数据 |

---

## 技术栈

| 层级 | 技术 | 说明 |
|------|------|------|
| 核心框架 | OpenClaw | 多 Agent 调度基础设施 |
| Agent 运行时 | OpenClaw Agent Runtime | sessions_spawn 调度 subagents |
| 消息通道 | 飞书 (Feishu) | IM 通道，支持 inlineButtons |
| 配置存储 | JSON | config.json 结构化配置 |
| 讨论记录 | Markdown | 本地文件存储 |
| 安装脚本 | Python 3 | 自动化检测和修复 |

---

## 安装方式

### 方式一：本地安装（推荐开发测试用）

```bash
# 1. 进入项目目录
cd /Users/yangzhen/Desktop/coding-space/moderated-multi-agent-discussion

# 2. 执行安装脚本
python3 install.py
```

安装脚本会自动：
- 检查飞书 `capabilities` 配置（可选择跳过）
- 创建 `mmd_discussions/` 讨论记录目录
- 初始化 `index.json` 索引
- 更新 `config.json` 中的 `storage.path`

### 方式二：符号链接到 OpenClaw skills 目录

```bash
# 创建符号链接
ln -sf /Users/yangzhen/Desktop/coding-space/moderated-multi-agent-discussion ~/.openclaw/skills/mmd

# 验证
ls -la ~/.openclaw/skills/
```

### 方式三：通过 ClawHub 发布安装

```bash
# 1. 登录 ClawHub
clawhub login

# 2. 发布 Skill
cd /Users/yangzhen/Desktop/coding-space/moderated-multi-agent-discussion
clawhub publish .

# 3. 安装
clawhub install mmd-discussion
```

---

## 目录结构

```
moderated-multi-agent-discussion/
├── README.md                 # 本文件
├── config.json               # 默认配置文件
├── install.py               # 安装脚本
│
├── docs/
│   ├── ARCHITECTURE.md      # 架构设计文档
│   ├── DESIGN.md            # 完整设计存档
│   └── STATE_MACHINE.md     # 状态机设计
│
├── mmd_discussions/          # 讨论记录目录（安装后创建）
│   └── index.json           # 讨论索引
│
└── workspace/
    ├── SOUL.md              # 主持人角色定义
    └── SKILL.md             # MMD 技能实现
```

---

## 快速开始

### 1. 安装技能

```bash
cd /Users/yangzhen/Desktop/coding-space/moderated-multi-agent-discussion
python3 install.py
```

### 2. 配置 OpenClaw

确保 `openclaw.json` 中配置了飞书 `capabilities`：

```json
{
  "channels": {
    "feishu": {
      "capabilities": ["inlineButtons"]
    }
  }
}
```

### 3. 重启 Gateway

```bash
/Users/yangzhen/.npm-global/bin/openclaw gateway restart
```

### 4. 发起讨论

```
让后端码农和前端码农讨论微服务架构选型
```

---

## 相关文档

| 文档 | 说明 |
|------|------|
| [设计文档](./docs/DESIGN.md) | 完整设计存档 |
| [架构文档](./docs/ARCHITECTURE.md) | 系统架构设计 |
| [状态机](./docs/STATE_MACHINE.md) | 状态机设计 |

---

## 项目状态

**当前阶段**：设计与初步实现

**已完成**：
- ✅ 核心设计文档
- ✅ SOUL.md（主持人角色定义）
- ✅ SKILL.md（MMD 技能实现）
- ✅ config.json（配置文件）
- ✅ install.py（安装脚本）
- ✅ 本地安装测试通过

**待实现**：
- 🔲 轮次控制逻辑（sessions_spawn）
- 🔲 飞书交互 UI
- 🔲 自动清理定时任务
- 🔲 实际讨论流程测试