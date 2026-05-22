#!/usr/bin/env python3
"""
MMD 轮次控制执行器
负责管理讨论流程、执行轮次、控制状态机
"""

import json
import os
from datetime import datetime
from typing import List, Dict, Optional

class MMDEngine:
    """MMD 讨论引擎"""
    
    def __init__(self, skill_root: str):
        self.skill_root = skill_root
        self.config = self._load_config()
        self.discussions_path = self.config.get('storage', {}).get('path', 
            os.path.join(skill_root, 'mmd_discussions'))
        
    def _load_config(self) -> dict:
        """加载配置文件"""
        config_path = os.path.join(self.skill_root, 'config.json')
        with open(config_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    
    def _get_participants(self) -> List[dict]:
        """获取参与者列表"""
        return self.config.get('participants', [])
    
    def _get_defaults(self) -> dict:
        """获取默认配置"""
        defaults = self.config.get('defaults', {})
        return {
            'max_rounds': defaults.get('max_rounds', {}).get('value', 5),
            'round_timeout_ms': defaults.get('round_timeout_ms', {}).get('value', 120000),
            'consensus_threshold': defaults.get('consensus_threshold', {}).get('value', 'all'),
            'summary_style': defaults.get('summary_style', {}).get('value', 'brief'),
        }
    
    # ==================== 讨论状态管理 ====================
    
    def create_discussion(self, topic: str, participant_ids: List[str]) -> str:
        """
        创建新讨论
        返回 discussion_id
        """
        timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        safe_topic = topic.replace(' ', '_')[:50]
        discussion_id = f"{timestamp}_{safe_topic}"
        
        # 创建讨论目录
        disc_dir = os.path.join(self.discussions_path, discussion_id)
        os.makedirs(disc_dir, exist_ok=True)
        
        # 创建 meta.json
        meta = {
            'id': discussion_id,
            'topic': topic,
            'created': datetime.now().isoformat(),
            'participants': participant_ids,
            'max_rounds': self._get_defaults()['max_rounds'],
            'current_round': 0,
            'status': 'initialized',
            'consensus_reached': False,
            'path': discussion_id
        }
        
        meta_path = os.path.join(disc_dir, 'meta.json')
        with open(meta_path, 'w', encoding='utf-8') as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)
        
        # 初始化 transcript
        transcript_path = os.path.join(disc_dir, 'transcript_full.md')
        with open(transcript_path, 'w', encoding='utf-8') as f:
            f.write(f"# 讨论记录：{topic}\n\n")
            f.write(f"创建时间：{meta['created']}\n")
            f.write(f"参与者：{', '.join(participant_ids)}\n\n")
            f.write("---\n\n")
        
        # 更新 index
        self._update_index(discussion_id, meta)
        
        return discussion_id
    
    def _update_index(self, discussion_id: str, meta: dict):
        """更新讨论索引"""
        index_path = os.path.join(self.discussions_path, 'index.json')
        with open(index_path, 'r', encoding='utf-8') as f:
            index = json.load(f)
        
        index['discussions'].append({
            'id': discussion_id,
            'created': meta['created'],
            'topic': meta['topic'],
            'participants': meta['participants'],
            'status': meta['status'],
            'path': discussion_id
        })
        
        with open(index_path, 'w', encoding='utf-8') as f:
            json.dump(index, f, indent=2, ensure_ascii=False)
    
    def update_discussion_status(self, discussion_id: str, status: str, 
                                 current_round: Optional[int] = None,
                                 consensus_reached: Optional[bool] = None):
        """更新讨论状态"""
        disc_dir = os.path.join(self.discussions_path, discussion_id)
        meta_path = os.path.join(disc_dir, 'meta.json')
        
        with open(meta_path, 'r', encoding='utf-8') as f:
            meta = json.load(f)
        
        meta['status'] = status
        if current_round is not None:
            meta['current_round'] = current_round
        if consensus_reached is not None:
            meta['consensus_reached'] = consensus_reached
        
        with open(meta_path, 'w', encoding='utf-8') as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)
        
        # 同时更新 index.json
        index_path = os.path.join(self.discussions_path, 'index.json')
        with open(index_path, 'r', encoding='utf-8') as f:
            index = json.load(f)
        
        for d in index['discussions']:
            if d['id'] == discussion_id:
                d['status'] = status
                if consensus_reached is not None:
                    d['consensus_reached'] = consensus_reached
                break
        
        with open(index_path, 'w', encoding='utf-8') as f:
            json.dump(index, f, indent=2, ensure_ascii=False)
    
    # ==================== 轮次执行 ====================
    
    def execute_round(self, discussion_id: str, round_num: int,
                      participant_inputs: Dict[str, str]) -> dict:
        """
        执行单轮讨论
        
        Args:
            discussion_id: 讨论ID
            round_num: 当前轮次
            participant_inputs: {participant_id:发言内容}
        
        Returns:
            round_summary: 本轮摘要
        """
        disc_dir = os.path.join(self.discussions_path, discussion_id)
        
        # 更新状态
        self.update_discussion_status(discussion_id, 'active', current_round=round_num)
        
        # 追加发言到 transcript
        transcript_path = os.path.join(disc_dir, 'transcript_full.md')
        with open(transcript_path, 'a', encoding='utf-8') as f:
            f.write(f"## 第 {round_num} 轮\n\n")
            for pid, content in participant_inputs.items():
                f.write(f"### {pid}\n{content}\n\n")
            f.write("---\n\n")
        
        # 生成摘要
        summary = self._generate_summary(participant_inputs)
        
        # 保存摘要
        summary_path = os.path.join(disc_dir, 'transcript_summary.md')
        with open(summary_path, 'w', encoding='utf-8') as f:
            f.write(f"# 讨论摘要（第 {round_num} 轮）\n\n")
            f.write(f"## 共识\n{summary.get('consensus', '暂无')}\n\n")
            f.write(f"## 分歧\n{summary.get('divergence', '暂无')}\n\n")
            f.write(f"## 关键观点\n")
            for pid, points in summary.get('key_points', {}).items():
                f.write(f"- {pid}: {points}\n")
        
        return summary
    
    def _generate_summary(self, participant_inputs: dict) -> dict:
        """生成轮次摘要（简化版，实际应该调用 LLM）"""
        all_content = ' '.join(participant_inputs.values())
        
        # 简化逻辑：检测是否一致
        unique_contents = set(participant_inputs.values())
        
        if len(unique_contents) == 1:
            consensus = list(unique_contents)[0][:100]
            divergence = "无"
        else:
            consensus = "无"
            divergence = "存在分歧，需要继续讨论"
        
        return {
            'consensus': consensus,
            'divergence': divergence,
            'key_points': {pid: content[:100] for pid, content in participant_inputs.items()}
        }
    
    # ==================== 共识检测 ====================
    
    def check_consensus(self, participant_inputs: dict, threshold: str = 'all') -> bool:
        """
        检测共识
        
        Args:
            participant_inputs: {participant_id: 发言内容}
            threshold: 'all' 或 'majority'
        
        Returns:
            是否达成共识
        """
        if threshold == 'all':
            return len(set(participant_inputs.values())) == 1
        elif threshold == 'majority':
            # 多数一致
            values = list(participant_inputs.values())
            unique = set(values)
            for v in unique:
                if values.count(v) > len(values) / 2:
                    return True
            return False
        return False
    
    # ==================== 最终报告 ====================
    
    def generate_final_report(self, discussion_id: str, 
                              round_summaries: List[dict]) -> str:
        """生成最终报告"""
        disc_dir = os.path.join(self.discussions_path, discussion_id)
        meta_path = os.path.join(disc_dir, 'meta.json')
        
        with open(meta_path, 'r', encoding='utf-8') as f:
            meta = json.load(f)
        
        report_path = os.path.join(disc_dir, 'report_final.md')
        with open(report_path, 'w', encoding='utf-8') as f:
            f.write(f"# 讨论报告：{meta['topic']}\n\n")
            f.write(f"## 基本信息\n")
            f.write(f"- 讨论时间：{meta['created']}\n")
            f.write(f"- 参与者：{', '.join(meta['participants'])}\n")
            f.write(f"- 轮数：{meta['current_round']}\n\n")
            
            f.write(f"## 已达成共识\n")
            for summary in round_summaries:
                if summary.get('consensus') != '无':
                    f.write(f"- {summary['consensus']}\n")
            if not any(s.get('consensus') != '无' for s in round_summaries):
                f.write("无\n")
            f.write("\n")
            
            f.write(f"## 分歧点\n")
            f.write(f"{round_summaries[-1].get('divergence', '无')}\n\n")
            
            f.write(f"## 主持人评议\n")
            f.write("请用户根据以上信息做出最终裁决。\n")
        
        # 更新状态
        self.update_discussion_status(discussion_id, 'completed')
        
        return report_path
    
    # ==================== 存档管理 ====================
    
    def archive_discussion(self, discussion_id: str):
        """转存讨论"""
        archive_path = os.path.join(self.discussions_path, 'mmd_archive', discussion_id)
        source_path = os.path.join(self.discussions_path, discussion_id)
        
        os.makedirs(os.path.dirname(archive_path), exist_ok=True)
        
        import shutil
        shutil.move(source_path, archive_path)
        
        # 更新 index
        index_path = os.path.join(self.discussions_path, 'index.json')
        with open(index_path, 'r', encoding='utf-8') as f:
            index = json.load(f)
        
        index['discussions'] = [d for d in index['discussions'] if d['id'] != discussion_id]
        
        with open(index_path, 'w', encoding='utf-8') as f:
            json.dump(index, f, indent=2, ensure_ascii=False)
    
    def cleanup_old_discussions(self, days: int = 3):
        """清理旧讨论"""
        if days <= 0:
            return
        
        cutoff = datetime.now().timestamp() - days * 86400
        
        index_path = os.path.join(self.discussions_path, 'index.json')
        with open(index_path, 'r', encoding='utf-8') as f:
            index = json.load(f)
        
        to_remove = []
        for d in index['discussions']:
            created = datetime.fromisoformat(d['created']).timestamp()
            if created < cutoff:
                to_remove.append(d['id'])
        
        for rid in to_remove:
            # 删除目录
            disc_path = os.path.join(self.discussions_path, rid)
            if os.path.exists(disc_path):
                import shutil
                shutil.rmtree(disc_path)
            
            # 从 index 移除
            index['discussions'] = [d for d in index['discussions'] if d['id'] != rid]
        
        with open(index_path, 'w', encoding='utf-8') as f:
            json.dump(index, f, indent=2, ensure_ascii=False)
        
        return len(to_remove)


# ==================== 主入口（测试用） ====================

def main():
    import sys
    
    skill_root = os.path.dirname(os.path.abspath(__file__))
    engine = MMDEngine(skill_root)
    
    if len(sys.argv) < 2:
        print("MMD Engine - 轮次控制执行器")
        print("用法:")
        print("  python3 mmd_engine.py create <topic> <participant1,participant2,...>")
        print("  python3 mmd_engine.py round <discussion_id> <round_num> <json_inputs>")
        print("  python3 mmd_engine.py status <discussion_id>")
        print("  python3 mmd_engine.py cleanup")
        return
    
    cmd = sys.argv[1]
    
    if cmd == 'create':
        topic = sys.argv[2] if len(sys.argv) > 2 else "测试讨论"
        participants = sys.argv[3].split(',') if len(sys.argv) > 3 else ["后端码农", "前端码农"]
        did = engine.create_discussion(topic, participants)
        print(f"讨论已创建: {did}")
    
    elif cmd == 'round':
        did = sys.argv[2]
        round_num = int(sys.argv[3])
        inputs = json.loads(sys.argv[4]) if len(sys.argv) > 4 else {}
        summary = engine.execute_round(did, round_num, inputs)
        print(f"第 {round_num} 轮完成:")
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    
    elif cmd == 'status':
        did = sys.argv[2]
        disc_dir = os.path.join(engine.discussions_path, did, 'meta.json')
        with open(disc_dir, 'r') as f:
            print(json.dumps(json.load(f), indent=2, ensure_ascii=False))
    
    elif cmd == 'cleanup':
        removed = engine.cleanup_old_discussions(engine._get_defaults().get('auto_archive_days', 3))
        print(f"清理完成，删除 {removed} 个讨论")


if __name__ == "__main__":
    main()