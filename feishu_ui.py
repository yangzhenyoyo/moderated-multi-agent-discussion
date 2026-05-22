"""
MMD 飞书 UI 组件
生成飞书 Interactive Card payload

使用方法：
from feishu_ui import generate_participant_selector_card, generate_config_card

card = generate_participant_selector_card("微服务架构选型")
# 使用 message tool 发送卡片到飞书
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