#!/usr/bin/env python3
"""
MMD 技能安装脚本
执行方式: python3 install.py

安装流程：
1. 预检查 OpenClaw 配置（agent列表、权限、workspace）
2. 检测飞书 capabilities 配置
3. 创建讨论记录目录
4. 初始化 config.json 和 index.json
"""

import json
import os
import shutil
from datetime import datetime

# 路径配置
def _get_openclaw_home():
    """获取 OpenClaw 根目录（优先 OPENCLAW_STATE_DIR 环境变量）"""
    return os.path.expanduser(os.environ.get('OPENCLAW_STATE_DIR', '~/.openclaw'))

OPENCLAW_CONFIG = os.path.join(_get_openclaw_home(), "openclaw.json")
BACKUP_DIR = os.path.join(_get_openclaw_home(), "backup")

# 主持人 agent（运行时动态从 config.json 读取）
MODERATOR_AGENT = ''

# 记录备份路径（一次安装只备份一次）
backup_path = None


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


# ==================== 预检查 ====================

def check_openclaw_config():
    """检查 OpenClaw 配置文件是否存在"""
    if not os.path.exists(OPENCLAW_CONFIG):
        return False, f"❌ OpenClaw 配置文件不存在: {OPENCLAW_CONFIG}"
    return True, "✅ OpenClaw 配置文件存在"


def check_openclaw_config_format():
    """检查 OpenClaw 配置格式是否正确"""
    try:
        config = load_openclaw_config()
        return True, "✅ 配置格式正确"
    except json.JSONDecodeError as e:
        return False, f"❌ 配置格式错误: {str(e)}"
    except Exception as e:
        return False, f"❌ 读取配置失败: {str(e)}"


def check_agents_list(config):
    """检查 agents.list 是否配置"""
    agents_list = config.get('agents', {}).get('list', [])
    if not agents_list:
        return False, "❌ agents.list 为空或未配置"
    return True, f"✅ agents.list 存在（{len(agents_list)} 个 agents）"


def check_moderator_agent(config):
    """检查讨论主持人 agent 是否配置"""
    agents_list = config.get('agents', {}).get('list', [])
    agent_ids = [a.get('id') for a in agents_list]
    
    if MODERATOR_AGENT not in agent_ids:
        return False, f"❌ {MODERATOR_AGENT} agent 未配置（需要在 openclaw.json 中添加）"
    return True, f"✅ {MODERATOR_AGENT} agent 已配置"


def check_required_agents(config):
    """检查 MMD 需要的参与者 agents 是否都配置"""
    agents_list = config.get('agents', {}).get('list', [])
    agent_ids = [a.get('id') for a in agents_list]
    
    # 排除 moderator 自己
    available_agents = [a for a in agent_ids if a != MODERATOR_AGENT]
    
    if len(available_agents) < 2:
        return False, f"❌ 参与者 agents 少于 2 个，无法进行讨论"
    return True, f"✅ {len(available_agents)} 个参与者 agents 可用: {', '.join(available_agents)}"


def check_agent_permissions(config):
    """检查 agent 权限配置（subagents.allowAgents）
    
    优先级：
    1. 单个 agent 的 subagents.allowAgents（明确配置）
    2. agents.defaults.subagents.allowAgents（全局默认）
    """
    agents_list = config.get('agents', {}).get('list', [])
    defaults = config.get('agents', {}).get('defaults', {})
    
    # 全局默认配置
    global_allow = defaults.get('subagents', {}).get('allowAgents', [])
    
    for agent in agents_list:
        agent_id = agent.get('id')
        if agent_id == MODERATOR_AGENT:
            # 单 agent 明确配置
            agent_allow = agent.get('subagents', {}).get('allowAgents', [])
            
            if agent_allow:
                # 明确配置了，用它
                if '*' in agent_allow:
                    return True, "✅ moderator agent 权限正确（subagents.allowAgents: ['*']）"
                else:
                    return False, f"⚠️  {MODERATOR_AGENT} 的 subagents.allowAgents 有限制: {agent_allow}"
            elif global_allow and '*' in global_allow:
                # 用全局默认
                return True, "✅ moderator agent 权限正确（继承全局 defaults subagents）"
            else:
                return False, f"❌ {MODERATOR_AGENT} 缺少 subagents.allowAgents 配置（全局默认也无 *）"
    
    return False, f"❌ 未找到 {MODERATOR_AGENT} agent 配置"


def check_agent_workspaces(config):
    """检查所有 agents 的 workspace 是否存在"""
    agents_list = config.get('agents', {}).get('list', [])
    
    # 检查 moderator
    for agent in agents_list:
        if agent.get('id') == MODERATOR_AGENT:
            workspace = agent.get('workspace', '')
            if not workspace:
                return False, f"⚠️  {MODERATOR_AGENT} workspace 为空"
            if not os.path.exists(workspace):
                return False, f"⚠️  {MODERATOR_AGENT} workspace 不存在: {workspace}"
            return True, f"✅ {MODERATOR_AGENT} workspace 存在"
    
    return False, f"❌ 未找到 {MODERATOR_AGENT} agent"


def check_feishu_capabilities(config):
    """检查飞书 capabilities 配置"""
    feishu = config.get('channels', {}).get('feishu', {})
    caps = feishu.get('capabilities', [])
    
    if 'inlineButtons' in caps:
        return False, "✅ 飞书 capabilities 已配置"
    return True, "⚠️  飞书 capabilities 缺少 inlineButtons"


def auto_fix_feishu_capabilities(config):
    """自动修复飞书 capabilities 配置"""
    feishu = config.get('channels', {}).get('feishu', {})
    feishu['capabilities'] = ['inlineButtons']
    return config


# ==================== SOUL.md 路由检查 ====================

MMD_SECTION_TEMPLATE = """

---

## MMD 讨论路由

### 触发规则
- 用户说「讨论」「发起讨论」「让XX和XX讨论XX」→ 执行 MMD 讨论流程
- 用户说「配置」「/mmd config」→ 执行 MMD 配置管理
- 其他输入 → 默认响应

### 消息转发规则
- 如果消息以 `[MMD_RELAY]` 开头，直接输出 `[MMD_RELAY]` 后面的内容，不做任何处理
- 不分析、不修改、不询问用户
- 这是引擎的程序化调用，AI 只需要原样输出

### 自动化规则（核心）
- **讨论全程自动进行**，不需要用户协调
- **不要询问用户**"是否继续"、"是否汇总"
- 用户只回复「确认」或「改」，其他无需用户干预
- **不要手动调 sessions_spawn**——引擎替你完成

### 讨论流程
1. 解析用户输入（主题、参与者）
2. **必须先发送确认消息**，包含：主题、参与者列表、轮数
3. **等待用户回复「确认」**
4. 用户回复「改」 → 调整设置（轮数、换人、换主题）
5. 用户确认后 → **必须按以下格式调 exec，不得省略任何参数**：
   ```
   exec("python3 __ENGINE_PATH__ create <topic> <参与者列表> <max_rounds>")
   ← 返回 discussion_id
   exec("python3 __ENGINE_PATH__ spawn <discussion_id>")
   ← 引擎全自动跑完所有轮次，逐人直接发消息到飞书群
   ← 最后输出 ===RESULT=== 和 JSON
   ```
6. spawn 过程中**不需要你做任何事**（引擎自己发消息到群）
7. 看到 `===RESULT===` 后，从 JSON 中读取以下字段展示：
   - `topic`（主题）
   - `participants`（参与者——**只列这些人**，不能多也不能少）
   - `total_rounds`（轮数）
   - `consensus_reached`（是否达成共识）
   - 根据 `consensus_reached` 输出"已达成共识"或"存在分歧"

   **禁止行为**：
   - ❌ 不要自己调用参与者 agent 问观点
   - ❌ 不要自己生成汇总表格或引用 config.json 里未参与的人
   - ❌ 不要添加任何引擎输出之外的信息
   - ❌ spawn 报错时不要重试，直接展示错误信息

8. 用户说「看下讨论内容」「获取讨论记录」「把讨论内容发出来」→ 调 exec 调取：
   ```
   exec("python3 __ENGINE_PATH__ get <discussion_id> [transcript|report|summary]")
   ← 返回 ===CONTENT_START=== 和文件内容
   ```
   读取 `===CONTENT_START===` 和 `===CONTENT_END===` 之间的内容，直接展示给用户。

**⚠️ 重要规则（必须遵守）：**
- 用户确认前不得调 exec
- max_rounds 必须传用户确认的轮数，不得省略
- 引擎输出什么就展示什么，不要自己补充
- spawn 报错即停止，不要重试
"""


def get_moderator_workspace(config):
    """获取 moderator agent 的 workspace 路径"""
    global MODERATOR_AGENT
    agents_list = config.get('agents', {}).get('list', [])
    for agent in agents_list:
        if agent.get('id') == MODERATOR_AGENT:
            return agent.get('workspace', '')
    return ''


def get_soul_path(config):
    """获取 moderator 的 SOUL.md 路径"""
    workspace = get_moderator_workspace(config)
    if workspace:
        return os.path.join(workspace, 'SOUL.md')
    return ''


def remove_old_mmd_section(content):
    """移除旧的 MMD 相关段落（## MMD 开头的段落）"""
    lines = content.split('\n')
    result = []
    skip = False
    for line in lines:
        if line.strip() == '## MMD 讨论路由' or line.strip() == '## MMD':
            skip = True
            continue
        if skip:
            if line.startswith('## ') and line != '## MMD 讨论路由':
                skip = False
        if not skip:
            result.append(line)
    return '\n'.join(result)


def check_soul_routing(config):
    """检查 SOUL.md 是否有 MMD 路由配置"""
    global MODERATOR_AGENT
    soul_path = get_soul_path(config)
    
    if not soul_path:
        return True, "❌ moderator workspace 为空"
    
    if not os.path.exists(soul_path):
        return True, "⚠️ SOUL.md 不存在，将自动创建"
    
    with open(soul_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    has_mmd = '## MMD' in content or 'MMD 讨论' in content
    has_new_flow = 'mmd_engine.py' in content or 'exec(' in content
    has_placeholder = '__ENGINE_PATH__' in content

    if has_mmd and has_new_flow and has_placeholder:
        return False, "✅ SOUL.md MMD 路由已是最新版本"

    if has_mmd and has_new_flow and not has_placeholder:
        return True, "⚠️ SOUL.md 引擎路径是旧式硬编码，需更新"

    if has_mmd and not has_new_flow:
        return True, "⚠️ SOUL.md MMD 路由需更新为引擎驱动版本"

    if 'sessions_spawn' in content:
        return True, "⚠️ SOUL.md 需从 sessions_spawn 升级为引擎驱动版本"

    return True, "⚠️ SOUL.md 缺少 MMD 路由"


def auto_fix_soul_routing(config):
    """自动修复 SOUL.md 路由配置（移除旧内容 + 添加新内容）"""
    soul_path = get_soul_path(config)
    
    if not soul_path:
        return False, "moderator workspace 为空"
    
    # 确保目录存在
    workspace = os.path.dirname(soul_path)
    os.makedirs(workspace, exist_ok=True)
    
    # 读取现有内容
    if os.path.exists(soul_path):
        with open(soul_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # 移除旧的 MMD 段落
        if '## MMD' in content or 'MMD 讨论' in content:
            content = remove_old_mmd_section(content)
            print("   ⚠️  已清除旧的 MMD 路由配置")
    else:
        content = ""
        print("   ℹ️  SOUL.md 不存在，将创建新文件")
    
    # 追加新的 MMD 路由
    content = content.rstrip() + MMD_SECTION_TEMPLATE
    
    with open(soul_path, 'w', encoding='utf-8') as f:
        f.write(content)
    
    return True, "SOUL.md MMD 路由已更新"


def verify_soul_routing():
    """验证 SOUL.md 路由配置"""
    try:
        config = load_openclaw_config()
        soul_path = get_soul_path(config)
        
        if not soul_path or not os.path.exists(soul_path):
            return False, "❌ SOUL.md 不存在"
        
        with open(soul_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        has_mmd = '## MMD' in content or 'MMD 讨论' in content
        has_exec_flow = 'mmd_engine.py' in content or 'exec(' in content
        has_confirmation = '确认' in content and ('必须先' in content or '不要跳过' in content)
        
        if has_mmd and has_exec_flow and has_confirmation:
            return True, "✅ SOUL.md 路由验证通过"
        elif has_mmd:
            return False, "⚠️ SOUL.md 有 MMD 配置但不完整"
        else:
            return False, "❌ SOUL.md 缺少 MMD 路由"
    except Exception as e:
        return False, f"❌ 验证失败：{str(e)}"


def get_soul_routing_preview(config):
    """生成 SOUL.md 路由改动的预览"""
    soul_path = get_soul_path(config)
    
    preview_lines = []
    preview_lines.append("  改动预览:")
    preview_lines.append("")
    preview_lines.append(f"  文件: {soul_path}")
    preview_lines.append("")
    preview_lines.append("  内容:")
    preview_lines.append("    ## MMD 讨论路由")
    preview_lines.append("    ### 触发规则")
    preview_lines.append("    - 用户说「讨论」... → 执行 MMD 讨论流程")
    preview_lines.append("    ...")
    preview_lines.append("")
    preview_lines.append("  关键配置:")
    preview_lines.append("    ✅ 自动规则：全程自动，无需用户协调")
    preview_lines.append("    ✅ 确认规则：必须先确认再 exec")
    preview_lines.append("    ✅ 引擎驱动：mmd_engine.py spawn 完成调度")
    preview_lines.append("")
    
    return "\n".join(preview_lines)


def print_soul_routing_manual_instructions():
    """打印 SOUL.md 路由的手动操作指南"""
    print()
    print("-" * 60)
    print("  手动修改指南")
    print("-" * 60)
    print()
    print("1. 找到 moderator agent 的 SOUL.md 文件")
    print("   （在 openclaw.json 中查找 moderator workspace）")
    print()
    print("2. 在文件末尾添加 MMD 讨论路由内容:")
    print()
    print("   ---")
    print()
    print("   ## MMD 讨论路由")
    print()
    print("   ### 触发规则")
    print("   - 用户说「讨论」「发起讨论」... → 执行 MMD 讨论流程")
    print("   ...")
    print()
    print("   ### 自动化规则（核心）")
    print("   - 讨论全程自动进行，不需要用户协调")
    print("   - 不要询问用户「是否继续」")
    print("   - 用户只回复「确认」或「改」")
    print()
    print("   ### 讨论流程")
    print("   1. 解析输入（主题、参与者）")
    print("   2. 必须先发送确认消息")
    print("   3. 等待用户回复「确认」")
    print("   4. 用户确认后 → exec 调引擎处理")
    print()
    print("-" * 60)


def _handle_soul_routing(config, backup_path):
    """处理 SOUL.md 路由配置（供 main 调用）"""
    print()
    print("-" * 60)
    print("  ⚠️  配置项：SOUL.md MMD 路由")
    print("-" * 60)
    print()
    print(get_soul_routing_preview(config))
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
        # 已备份，直接应用
        success, msg = auto_fix_soul_routing(config)
        if success:
            print(f"   ✅ {msg}")
        else:
            print(f"   ❌ {msg}")
            return False
        print()
        
        # 验证
        success, message = verify_soul_routing()
        print(f"   {message}")
        print()
        
        if not success:
            print("⚠️  配置验证失败，请检查备份文件并手动修复")
            return False
        return True
            
    elif choice == '2':
        print_soul_routing_manual_instructions()
        print()
        input("请手动完成上述修改，完成后按 Enter 继续...")
        print()
        # 重新检查
        needs_fix, status = check_soul_routing(load_openclaw_config())
        print(f"   状态: {status}")
        print()
        
        if needs_fix:
            print("⚠️  配置仍未修改，跳过此步骤")
            return False
        return True
    
    elif choice == '3':
        print("⏭️  跳过 SOUL.md 路由配置")
        return False


def get_skill_path_for_binding():
    """获取用于绑定到 agent 的 skill 路径"""
    return os.path.join(_get_openclaw_home(), "skills", "moderated-multi-agent-discussion")


def resolve_engine_path():
    """解析 mmd_engine.py 的实际部署路径"""
    skill_dir = os.path.expanduser(get_skill_path_for_binding())
    return os.path.join(skill_dir, 'mmd_engine.py')


def process_skill_placeholder():
    """将部署的 SKILL.md 中的 __ENGINE_PATH__ 替换为实际路径"""
    skill_dir = os.path.expanduser(get_skill_path_for_binding())
    skill_md = os.path.join(skill_dir, 'SKILL.md')
    engine_path = resolve_engine_path()

    if not os.path.exists(skill_md):
        print(f"   ⚠️  部署的 SKILL.md 不存在: {skill_md}")
        return

    with open(skill_md, 'r', encoding='utf-8') as f:
        content = f.read()

    if '__ENGINE_PATH__' in content:
        content = content.replace('__ENGINE_PATH__', engine_path)
        with open(skill_md, 'w', encoding='utf-8') as f:
            f.write(content)
        print(f"   ✅ 引擎路径已替换: {engine_path}")
    else:
        print("   ℹ️  已部署 SKILL.md 无占位符，跳过")


def process_soul_placeholder():
    """将 SOUL.md 中的引擎路径统一替换为部署路径（支持占位符和旧式硬编码）"""
    config = load_openclaw_config()
    soul_path = get_soul_path(config)
    engine_path = resolve_engine_path()

    if not soul_path or not os.path.exists(soul_path):
        print(f"   ⚠️  SOUL.md 不存在，跳过")
        return

    with open(soul_path, 'r', encoding='utf-8') as f:
        soul_content = f.read()

    # Case 1: __ENGINE_PATH__ 占位符 → 直接替换
    if '__ENGINE_PATH__' in soul_content:
        soul_content = soul_content.replace('__ENGINE_PATH__', engine_path)
        changed = True
        mode = "占位符"
    else:
        # Case 2: 查找旧式硬编码路径 exec("python3 <旧路径>/mmd_engine.py ...")
        pattern = r'(exec\("python3\s+).*?mmd_engine\.py'
        new_soul = re.sub(pattern, r'' + engine_path, soul_content)
        changed = (new_soul != soul_content)
        if changed:
            soul_content = new_soul
            mode = "硬编码路径"
    
    if changed:
        with open(soul_path, 'w', encoding='utf-8') as f:
            f.write(soul_content)
        print(f"   ✅ SOUL.md 引擎路径已更新（{mode}）: {engine_path}")
    else:
        print("   ℹ️  SOUL.md 引擎路径无需更新")


def copy_skill_files(skill_root):
    """复制技能文件到 OpenClaw skill 目录"""
    skill_dir = os.path.expanduser(get_skill_path_for_binding())
    os.makedirs(skill_dir, exist_ok=True)

    files_to_copy = ['SKILL.md', 'mmd_engine.py', 'install.py', 'config.json']
    copied = 0
    for fname in files_to_copy:
        src = os.path.join(skill_root, fname)
        dst = os.path.join(skill_dir, fname)
        if os.path.exists(src):
            if os.path.realpath(src) == os.path.realpath(dst):
                print(f"   ℹ️  {fname} 已是最新（来源和目标相同）")
                copied += 1
                continue
            shutil.copy2(src, dst)
            copied += 1
            print(f"   ✅ {fname}")

    print(f"   ℹ️  共复制 {copied} 个文件到 {skill_dir}")
    return skill_dir


def check_moderator_skill_bound(config):
    """检查 moderator agent 是否绑定了 MMD skill"""
    global MODERATOR_AGENT
    if not MODERATOR_AGENT:
        return False, "❌ 未指定 moderator agent"
    
    agents_list = config.get('agents', {}).get('list', [])
    skill_path = get_skill_path_for_binding()
    
    for agent in agents_list:
        if agent.get('id') == MODERATOR_AGENT:
            skills = agent.get('skills', [])
            expanded_path = os.path.expanduser(skill_path)
            for s in skills:
                if s == skill_path or s == expanded_path or os.path.expanduser(s) == expanded_path:
                    return False, "✅ moderator agent 已绑定 MMD skill"
            return True, f"⚠️  {MODERATOR_AGENT} 未绑定 MMD skill"
    
    return True, f"❌ 未找到 {MODERATOR_AGENT} agent"


def auto_fix_moderator_skill(config):
    """自动绑定 MMD skill 到 moderator agent"""
    global MODERATOR_AGENT
    agents_list = config.get('agents', {}).get('list', [])
    skill_path = get_skill_path_for_binding()
    
    for agent in agents_list:
        if agent.get('id') == MODERATOR_AGENT:
            if 'skills' not in agent:
                agent['skills'] = []
            if skill_path not in agent['skills']:
                agent['skills'].append(skill_path)
            break
    return config


def verify_moderator_skill_bound():
    """验证 skill 是否已绑定到 moderator"""
    try:
        config = load_openclaw_config()
        agents_list = config.get('agents', {}).get('list', [])
        skill_path = get_skill_path_for_binding()
        expanded_path = os.path.expanduser(skill_path)
        
        for agent in agents_list:
            if agent.get('id') == MODERATOR_AGENT:
                skills = agent.get('skills', [])
                for s in skills:
                    if s == skill_path or s == expanded_path or os.path.expanduser(s) == expanded_path:
                        return True, "✅ MMD skill 绑定验证通过"
                return False, "❌ MMD skill 未绑定"
        return False, f"❌ 未找到 {MODERATOR_AGENT} agent"
    except Exception as e:
        return False, f"❌ 验证失败：{str(e)}"


def _handle_feishu_capabilities(config, backup_path):
    """处理飞书 capabilities 配置（供 main 调用）"""
    print()
    print("-" * 60)
    print("  ⚠️  配置项：channels.feishu.capabilities")
    print("-" * 60)
    print()
    print("  missing: channels.feishu.capabilities")
    print('  required: ["inlineButtons"]')
    print("  reason: 启用飞书交互按钮，支持 MMD 参与者选择器")
    print()
    print(get_feishu_capabilities_preview(config))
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
        # 已备份，直接应用
        config = auto_fix_feishu_capabilities(config)
        try:
            save_openclaw_config(config)
            print("   ✅ 配置已写入")
        except Exception as e:
            print(f"   ❌ 写入失败: {str(e)}")
            return False
        print()
        
        # 验证
        success, message = verify_feishu_capabilities()
        print(f"   {message}")
        print()
        
        if not success:
            print("⚠️  配置验证失败，请检查备份文件并手动修复")
            return False
        return True
            
    elif choice == '2':
        print_manual_instructions()
        print()
        input("请手动完成上述修改，完成后按 Enter 继续...")
        print()
        # 重新检查
        needs_fix, status = check_feishu_capabilities(load_openclaw_config())
        print(f"   状态: {status}")
        print()
        
        if needs_fix:
            print("⚠️  配置仍未修改，跳过此步骤")
            return False
        return True
    
    elif choice == '3':
        print("⏭️  跳过飞书配置修改")
        return False


def _handle_skill_binding(config, backup_path):
    """处理 skill 绑定配置（供 main 调用）"""
    print()
    print("-" * 60)
    print("  ⚠️  配置项：agents.list[moderator].skills")
    print("-" * 60)
    print()
    print("  missing: agents.list[moderator].skills")
    print(f'  required: ["{get_skill_path_for_binding()}"]')
    print("  reason: MMD skill 未绑定到主持人 agent，无法正常执行讨论协议")
    print()
    print(get_skill_bind_preview(config))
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
        # 已备份，直接应用
        config = auto_fix_moderator_skill(config)
        try:
            save_openclaw_config(config)
            print("   ✅ 配置已写入")
        except Exception as e:
            print(f"   ❌ 写入失败: {str(e)}")
            return False
        print()
        
        # 验证
        success, message = verify_moderator_skill_bound()
        print(f"   {message}")
        print()
        
        if not success:
            print("⚠️  配置验证失败，请检查备份文件并手动修复")
            return False
        return True
            
    elif choice == '2':
        print_skill_bind_manual_instructions()
        print()
        input("请手动完成上述修改，完成后按 Enter 继续...")
        print()
        # 重新检查
        needs_fix, status = check_moderator_skill_bound(load_openclaw_config())
        print(f"   状态: {status}")
        print()
        
        if needs_fix:
            print("⚠️  配置仍未修改，跳过此步骤")
            return False
        return True
    
    elif choice == '3':
        print("⏭️  跳过 Skill 绑定")
        return False


def get_feishu_capabilities_preview(config):
    """生成飞书 capabilities 改动的预览"""
    feishu = config.get('channels', {}).get('feishu', {})
    current = feishu.get('capabilities', [])
    
    preview_lines = []
    preview_lines.append("  改动预览:")
    preview_lines.append("")
    
    if not current:
        preview_lines.append('    channels.feishu.capabilities = ["inlineButtons"]')
    elif isinstance(current, list):
        preview_lines.append(f"    channels.feishu.capabilities: {current}")
        preview_lines.append("                               ↓")
        new_val = current + ['inlineButtons'] if 'inlineButtons' not in current else current
        preview_lines.append(f"                               {new_val}")
    else:
        preview_lines.append(f"    channels.feishu.capabilities: {current} (类型错误，应为数组)")
    
    preview_lines.append("")
    return "\n".join(preview_lines)


def get_skill_bind_preview(config):
    """生成 skill 绑定改动的预览"""
    global MODERATOR_AGENT
    agents_list = config.get('agents', {}).get('list', [])
    skill_path = get_skill_path_for_binding()
    
    preview_lines = []
    preview_lines.append("  改动预览:")
    preview_lines.append("")
    
    for agent in agents_list:
        if agent.get('id') == MODERATOR_AGENT:
            current_skills = agent.get('skills', [])
            agent_idx = agents_list.index(agent)
            
            if not current_skills:
                preview_lines.append(f'    agents.list[{agent_idx}].skills = ["{skill_path}"]')
            else:
                preview_lines.append(f"    agents.list[{agent_idx}].skills: {current_skills}")
                preview_lines.append("                                 ↓")
                new_skills = current_skills + [skill_path] if skill_path not in current_skills else current_skills
                preview_lines.append(f"                                 {new_skills}")
            break
    
    preview_lines.append("")
    preview_lines.append(f"  skill 路径: {skill_path}")
    preview_lines.append("")
    
    return "\n".join(preview_lines)


def print_skill_bind_manual_instructions():
    """打印 skill 绑定的手动操作指南"""
    skill_path = get_skill_path_for_binding()
    print()
    print("-" * 60)
    print("  手动修改指南")
    print("-" * 60)
    print()
    print(f"1. 打开配置文件: {OPENCLAW_CONFIG}")
    print()
    print("2. 找到 agents.list 中 moderator agent 的配置，添加 skills 字段:")
    print()
    print("   {\n", end="")
    print(f'     "id": "{MODERATOR_AGENT}",\n', end="")
    print(f'     "skills": ["{skill_path}"],\n', end="")
    print("     ...其他字段...\n", end="")
    print("   }")
    print()
    print("3. 保存文件")
    print()
    print("4. 重启 Gateway:")
    print("   openclaw gateway restart")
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
            return True, "✅ 飞书 capabilities 验证通过"
        return False, "❌ 飞书 capabilities 未包含 inlineButtons"
    except Exception as e:
        return False, f"❌ 验证失败：{str(e)}"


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
    print("   openclaw gateway restart")
    print()
    print("-" * 60)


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


def _generate_participants_from_agents(moderator: str) -> list:
    """从 openclaw.json agents 列表生成参与者（排除 moderator 自己）

    自动从 bindings 字段匹配飞书 accountId，匹配不到则留空。
    """
    try:
        oc_config = load_openclaw_config()
        agents_list = oc_config.get('agents', {}).get('list', [])
        bindings = oc_config.get('bindings', [])

        # 从 bindings 构建 agentId → feishu accountId 映射
        account_map = {}
        for b in bindings:
            m = b.get('match', {})
            if m.get('channel') == 'feishu':
                account_map[b['agentId']] = m['accountId']

        participants = []
        for agent in agents_list:
            agent_id = agent.get('id')
            if not agent_id or agent_id == moderator:
                continue
            name = agent.get('name', agent_id)
            emoji = agent.get('identity', {}).get('emoji', '')
            display_name = f"{emoji} {name}" if emoji else name
            participants.append({
                'name': display_name,
                'agentId': agent_id,
                'accountId': account_map.get(agent_id, ""),
                'feishu_name': ""
            })
        return participants
    except Exception:
        return []


def _configure_account_mapping(participants: list, feishu_accounts: dict) -> list:
    """交互步骤：让用户为参与者手动关联飞书账号"""
    need = [(i, p) for i, p in enumerate(participants) if not p.get('accountId')]
    if not need:
        return participants

    available = sorted(k for k in feishu_accounts.keys()
                       if k not in ('main', 'discussion-master'))
    if not available:
        print("   ⚠️  无可用飞书账号，跳过手动关联")
        return participants

    print()
    print("-" * 60)
    print("  🔗 手动关联飞书账号")
    print("-" * 60)
    print()
    print("  无法自动匹配以下参与者的飞书账号：")
    print()
    for idx, (_, p) in enumerate(need):
        print(f"  [{idx + 1}] {p['name']} ({p['agentId']})")
    print()
    print(f"  可用飞书账号: {', '.join(available)}")
    print()
    print("  输入格式：按上述顺序输入对应的飞书账号 key，逗号分隔")
    print("  如: be,fe,ra,pm,pmgr,qa,arch")
    print("  直接回车跳过")
    print()

    choice = input("  请输入: ").strip()
    if not choice:
        return participants

    keys = [k.strip() for k in choice.split(',')]
    for i, (orig_idx, p) in enumerate(need):
        if i < len(keys) and keys[i] in feishu_accounts:
            participants[orig_idx]['accountId'] = keys[i]
            print(f"    ✅ {p['name']} → {keys[i]}")

    return participants


def update_config_storage_path(skill_root):
    """更新 config.json 中的 storage.path，自动生成参与者"""
    config_path = os.path.join(skill_root, 'config.json')

    # 从 config.json 读取 moderator agent（必须已选择）
    mmd_cfg = load_mmd_config(skill_root)
    moderator = mmd_cfg.get('moderator_agent')
    if not moderator:
        print("❌ 错误：未找到 moderator_agent 配置")
        print(f"   请先运行安装脚本：python3 install.py")
        return config_path

    # 加载现有配置（模板或已安装的）
    if os.path.exists(config_path):
        with open(config_path, 'r', encoding='utf-8') as f:
            config = json.load(f)
    else:
        config = {}

    # Step 1: 参与者为空时自动从 openclaw.json 生成
    if not config.get('participants'):
        participants = _generate_participants_from_agents(moderator)
        config['participants'] = participants
        if participants:
            print(f"   ✅ 已自动生成 {len(participants)} 个参与者")
        else:
            print("   ⚠️  未能从 openclaw.json 生成参与者")

    # Step 2: 检查是否有未关联飞书账号的参与者，走手动配置
    participants = config.get('participants', [])
    if participants and any(not p.get('accountId') for p in participants):
        oc_cfg = load_openclaw_config()
        feishu_accounts = oc_cfg.get('channels', {}).get('feishu', {}).get('accounts', {})
        participants = _configure_account_mapping(participants, feishu_accounts)
        config['participants'] = participants

    # 确保必要字段存在
    config.setdefault('moderator_agent', moderator)
    config.setdefault('defaults', {})
    config.setdefault('openclaw_path', '')
    config.setdefault('storage', {})

    # 更新 storage.path
    config['storage']['path'] = 'mmd_discussions'
    config['storage']['format'] = 'structured'

    with open(config_path, 'w', encoding='utf-8') as f:
        json.dump(config, f, indent=2, ensure_ascii=False)

    return config_path


def run_preflight_checks():
    """执行所有预检查，返回 (ok_items, missing_items)"""
    print("[1/6] 预检查 OpenClaw 配置...")
    print()
    
    config = load_openclaw_config()
    checks = [
        ("配置文件存在", check_openclaw_config),
        ("配置格式正确", check_openclaw_config_format),
        ("agents.list 存在", lambda: check_agents_list(config)),
        ("moderator agent", lambda: check_moderator_agent(config)),
        ("参与者 agents", lambda: check_required_agents(config)),
        ("agent 权限", lambda: check_agent_permissions(config)),
        ("workspace 目录", lambda: check_agent_workspaces(config)),
    ]
    
    ok_items = []
    missing_items = []
    
    for name, check_fn in checks:
        passed, message = check_fn()
        if passed:
            ok_items.append((name, message))
        else:
            missing_items.append((name, message))
    
    # 打印 OK 项
    if ok_items:
        print("  ✅ 已配置:")
        for name, msg in ok_items:
            # 提取关键信息
            print(f"     - {msg}")
    
    # 打印 MISSING 项
    if missing_items:
        print()
        print("  ❌ 缺失配置:")
        for name, msg in missing_items:
            print(f"     - {msg}")
    
    print()
    return ok_items, missing_items


def load_mmd_config(skill_root):
    """加载 MMD 系统配置（从 skill 目录的 config.json）"""
    config_path = os.path.join(skill_root, 'config.json')
    if os.path.exists(config_path):
        with open(config_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    return {}

def save_mmd_config(skill_root, config):
    """保存配置到 skill 目录的 config.json（合并传入的字段）"""
    config_path = os.path.join(skill_root, 'config.json')
    if os.path.exists(config_path):
        with open(config_path, 'r', encoding='utf-8') as f:
            full_config = json.load(f)
    else:
        full_config = {}
    full_config.update(config)
    with open(config_path, 'w', encoding='utf-8') as f:
        json.dump(full_config, f, indent=2, ensure_ascii=False)


def detect_openclaw_path():
    """检测 openclaw 命令路径（环境变量优先 → PATH → 常见位置 → 用户交互）"""
    import shutil

    # 1. 环境变量最优先
    env_path = os.environ.get('OPENCLAW_PATH', '')
    if env_path:
        return env_path

    # 2. 在系统 PATH 中查找
    found = shutil.which('openclaw')
    if found:
        return found

    # 3. 常见安装路径（安装时用于提示用户，不算硬编码）
    common_paths = [
        '/usr/local/bin/openclaw',
        '/opt/homebrew/bin/openclaw',
        os.path.join(_get_openclaw_home(), "bin", "openclaw"),
        os.path.expanduser('~/.npm-global/bin/openclaw'),
    ]

    print("   ⚠️  openclaw 命令不在系统 PATH 中")
    print()
    print("     请选择或输入 openclaw 命令的路径：")
    print()

    options = common_paths.copy()
    for i, p in enumerate(options, 1):
        flag = " ✓" if os.path.exists(p) else ""
        print(f"     [{i}] {p}{flag}")

    print(f"     [{len(options) + 1}] 手动输入路径")
    print()

    while True:
        choice = input("  请输入选项 [1-{}]: ".format(len(options) + 1)).strip()
        if choice.isdigit():
            idx = int(choice) - 1
            if 0 <= idx < len(options):
                selected = options[idx]
                if os.path.exists(selected):
                    return selected
                retry = input("     路径不存在，确认仍使用？[y/N]: ").strip().lower()
                if retry == 'y':
                    return selected
            elif idx == len(options):
                manual = input("     请输入完整路径: ").strip()
                if manual:
                    return os.path.expanduser(manual)
        print("     请重新选择")

def get_feishu_agents(config):
    """获取配置了飞书的 agents"""
    feishu_accounts = config.get('channels', {}).get('feishu', {}).get('accounts', {})
    agents_list = config.get('agents', {}).get('list', [])
    
    feishu_agents = []
    for a in agents_list:
        aid = a.get('id', '')
        if aid in feishu_accounts:
            name = a.get('name', 'N/A')
            feishu_name = feishu_accounts.get(aid, {}).get('name') or name
            feishu_agents.append({
                'id': aid,
                'name': feishu_name,
                'feishu_name': feishu_accounts.get(aid, {}).get('name', 'N/A')
            })
    return feishu_agents

def select_moderator(config):
    """让用户选择有飞书配置的 moderator agent"""
    feishu_agents = get_feishu_agents(config)

    if not feishu_agents:
        print()
        print("-" * 60)
        print("  ❌ 未找到配置飞书的 agent")
        print("-" * 60)
        print()
        print("  没有 agent 配置了飞书账号，无法选择 Moderator。")
        print("  请先为至少一个 agent 配置飞书账号后重试。")
        print()
        return None

    print()
    print("-" * 60)
    print("  🔧 选择 Moderator Agent（必须配置飞书）")
    print("-" * 60)
    print()
    print("  以下 agents 已配置飞书账号，请选择作为主持人：")
    print()

    for i, a in enumerate(feishu_agents, 1):
        print(f"  [{i}] {a['id']} ({a['name']})")

    print()

    while True:
        choice = input("请选择 moderator agent [1-{}]: ".format(len(feishu_agents))).strip()
        if choice == '':
            print("❌ 必须选择 moderator agent，不能为空")
            continue
        try:
            idx = int(choice) - 1
            if 0 <= idx < len(feishu_agents):
                return feishu_agents[idx]['id']
        except ValueError:
            pass
        print(f"请输入 1-{len(feishu_agents)} 之间的数字")
    
def sync_feishu_names(skill_root) -> int:
    """同步飞书机器人显示名称到 config.json participants"""
    try:
        from mmd_engine import MMDEngine
    except ImportError:
        print("   ⚠️  无法导入 MMDEngine，跳过飞书名称同步")
        return 0

    config = load_mmd_config(skill_root)
    oc_config = load_openclaw_config()
    feishu_accounts = oc_config.get('channels', {}).get('feishu', {}).get('accounts', {})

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
            continue
        bot_name = MMDEngine._get_feishu_bot_name(app_id, app_secret)
        if bot_name:
            p['feishu_name'] = bot_name
            updated += 1
            print(f"   ✅ {p['name']} → {bot_name}")

    if updated > 0:
        save_mmd_config(skill_root, {'participants': participants})
    return updated


def _collect_aliases(skill_root):
    """交互步骤：为参与者录入常用别名（如"老马"→"musk"）"""
    config = load_mmd_config(skill_root)
    participants = config.get('participants', [])
    if not participants:
        return 0

    count = 0
    print()
    print("  ⚠️  以下参与者可录入常用别名，聊天时用别名也能找到对应的 agent。")
    print("  （如：老马 / 马哥 → musk，直接回车跳过）")
    print()
    for p in participants:
        name = p.get('feishu_name') or p.get('name', p.get('agentId', ''))
        default = ''
        if p.get('aliases'):
            default = ','.join(p['aliases'])
        prompt_text = f"  {name} (agentId={p['agentId']}) 别名："
        if default:
            prompt_text += f"[{default}] "
        alias_input = input(prompt_text).strip()
        if alias_input:
            p['aliases'] = [a.strip() for a in alias_input.replace('，', ',').split(',') if a.strip()]
            count += 1
        elif default:
            # 保留已有别名
            count += 1

    if count > 0:
        save_mmd_config(skill_root, {'participants': participants})
    return count


def main():
    print_banner()
    
    skill_root = get_skill_root()
    print(f"[INFO] Skill 安装路径: {skill_root}")
    print()
    
    # 先加载 OpenClaw 配置
    print("[配置] 加载 OpenClaw 配置...")
    try:
        config = load_openclaw_config()
        print("   ✅ 配置已加载")
    except Exception as e:
        print(f"   ❌ 加载失败: {str(e)}")
        return
    print()
    
    # Step 0: 选择/确认 moderator agent
    print("[0/6] 配置 Moderator Agent...")
    global MODERATOR_AGENT
    global backup_path
    existing_mmd = load_mmd_config(skill_root)
    if existing_mmd.get('moderator_agent'):
        MODERATOR_AGENT = existing_mmd['moderator_agent']
        print(f"   ✅ 已有配置: {MODERATOR_AGENT}")
        choice = input("  是否更换 Moderator Agent？[y/N]: ").strip().lower()
        if choice == 'y':
            MODERATOR_AGENT = select_moderator(config)
            if not MODERATOR_AGENT:
                return
            save_mmd_config(skill_root, {'moderator_agent': MODERATOR_AGENT})
        print(f"   ✅ 使用: {MODERATOR_AGENT}")
    else:
        MODERATOR_AGENT = select_moderator(config)
        if not MODERATOR_AGENT:
            return
        save_mmd_config(skill_root, {'moderator_agent': MODERATOR_AGENT})
        print(f"   ✅ 已选择: {MODERATOR_AGENT}")

    # Step 1: 预检查
    ok_items, missing_items = run_preflight_checks()
    
    if missing_items:
        print("=" * 60)
        print("  ⚠️  检测到缺失配置项")
        print("=" * 60)
        print()
        for name, msg in missing_items:
            print(f"  ❌ {name}: {msg}")
        print()
        print("  请修复上述问题后重新运行 install.py")
        print()
        return
    
    # Step 2: 检查所有需要修改的项
    print("[2/6] 检查需要修改的配置...")
    try:
        config = load_openclaw_config()
    except Exception as e:
        print(f"   ❌ 读取配置失败: {str(e)}")
        return
    
    # 收集所有需要修改的项
    items_to_fix = []
    
    needs_feishu, feishu_status = check_feishu_capabilities(config)
    if not needs_feishu:
        print("  ✅ 飞书 capabilities 已配置")
    else:
        print(f"  ⚠️  {feishu_status}")
        items_to_fix.append({'name': 'feishu_capabilities'})
    
    needs_skill, skill_status = check_moderator_skill_bound(config)
    if not needs_skill:
        print(f"  {skill_status}")
    else:
        print(f"  {skill_status}")
        items_to_fix.append({'name': 'skill_binding'})
    
    needs_soul, soul_status = check_soul_routing(config)
    if not needs_soul:
        print(f"  {soul_status}")
    else:
        print(f"  {soul_status}")
        items_to_fix.append({'name': 'soul_routing'})
    
    # 检查 openclaw 命令路径
    openclaw_path = detect_openclaw_path()
    save_mmd_config(skill_root, {'openclaw_path': openclaw_path})
    print(f"   ✅ openclaw 路径已保存: {openclaw_path}")
    
    print()
    
    # 如果有需要修改的项，先一次性备份
    if items_to_fix:
        print("-" * 60)
        print("  ⚠️  检测到需要修改的配置项")
        print("-" * 60)
        for item in items_to_fix:
            print(f"  - {item['name']}")
        print()
        print(f"  共 {len(items_to_fix)} 项配置待处理")
        print()
        
        # 一次性备份
        print("[2b/6] 备份 OpenClaw 配置文件（一次性）...")
        backup_path = backup_file(OPENCLAW_CONFIG)
        print(f"   ✅ 备份已保存: {backup_path}")
        print()
        
        # 挨个提示用户每个配置项的处理方式
        for item in items_to_fix:
            if item['name'] == 'feishu_capabilities':
                _handle_feishu_capabilities(config, backup_path)
            elif item['name'] == 'skill_binding':
                _handle_skill_binding(config, backup_path)
            elif item['name'] == 'soul_routing':
                _handle_soul_routing(config, backup_path)
    else:
        print("  ✅ 所有配置项已就绪，无需修改")
        print()
    
    # Step 3: 设置讨论目录
    print("[3/7] 创建讨论记录目录...")
    discussions_path = setup_discussions_directory(skill_root)
    print(f"   ✅ 目录已创建: {discussions_path}")
    print()
    
    # Step 4: 更新配置
    print("[4/7] 更新配置文件...")
    config_path = update_config_storage_path(skill_root)
    print(f"   ✅ 配置已更新: {config_path}")
    print()
    
    # Step 5: 处理引擎路径占位符
    print("[5/7] 处理引擎路径占位符...")
    process_skill_placeholder()
    process_soul_placeholder()
    print()

    # Step 6: 同步飞书机器人名称
    print("[6/7] 同步飞书机器人名称...")
    synced = sync_feishu_names(skill_root)
    if synced:
        print(f"   ✅ 已同步 {synced} 个飞书机器人名称到配置")
    else:
        print("   ℹ️  无需同步或跳过")
    print()

    # Step 7: 录入别名
    print("[7/7] 录入参与者别名...")
    alias_count = _collect_aliases(skill_root)
    if alias_count:
        print(f"   ✅ 已录入别名")
    else:
        print("   ℹ️  无需录入或跳过")
    print()

    # 完成（改 7→8）
    step_count = 7
    print("=" * 60)
    print("  ✅ MMD 技能安装完成")
    print("=" * 60)
    print()
    print(f"  讨论记录目录: {discussions_path}")
    print()
    print("  接下来：")
    print("  1. 重启 Gateway 使飞书配置生效:")
    print("     openclaw gateway restart")
    print(f"  2. 在 OpenClaw 中使用 {MODERATOR_AGENT} agent 发起讨论")
    print()
    if backup_path:
        print("=" * 60)
        print("  ⚠️  配置文件备份（如需恢复请查找以下文件）")
        print("=" * 60)
        print(f"  - {backup_path}")
        print("=" * 60)
    print()


if __name__ == "__main__":
    main()