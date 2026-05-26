#!/usr/bin/env python3
"""
同步飞书机器人显示名称到 config.json

用于 install 之后单独补充或更新飞书机器人名称。
执行方式：python3 sync_feishu_names.py
"""

import json
import os
import sys


def _get_openclaw_home():
    """获取 OpenClaw 根目录（优先 OPENCLAW_STATE_DIR 环境变量）"""
    return os.path.expanduser(os.environ.get('OPENCLAW_STATE_DIR', '~/.openclaw'))


def main():
    skill_root = os.path.dirname(os.path.abspath(__file__))

    # 加载 config
    config_path = os.path.join(skill_root, 'config.json')
    if not os.path.exists(config_path):
        print(f"❌ config.json 不存在: {config_path}")
        sys.exit(1)
    with open(config_path, 'r') as f:
        config = json.load(f)

    # 加载 openclaw 配置
    openclaw_path = os.path.join(_get_openclaw_home(), "openclaw.json")
    if not os.path.exists(openclaw_path):
        print(f"❌ openclaw.json 不存在: {openclaw_path}")
        sys.exit(1)
    with open(openclaw_path, 'r') as f:
        oc_config = json.load(f)

    feishu_accounts = oc_config.get('channels', {}).get('feishu', {}).get('accounts', {})

    # 导入 MMDEngine
    sys.path.insert(0, skill_root)
    from mmd_engine import MMDEngine

    updated = 0
    participants = config.get('participants', [])
    for p in participants:
        acct_id = p.get('accountId', '')
        if not acct_id:
            continue
        acct = feishu_accounts.get(acct_id, {})
        app_id = acct.get('appId', '')
        app_secret = acct.get('appSecret', '')
        if not app_id or not app_secret:
            print(f"   ⚠️  {p['name']} (accountId={acct_id}) 未配置飞书账号，跳过")
            continue
        bot_name = MMDEngine._get_feishu_bot_name(app_id, app_secret)
        if bot_name:
            p['feishu_name'] = bot_name
            updated += 1
            print(f"   ✅ {p['name']} → {bot_name}")
        else:
            print(f"   ⚠️  {p['name']} (accountId={acct_id}) 获取名称失败")

    if updated > 0:
        with open(config_path, 'w') as f:
            json.dump(config, f, indent=2, ensure_ascii=False)
        print(f"\n✅ 已更新 {updated} 个飞书机器人名称到 config.json")
    else:
        print("\nℹ️  无更新")


if __name__ == "__main__":
    main()
