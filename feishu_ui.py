"""
MMD 飞书 UI 组件
生成飞书 Interactive Card payload

支持两种交互模式：
1. 文字输入模式（无需公网）：
   - generate_participant_selector_card: 展示参与者列表
   - 用户回复编号选择，如 1,3,5

2. 表情回应模式（无需公网，推荐）：
   - generate_selection_intro_card: 发引导卡片
   - generate_participant_vote_cards: 每人一条消息
   - 用户对想选的人点 👍
   - agent 用 message(action="reactions") 读取反应

使用示例（表情回应模式）：
from feishu_ui import generate_selection_intro_card, generate_participant_vote_cards, generate_selection_summary_text

intro_card = generate_selection_intro_card("微服务架构选型")
vote_cards = generate_participant_vote_cards()
# 发送 intro_card 和每条 vote_card
# 用户点 👍 后，用 message(action="reactions") 读取
selected = ["后端码农", "前端码农"]  # 从 reactions 解析
summary = generate_selection_summary_text(selected)
# 发送汇总给用户确认
"""

import json
import os
import sys

# 添加项目路径
skill_root = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, skill_root)


def _get_participants(skill_root: str) -> list:
    """获取参与者列表"""
    config_path = os.path.join(skill_root, 'config.json')
    with open(config_path, 'r', encoding='utf-8') as f:
        config = json.load(f)
    return config.get('participants', [])


def _get_defaults(skill_root: str) -> dict:
    """获取默认配置"""
    config_path = os.path.join(skill_root, 'config.json')
    with open(config_path, 'r', encoding='utf-8') as f:
        config = json.load(f)
    defaults = config.get('defaults', {})
    return {
        'max_rounds': defaults.get('max_rounds', {}).get('value', 5),
        'round_timeout_ms': defaults.get('round_timeout_ms', {}).get('value', 120000),
        'consensus_threshold': defaults.get('consensus_threshold', {}).get('value', 'all'),
        'consensus_detection': defaults.get('consensus_detection', {}).get('value', 'auto'),
        'summary_style': defaults.get('summary_style', {}).get('value', 'brief'),
        'auto_archive_days': defaults.get('auto_archive_days', {}).get('value', 3),
    }


def generate_participant_selector_card(topic: str = None) -> dict:
    """
    生成参与者选择器的飞书卡片
    
    Args:
        topic: 讨论主题
    
    Returns:
        dict: 飞书 interactive card payload
    """
    participants = _get_participants(skill_root)
    
    elements = []
    
    # 标题
    if topic:
        elements.append({
            "tag": "markdown",
            "content": f"**📋 发起讨论：{topic}**\n\n请选择参与专家（可多选）："
        })
    else:
        elements.append({
            "tag": "markdown",
            "content": "**📋 请选择参与讨论的专家（可多选）：**"
        })
    
    # 按钮选项（每个参与者一个按钮）
    button_actions = []
    for p in participants:
        button_actions.append({
            "tag": "button",
            "text": {"tag": "plain_text", "content": f"☑ {p['name']}"},
            "type": "default",
            "value": {"action": "select_participant", "agentId": p['agentId']}
        })
    
    # 每行2个按钮
    for i in range(0, len(button_actions), 2):
        if i + 1 < len(button_actions):
            elements.append({
                "tag": "column_set",
                "flex_mode": "at_least_one",
                "columns": [
                    {"tag": "column", "width": "stretch", "elements": [button_actions[i]]},
                    {"tag": "column", "width": "stretch", "elements": [button_actions[i + 1]]}
                ]
            })
        else:
            elements.append(button_actions[i])
    
    # 按钮
    elements.append({"tag": "hr"})
    elements.append({
        "tag": "action",
        "actions": [
            {
                "tag": "button",
                "text": {"tag": "plain_text", "content": "确认发起"},
                "type": "primary",
                "value": {"action": "confirm_participants"}
            },
            {
                "tag": "button",
                "text": {"tag": "plain_text", "content": "取消"},
                "type": "default",
                "value": {"action": "cancel"}
            }
        ]
    })
    
    return {"config": {"wide_screen_mode": True}, "elements": elements}


def generate_config_card() -> dict:
    """
    生成配置修改的飞书卡片
    
    Returns:
        dict: 飞书 interactive card payload
    """
    defaults = _get_defaults(skill_root)
    
    elements = [
        {
            "tag": "markdown",
            "content": "**⚙️ MMD 系统配置**\n\n当前配置值："
        },
        {"tag": "hr"},
        {
            "tag": "markdown",
            "content": f"- **最大轮数**: {defaults.get('max_rounds')} (范围 1-10)"
        },
        {
            "tag": "markdown",
            "content": f"- **单轮超时**: {defaults.get('round_timeout_ms')}ms (范围 30s-10min)"
        },
        {
            "tag": "markdown",
            "content": f"- **共识条件**: {defaults.get('consensus_threshold')} (all/majority)"
        },
        {
            "tag": "markdown",
            "content": f"- **共识检测模式**: {defaults.get('consensus_detection')} (fast/llm/auto)"
        },
        {
            "tag": "markdown",
            "content": f"- **摘要风格**: {defaults.get('summary_style')} (brief/detailed)"
        },
        {
            "tag": "markdown",
            "content": f"- **自动清理天数**: {defaults.get('auto_archive_days')} (0=禁用)"
        },
        {"tag": "hr"},
        {
            "tag": "markdown",
            "content": "使用 @主持人 修改配置 可进行调整"
        }
    ]
    
    return {"config": {"wide_screen_mode": True}, "elements": elements}


def generate_discussion_status_card(discussion_id: str) -> dict:
    """
    生成讨论状态的飞书卡片
    
    Args:
        discussion_id: 讨论ID
    
    Returns:
        dict: 飞书 interactive card payload
    """
    from mmd_engine import MMDEngine
    
    engine = MMDEngine(skill_root)
    disc_dir = os.path.join(engine.discussions_path, discussion_id, 'meta.json')
    
    try:
        with open(disc_dir, 'r', encoding='utf-8') as f:
            meta = json.load(f)
    except FileNotFoundError:
        return {
            "elements": [{
                "tag": "markdown",
                "content": "讨论不存在或已结束"
            }]
        }
    
    elements = [
        {
            "tag": "markdown",
            "content": f"**📊 讨论状态：{meta['topic']}**"
        },
        {"tag": "hr"},
        {
            "tag": "markdown",
            "content": f"- **状态**: {meta['status']}"
        },
        {
            "tag": "markdown",
            "content": f"- **当前轮数**: {meta['current_round']} / {meta['max_rounds']}"
        },
        {
            "tag": "markdown",
            "content": f"- **参与者**: {', '.join(meta['participants'])}"
        },
        {
            "tag": "markdown",
            "content": f"- **共识达成**: {'是' if meta.get('consensus_reached') else '否'}"
        }
    ]
    
    return {"config": {"wide_screen_mode": True}, "elements": elements}


def generate_round_summary_card(round_num: int, summary: dict) -> dict:
    """
    生成轮次摘要的飞书卡片
    
    Args:
        round_num: 轮次
        summary: 摘要内容
    
    Returns:
        dict: 飞书 interactive card payload
    """
    elements = [
        {
            "tag": "markdown",
            "content": f"**📋 第 {round_num} 轮摘要**"
        },
        {"tag": "hr"},
        {
            "tag": "markdown",
            "content": f"**✅ 共识**: {summary.get('consensus', '暂无')}"
        },
        {
            "tag": "markdown",
            "content": f"**❌ 分歧**: {summary.get('divergence', '暂无')}"
        }
    ]
    
    # 添加关键观点
    key_points = summary.get('key_points', {})
    if key_points:
        points_text = "**💬 关键观点**：\n"
        for pid, point in key_points.items():
            points_text += f"- {pid}: {point}\n"
        elements.append({
            "tag": "markdown",
            "content": points_text
        })
    
    return {"config": {"wide_screen_mode": True}, "elements": elements}


def generate_final_report_card(discussion_id: str, meta: dict, 
                                consensus_points: list, divergence: str) -> dict:
    """
    生成最终报告的飞书卡片
    
    Args:
        discussion_id: 讨论ID
        meta: 讨论元数据
        consensus_points: 共识点列表
        divergence: 分歧描述
    
    Returns:
        dict: 飞书 interactive card payload
    """
    elements = [
        {
            "tag": "markdown",
            "content": f"**📊 讨论报告：{meta['topic']}**"
        },
        {"tag": "hr"},
        {
            "tag": "markdown",
            "content": f"- **参与者**: {', '.join(meta['participants'])}"
        },
        {
            "tag": "markdown",
            "content": f"- **轮数**: {meta['current_round']}"
        },
        {
            "tag": "markdown",
            "content": f"- **共识达成**: {'是' if meta.get('consensus_reached') else '否'}"
        },
        {"tag": "hr"},
        {
            "tag": "markdown",
            "content": "**✅ 已达成共识**："
        }
    ]
    
    if consensus_points:
        for cp in consensus_points:
            elements.append({
                "tag": "markdown",
                "content": f"- {cp}"
            })
    else:
        elements.append({
            "tag": "markdown",
            "content": "无"
        })
    
    elements.append({
        "tag": "markdown",
        "content": f"**❌ 分歧点**：{divergence if divergence else '无'}"
    })
    
    elements.append({"tag": "hr"})
    elements.append({
        "tag": "markdown",
        "content": "请用户根据以上信息做出最终裁决。"
    })
    
    return {"config": {"wide_screen_mode": True}, "elements": elements}


def generate_selection_intro_card(topic: str = None) -> dict:
    """
    生成选择引导卡片（表情回应模式）
    
    交互流程：
    1. 发这条引导卡片（generate_selection_intro_card）
    2. 再发 generate_participant_vote_cards() 的每条消息
    3. 用户对每个参与者的消息点 👍 表示选择
    4. 收集完后 agent 读取反应确定名单
    
    Returns:
        dict: 飞书 interactive card payload
    """
    participants = _get_participants(skill_root)
    
    if topic:
        intro_text = (f"**📋 发起讨论：{topic}**\n\n"
                      "请选择参与专家：\n"
                      "对每位专家的消息点 👍 表示选择\n"
                      "全部选好后回复「确认」开始讨论")
    else:
        intro_text = ("**📋 请选择参与讨论的专家（可多选）：**\n\n"
                      "对每位专家的消息点 👍 表示选择\n"
                      "全部选好后回复「确认」开始讨论")
    
    elements = [
        {"tag": "markdown", "content": intro_text},
        {"tag": "hr"},
        {"tag": "markdown", "content": f"**可选专家（{len(participants)} 人）：**"}
    ]
    
    # 列出所有专家（作为预览）
    for p in participants:
        elements.append({"tag": "markdown", "content": f"• {p['name']}"})
    
    elements.append({"tag": "hr"})
    elements.append({"tag": "markdown", "content": "👇 下方每位专家一条消息，请逐一选择 👇"})
    
    return {"config": {"wide_screen_mode": True}, "elements": elements}


def generate_participant_vote_cards() -> list:
    """
    生成每个参与者的投票卡片（表情回应模式）
    
    每条消息对应一个参与者，用户对该消息点 👍 表示选择
    返回消息列表，agent 逐一发送
    
    Returns:
        list[dict]: 每个元素为 {"card": card_payload, "agentId": xxx, "name": xxx}
    """
    participants = _get_participants(skill_root)
    
    cards = []
    for p in participants:
        card = {
            "config": {"wide_screen_mode": True},
            "elements": [
                {"tag": "markdown", "content": f"**👤 {p['name']}**"},
                {"tag": "markdown", "content": f"Agent: `{p['agentId']}`"},
                {"tag": "hr"},
                {"tag": "markdown", "content": "点 👍 邀请参与讨论"},
                {"tag": "markdown", "content": "（再点一次 👍 可取消选择）"}
            ]
        }
        cards.append({
            "card": card,
            "agentId": p['agentId'],
            "name": p['name']
        })
    
    return cards


def generate_selection_summary_text(selected_names: list) -> str:
    """
    生成选择汇总文字（用于确认消息）
    
    Args:
        selected_names: 被选中的参与者名字列表
    
    Returns:
        str: 汇总文字
    """
    if not selected_names:
        return "⚠️ 暂未选择任何专家，请先对想邀请的专家点 👍"
    
    lines = ["**✅ 已选择参与专家：**"]
    for name in selected_names:
        lines.append(f"- {name}")
    
    lines.append("")
    lines.append("回复「确认」开始讨论，或继续调整选择。")
    
    return "\n".join(lines)
