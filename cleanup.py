#!/usr/bin/env python3
"""
MMD 定时清理脚本
可配合 OpenClaw Cron 使用

使用方法：
1. 直接运行：python3 cleanup.py
2. OpenClaw Cron 配置：
   - 触发时间：每天 10:00
   - 命令：python3 /path/to/moderated-multi-agent-discussion/cleanup.py
"""

import os
import sys

# 添加项目路径到 sys.path
skill_root = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, skill_root)

from mmd_engine import MMDEngine

def main():
    skill_root = os.path.dirname(os.path.abspath(__file__))
    engine = MMDEngine(skill_root)
    
    # 从配置读取清理天数
    defaults = engine._get_defaults()
    auto_archive_days = defaults.get('auto_archive_days', 3)
    
    if auto_archive_days <= 0:
        print("自动清理已禁用")
        return
    
    # 执行清理
    removed_count = engine.cleanup_old_discussions(auto_archive_days)
    
    if removed_count > 0:
        print(f"已清理 {removed_count} 个过期讨论")
    else:
        print("无需清理")

if __name__ == "__main__":
    main()