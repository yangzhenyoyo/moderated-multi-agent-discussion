#!/usr/bin/env python3
"""
MMD 技能安装脚本
执行方式: python3 install.py

安装流程：
1. 检测飞书 capabilities 配置
2. 创建讨论记录目录
3. 初始化 config.json 和 index.json
"""

import json
import os
import shutil
from datetime import datetime

# 路径配置
OPENCLAW_CONFIG = os.path.expanduser("~/.openclaw/openclaw.json")
BACKUP_DIR = os.path.expanduser("~/.openclaw/backup")

def print_banner():
    print("=" * 60)
    print("  MMD (Moderated Multi-Agent Discussion) 技能安装")
    print("=" * 60)
    print()

def get_skill_root():
    """获取 Skill 安装根目录（install.py 所在目录）"""
    return os.path.dirname(os.path.abspath(__file__))

def load_openclaw_config():
    """加载 OpenClaw 配置"""
    with open(OPENCLAW_CONFIG, 'r') as f:
        return json.load(f)

def save_openclaw_config(config):
    """保存 OpenClaw 配置"""
    with open(OPENCLAW_CONFIG, 'w') as f:
        json.dump(config, f, indent=2, ensure_ascii=False)

def backup_file(filepath):
    """备份文件"""
    os.makedirs(BACKUP_DIR, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = os.path.basename(filepath)
    backup_path = os.path.join(BACKUP_DIR, f"{filename}.bak_{timestamp}")
    shutil.copy2(filepath, backup_path)
    return backup_path

def check_feishu_capabilities(config):
    """检查飞书 capabilities 配置"""
    feishu = config.get('channels', {}).get('feishu', {})
    caps = feishu.get('capabilities', [])
    
    if 'inlineButtons' in caps:
        return False, "已配置"
    return True, "未配置"

def auto_fix_feishu_capabilities(config):
    """自动修复飞书 capabilities 配置"""
    feishu = config.get('channels', {}).get('feishu', {})
    feishu['capabilities'] = ['inlineButtons']
    return config

def print_manual_instructions():
    """打印手动操作指南"""
    print()
    print("-" * 60)
    print("  手动修改指南")
    print("-" * 60)
    print()
    print("1. 打开配置文件: ~/.openclaw/openclaw.json")
    print()
    print("2. 找到 'channels' -> 'feishu' 部分，添加或修改:")
    print()
    print('   "channels": {')
    print('     "feishu": {')
    print('       "capabilities": ["inlineButtons"]')
    print('     }')
    print('   }')
    print()
    print("3. 保存文件")
    print()
    print("4. 重启 Gateway:")
    print("   /Users/yangzhen/.npm-global/bin/openclaw gateway restart")
    print()
    print("-" * 60)

def verify_feishu_capabilities():
    """验证飞书 capabilities 配置"""
    try:
        with open(OPENCLAW_CONFIG, 'r') as f:
            config = json.load(f)
        feishu = config.get('channels', {}).get('feishu', {})
        caps = feishu.get('capabilities', [])
        
        if 'inlineButtons' in caps:
            return True, "验证通过：capabilities 已正确配置"
        return False, "验证失败：capabilities 未包含 inlineButtons"
    except Exception as e:
        return False, f"验证失败：{str(e)}"

def setup_discussions_directory(skill_root):
    """创建讨论记录目录并初始化"""
    discussions_path = os.path.join(skill_root, 'mmd_discussions')
    
    # 创建目录
    os.makedirs(discussions_path, exist_ok=True)
    
    # 初始化 index.json
    index_path = os.path.join(discussions_path, 'index.json')
    if not os.path.exists(index_path):
        with open(index_path, 'w', encoding='utf-8') as f:
            json.dump({'discussions': []}, f, indent=2, ensure_ascii=False)
    
    return discussions_path

def update_config_storage_path(skill_root):
    """更新 config.json 中的 storage.path"""
    config_path = os.path.join(skill_root, 'config.json')
    
    if os.path.exists(config_path):
        with open(config_path, 'r', encoding='utf-8') as f:
            config = json.load(f)
    else:
        # 创建默认配置
        config = {
            'defaults': {
                'max_rounds': {'value': 5, 'description': '最大讨论轮数', 'range': [1, 10], 'type': 'integer'},
                'round_timeout_ms': {'value': 120000, 'description': '单轮超时时间（毫秒）', 'range': [30000, 600000], 'type': 'integer'},
                'consensus_threshold': {'value': 'all', 'description': '共识达成条件', 'options': ['all', 'majority'], 'type': 'enum'},
                'summary_style': {'value': 'brief', 'description': '摘要风格', 'options': ['brief', 'detailed'], 'type': 'enum'},
                'auto_archive_days': {'value': 3, 'description': '自动清理天数（0=禁用）', 'range': [0, 365], 'type': 'integer'}
            },
            'participants': [
                {'name': '后端码农', 'agentId': 'backend-engineer', 'accountId': 'be'},
                {'name': '前端码农', 'agentId': 'frontend-engineer', 'accountId': 'fe'},
                {'name': '需求分析大师', 'agentId': 'requirements-analyst', 'accountId': 'ra'},
                {'name': '产品经理', 'agentId': 'product-manager', 'accountId': 'pm'},
                {'name': '项目经理', 'agentId': 'project-manager', 'accountId': 'pmgr'},
                {'name': '测试大师', 'agentId': 'test-engineer', 'accountId': 'qa'},
                {'name': '老马', 'agentId': 'musk', 'accountId': 'musk'}
            ]
        }
    
    # 更新 storage.path
    discussions_path = os.path.join(skill_root, 'mmd_discussions')
    config['storage'] = {
        'path': discussions_path,
        'format': 'structured'
    }
    
    with open(config_path, 'w', encoding='utf-8') as f:
        json.dump(config, f, indent=2, ensure_ascii=False)
    
    return config_path

def main():
    print_banner()
    
    skill_root = get_skill_root()
    print(f"[INFO] Skill 安装路径: {skill_root}")
    print()
    
    # Step 1: 检查飞书 capabilities 配置
    print("[1/4] 检查飞书配置...")
    try:
        config = load_openclaw_config()
    except FileNotFoundError:
        print(f"❌ OpenClaw 配置文件不存在: {OPENCLAW_CONFIG}")
        return
    except json.JSONDecodeError:
        print(f"❌ OpenClaw 配置文件格式错误: {OPENCLAW_CONFIG}")
        return
    
    needs_fix, status = check_feishu_capabilities(config)
    print(f"   状态: {status}")
    print()
    
    if needs_fix:
        # 显示问题和选项
        print("-" * 60)
        print("  ⚠️  检测到需要配置项")
        print("-" * 60)
        print()
        print("  missing: channels.feishu.capabilities")
        print("  required: [\"inlineButtons\"]")
        print("  reason: 启用飞书交互按钮，支持 MMD 参与者选择器")
        print()
        print("-" * 60)
        print("  请选择操作方式")
        print("-" * 60)
        print()
        print("  [1] 程序自动修复（推荐）")
        print("  [2] 手动修改")
        print("  [3] 跳过（稍后手动修改）")
        print()
        
        while True:
            choice = input("请输入选项 [1/2/3]: ").strip()
            if choice in ['1', '2', '3']:
                break
            print("请输入 1、2 或 3")
        
        print()
        
        if choice == '1':
            # 备份
            print("[2/4] 备份 OpenClaw 配置...")
            backup_path = backup_file(OPENCLAW_CONFIG)
            print(f"   ✅ 备份已保存: {backup_path}")
            print()
            
            # 修复
            print("[3/4] 应用配置修改...")
            config = auto_fix_feishu_capabilities(config)
            try:
                save_openclaw_config(config)
                print("   ✅ 配置已写入")
            except Exception as e:
                print(f"   ❌ 写入失败: {str(e)}")
                return
            print()
            
            # 验证
            print("[4/4] 验证配置...")
            success, message = verify_feishu_capabilities()
            print(f"   {message}")
            print()
            
            if not success:
                print("⚠️  配置验证失败，请检查备份文件并手动修复")
                return
                
        elif choice == '2':
            print_manual_instructions()
            print()
            input("请手动完成上述修改，完成后按 Enter 继续...")
            print()
            # 重新检查
            config = load_openclaw_config()
            needs_fix, status = check_feishu_capabilities(config)
            print(f"   状态: {status}")
            print()
            
            if needs_fix:
                print("⚠️  配置仍未修改，跳过此步骤")
                print()
        
        elif choice == '3':
            print("⏭️  跳过飞书配置修改")
            print()
    
    # Step 2: 设置讨论目录
    print("[设置] 创建讨论记录目录...")
    discussions_path = setup_discussions_directory(skill_root)
    print(f"   ✅ 目录已创建: {discussions_path}")
    print()
    
    # Step 3: 更新配置
    print("[设置] 更新配置文件...")
    config_path = update_config_storage_path(skill_root)
    print(f"   ✅ 配置已更新: {config_path}")
    print()
    
    # 完成
    print("=" * 60)
    print("  ✅ MMD 技能安装完成")
    print("=" * 60)
    print()
    print(f"  讨论记录目录: {discussions_path}")
    print()
    print("  接下来：")
    print("  1. 重启 Gateway 使飞书配置生效:")
    print("     /Users/yangzhen/.npm-global/bin/openclaw gateway restart")
    print("  2. 在 OpenClaw 中配置 discussion-master agent 使用本 skill")
    print()

if __name__ == "__main__":
    main()