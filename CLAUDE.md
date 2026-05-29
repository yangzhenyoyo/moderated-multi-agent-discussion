# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

MMD (Moderated Multi-Agent Discussion) is a multi-agent discussion protocol built on OpenClaw. An AI Moderator coordinates multiple domain agents in serial discussion, ensuring orderly debate, complete context, and traceable conclusions.

## Tech Stack

| Layer | Technology | Notes |
|-------|------------|-------|
| Core Framework | OpenClaw | Multi-agent scheduling infrastructure |
| Agent Runtime | OpenClaw Agent Runtime | sessions_spawn for subagent dispatch |
| Message Channel | Feishu (Lark) | IM with inlineButtons support |
| Config Storage | JSON | config.json |
| Discussion Records | Markdown | Local file storage |

## Build & Run Commands

```bash
# Install skill (creates directories, initializes index)
cd ~/projects/moderated-multi-agent-discussion
python3 install.py

# Test MMD engine directly
python3 mmd_engine.py create "测试主题" "后端码农,前端码农"
python3 mmd_engine.py round <discussion_id> 1 '{"后端码农":"观点","前端码农":"观点"}'
python3 mmd_engine.py status <discussion_id>
python3 mmd_engine.py cleanup

# Restart Gateway after config changes
openclaw gateway restart
```

## Architecture

```
User Input → Moderator Agent (SOUL.md + SKILL.md) → sessions_spawn participants
                                              ↓
                                    MMDEngine (mmd_engine.py)
                                              ↓
                              mmd_discussions/{discussion_id}/
```

### Key Components

- **SOUL.md** - Moderator identity, routing rules, state machine definitions
- **SKILL.md** - MMD protocol implementation (discussion flow, config management)
- **mmd_engine.py** - Round control executor, consensus detection, local storage
- **config.json** - System defaults, participant registry (agentId/accountId mappings)

### State Machine

Moderator states: `IDLE → DISCUSSION_START → SELECT_PARTICIPANTS → DISCUSSION_ACTIVE → CONSENSUS_DONE/ROUNDS_EXCEEDED → FINAL_REPORT → USER_DECISION → IDLE`

Full state diagram in `docs/STATE_MACHINE.md`.

## Config Structure

```json
{
  "defaults": {
    "max_rounds": 5,
    "round_timeout_ms": 120000,
    "consensus_threshold": "all",
    "summary_style": "brief",
    "auto_archive_days": 3
  },
  "participants": [
    { "name": "后端码农", "agentId": "backend-engineer", "accountId": "be" }
  ],
  "storage": { "path": "mmd_discussions" }
}
```

## Storage Structure

```
mmd_discussions/
├── index.json                    # Discussion index
└── {date}_{topic}/
    ├── meta.json                 # Discussion metadata
    ├── transcript_full.md        # Complete transcript
    ├── transcript_summary.md     # Per-round summaries
    └── report_final.md           # Final report
```

## Discussion Flow

1. User triggers with `/mmd start` or "让XX和XX讨论XXX"
2. Moderator shows participant selector (inlineButtons)
3. User confirms participants → DISCUSSION_ACTIVE
4. Each round: Moderator summarizes → spawns participants serially → detects consensus
5. Early exit on consensus, otherwise max rounds → USER_DECISION

## Critical Rules

1. **部署必须经用户同意** — 任何部署、发布到运行环境（包括 cp 到 ~/.openclaw/skills/、openclaw gateway restart 等）的操作，必须事先获得用户明确许可，不得擅自执行。

## Feishu Configuration

```json
{
  "channels": {
    "feishu": { "capabilities": ["inlineButtons"] }
  }
}
```