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
        
        # 使用相对路径（兼容绝对路径）
        storage_path = self.config.get('storage', {}).get('path')
        if storage_path and os.path.isabs(storage_path):
            # 绝对路径，直接使用
            self.discussions_path = storage_path
        else:
            # 相对路径，基于 skill_root 计算
            self.discussions_path = os.path.join(skill_root, 'mmd_discussions')
        
    def _load_config(self) -> dict:
        """加载配置文件"""
        config_path = os.path.join(self.skill_root, 'config.json')
        with open(config_path, 'r', encoding='utf-8') as f:
            return json.load(f)
    
    def _get_participants(self) -> List[dict]:
        """获取参与者列表"""
        return self.config.get('participants', [])
    
    def _get_participant_name(self, agent_id: str) -> str:
        """根据 agentId 获取中文名称"""
        participants = self._get_participants()
        for p in participants:
            if p.get('agentId') == agent_id:
                return p.get('name', agent_id)
        return agent_id  # 默认返回 id
    
    def _get_defaults(self) -> dict:
        """获取默认配置"""
        defaults = self.config.get('defaults', {})
        return {
            'max_rounds': defaults.get('max_rounds', {}).get('value', 5),
            'round_timeout_ms': defaults.get('round_timeout_ms', {}).get('value', 120000),
            'consensus_threshold': defaults.get('consensus_threshold', {}).get('value', 'all'),
            'consensus_detection': defaults.get('consensus_detection', {}).get('value', 'auto'),
            'summary_style': defaults.get('summary_style', {}).get('value', 'brief'),
            'auto_archive_days': defaults.get('auto_archive_days', {}).get('value', 3),
        }
    
    # ==================== 讨论状态管理 ====================
    
    def create_discussion(self, topic: str, participant_ids: List[str], max_rounds: int = None) -> str:
        """
        创建新讨论
        
        Args:
            topic: 讨论主题
            participant_ids: 参与者 ID 列表
            max_rounds: 最大轮数（可选，默认使用系统配置）
        返回 discussion_id
        """
        timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
        safe_topic = topic.replace(' ', '_')[:50]
        discussion_id = f"{timestamp}_{safe_topic}"
        
        # 创建讨论目录
        disc_dir = os.path.join(self.discussions_path, discussion_id)
        os.makedirs(disc_dir, exist_ok=True)
        
        # 使用用户指定的轮数，否则使用系统默认
        if max_rounds is None:
            max_rounds = self._get_defaults()['max_rounds']
        
        # 创建 meta.json
        meta = {
            'id': discussion_id,
            'topic': topic,
            'created': datetime.now().isoformat(),
            'participants': participant_ids,
            'max_rounds': max_rounds,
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
            f.write(f"参与者：{', '.join([self._get_participant_name(pid) for pid in participant_ids])}\n\n")
            f.write("---\n\n")
        
        # 更新 index
        self._update_index(discussion_id, meta)
        
        return discussion_id
    
    def _update_index(self, discussion_id: str, meta: dict):
        """更新讨论索引"""
        index_path = os.path.join(self.discussions_path, 'index.json')
        if os.path.exists(index_path):
            with open(index_path, 'r', encoding='utf-8') as f:
                index = json.load(f)
        else:
            index = {'discussions': []}
        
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
        """更新讨论状态（同时更新 meta.json 和 index.json）"""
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
        
        # 同步更新 index.json
        index_path = os.path.join(self.discussions_path, 'index.json')
        if not os.path.exists(index_path):
            return
        with open(index_path, 'r', encoding='utf-8') as f:
            index = json.load(f)
        
        for d in index['discussions']:
            if d['id'] == discussion_id:
                d['status'] = status
                if consensus_reached is not None:
                    d['consensus_reached'] = consensus_reached
                if current_round is not None:
                    d['current_round'] = current_round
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
        """生成轮次摘要（基于关键词分析）"""
        if not participant_inputs:
            return {'consensus': '暂无', 'divergence': '暂无', 'key_points': {}}

        # 使用配置的共识检测模式
        detection_mode = self._get_defaults().get('consensus_detection', 'auto')
        consensus_result = self.check_consensus_with_mode(participant_inputs, detection_mode)
        has_consensus = consensus_result.get('consensus_reached', False)
        
        if has_consensus:
            # 提取共同观点的核心
            values = list(participant_inputs.values())
            consensus = values[0][:100] if values else '共识内容'
            divergence = "无"
        else:
            consensus = "无"
            # 检查是否有明显的分歧
            any_neg = any(self._has_disagreement_keywords(v) for v in participant_inputs.values())
            if any_neg:
                divergence = "存在分歧，需要进一步讨论"
            else:
                divergence = "存在观点差异，需要继续讨论"
        
        return {
            'consensus': consensus,
            'divergence': divergence,
            'key_points': {self._get_participant_name(pid): content[:100] for pid, content in participant_inputs.items()}
        }
    
    # ==================== 共识检测 ====================
    
    def _has_disagreement_keywords(self, text: str) -> bool:
        """检测是否包含反对类关键词"""
        negative_indicators = ['反对', '拒绝', '不适合', '不建议', '不好', '不倾向', '不行', '不可']
        text_lower = text.lower()
        return any(ind in text_lower for ind in negative_indicators)
    
    def _extract_core_topic(self, text: str) -> str:
        """提取核心主题词（基于关键词匹配）"""
        # 提取关键词列表（简化版）
        text_lower = text.lower()
        # 常见主题词
        topics = ['微服务', '单体', '架构', '前端', '后端', '数据库', '云', '部署', '服务', '模块']
        found = [t for t in topics if t in text_lower]
        return ','.join(found) if found else text[:10]  # 如果没找到关键词，用前10字符
    
    def _get_common_topics(self, topic_lists: List[str]) -> set:
        """获取所有参与者共同提到的主题"""
        # topic_lists 是每个参与者的主题字符串列表
        sets = [set(t.split(',')) for t in topic_lists if t]
        if not sets:
            return set()
        common = sets[0]
        for s in sets[1:]:
            common &= s  # 取交集
        return common
    
    def check_consensus(self, participant_inputs: dict, threshold: str = 'all') -> bool:
        """
        检测共识（基于关键词和语义分析）
        """
        if not participant_inputs:
            return False
        
        values = list(participant_inputs.values())
        
        if threshold == 'all':
            # 方案1：字符串完全相同
            if len(set(values)) == 1:
                return True
            
            # 方案2：提取主题词，检查是否有共同主题
            topics = [self._extract_core_topic(v) for v in values]
            common_topics = self._get_common_topics(topics)
            if common_topics:
                # 有共同主题，再检查是否有反对意见
                any_negative = any(self._has_disagreement_keywords(v) for v in values)
                if not any_negative:
                    return True
            
            return False
            
        elif threshold == 'majority':
            # 多数一致
            values = list(participant_inputs.values())
            unique = set(values)
            for v in unique:
                if values.count(v) > len(values) / 2:
                    return True
            return False
        return False
    

    def generate_llm_consensus_prompt(self, participant_inputs: dict) -> str:
        """
        生成 LLM 共识判断的 Prompt
        
        由主持人的 agent 自行调用其 LLM 进行语义级判断。
        Agent 调用 LLM 后，将结果传入 parse_llm_consensus_response() 进行解析。
        
        使用方式（主持人的 agent 中）：
        ```python
        prompt = engine.generate_llm_consensus_prompt(participant_inputs)
        # Agent 调用自己的 LLM
        # LLM 返回判断结果
        result = engine.parse_llm_consensus_response(llm_output)
        ```
        
        Args:
            participant_inputs: {participant_id: 发言内容}
        
        Returns:
            str: LLM 判断用的 prompt
        """
        inputs_text = '\n'.join([f"{self._get_participant_name(k)}: {v}" for k, v in participant_inputs.items()])
        
        return f"""判断以下讨论参与者是否达成共识：

{inputs_text}

请分析并简短回答：
1. 参与者是否在讨论同一主题？
2. 是否存在实质性的同意或反对？
3. 是否达成共识？

回复格式（只回复以下格式之一）：
- 如果达成共识：CONSENSUS｜<共识内容简短描述>
- 如果未达成共识：NO_CONSENSUS｜<分歧点简短描述>"""

    def parse_llm_consensus_response(self, llm_output: str) -> dict:
        """
        解析 LLM 返回的共识判断结果
        
        Args:
            llm_output: LLM 的原始输出
        
        Returns:
            dict: {
                'consensus_reached': bool,
                'content': str,  # 共识内容或分歧描述
                'reasoning': str  # 原始 LLM 输出
            }
        """
        llm_output = llm_output.strip()
        
        if llm_output.startswith('CONSENSUS｜'):
            return {
                'consensus_reached': True,
                'content': llm_output.replace('CONSENSUS｜', ''),
                'reasoning': llm_output
            }
        elif llm_output.startswith('NO_CONSENSUS｜'):
            return {
                'consensus_reached': False,
                'content': llm_output.replace('NO_CONSENSUS｜', ''),
                'reasoning': llm_output
            }
        else:
            # 解析失败，保守返回未达成共识
            return {
                'consensus_reached': False,
                'content': llm_output,
                'reasoning': llm_output
            }

    def check_consensus_with_mode(self, participant_inputs: dict, 
                                   mode: str = None) -> dict:
        """
        根据配置的检测模式执行共识检测
        
        Args:
            participant_inputs: {participant_id: 发言内容}
            mode: 检测模式 ('fast', 'llm', 'auto')，默认从配置读取
        
        Returns:
            dict: {
                'consensus_reached': bool,
                'detection_mode': str,
                'content': str,  # 共识内容或分歧描述
            }
        """
        if mode is None:
            mode = self._get_defaults().get('consensus_detection', 'auto')
        
        if mode == 'fast':
            # 只用快速检测
            result = self.check_consensus(participant_inputs, 'all')
            return {
                'consensus_reached': result,
                'detection_mode': 'fast',
                'content': '共识' if result else '未共识'
            }
        
        elif mode == 'llm':
            # 只用 LLM 检测（需要 agent 调用后传入结果）
            # 这里只生成 prompt，实际判断由 agent 执行
            prompt = self.generate_llm_consensus_prompt(participant_inputs)
            return {
                'consensus_reached': False,  # 占位，agent 会替换
                'detection_mode': 'llm',
                'prompt': prompt,
                'content': '需LLM判断'
            }
        
        elif mode == 'auto':
            # 先用 fast，结果明确直接返回，不确定再用 llm
            fast_result = self.check_consensus(participant_inputs, 'all')
            
            # 如果 fast 结果明确（确定共识或不共识），直接返回
            values = list(participant_inputs.values())
            unique_contents = set(values)
            
            # 完全相同 或 完全不同（无共同主题）→ 明确
            if len(unique_contents) == 1:
                return {
                    'consensus_reached': True,
                    'detection_mode': 'auto',
                    'content': '共识（完全一致）'
                }
            
            # 检查是否有共同主题
            topics = [self._extract_core_topic(v) for v in values]
            common_topics = self._get_common_topics(topics)
            any_negative = any(self._has_disagreement_keywords(v) for v in values)
            
            if not common_topics or any_negative:
                # 无共同主题 或 有反对 → 明确不是共识
                return {
                    'consensus_reached': False,
                    'detection_mode': 'auto',
                    'content': '未共识（主题不同或存在反对）'
                }
            
            # 有共同主题但无反对 → 不确定，需要 LLM
            prompt = self.generate_llm_consensus_prompt(participant_inputs)
            return {
                'consensus_reached': False,  # 占位，agent 会替换
                'detection_mode': 'auto',
                'prompt': prompt,
                'content': '需LLM深度判断'
            }
        
        # 默认 fallback 到 fast
        return self.check_consensus_with_mode(participant_inputs, 'fast')


    # ==================== 最终报告 ====================
    
    def _extract_consensus_points(self, round_summaries: List[dict]) -> List[str]:
        """提取共识点（改进版：从摘要中提取真正的共识）"""
        # 检查每一轮的共识记录
        consensus_points = []
        for summary in round_summaries:
            consensus = summary.get('consensus', '')
            if consensus and consensus != '无' and consensus != '暂无':
                consensus_points.append(consensus)
        
        # 如果没有记录，尝试从 key_points 中提取共同观点
        if not consensus_points:
            all_points = {}
            for summary in round_summaries:
                for pid, point in summary.get('key_points', {}).items():
                    if pid not in all_points:
                        all_points[pid] = []
                    all_points[pid].append(point)
            
            # 找出共同主题（简化版）
            if len(all_points) >= 2:
                first_points = list(all_points.values())[0]
                # 检查其他人的观点是否与第一个人有共同主题
                for pts in list(all_points.values())[1:]:
                    for p1 in first_points:
                        for p2 in pts:
                            if p1[:15] == p2[:15]:  # 前15字符相同
                                consensus_points.append(p1[:50])
                                break
        
        return list(set(consensus_points))  # 去重
    
    def generate_final_report(self, discussion_id: str, 
                              round_summaries: List[dict],
                              participant_inputs_all: List[dict] = None) -> str:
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
            f.write(f"- 参与者：{', '.join([self._get_participant_name(pid) for pid in meta['participants']])}\n")
            f.write(f"- 轮数：{meta['current_round']}\n")
            f.write(f"- 共识达成：{'是' if meta.get('consensus_reached') else '否'}\n\n")
            
            f.write(f"## 已达成共识\n")
            consensus_pts = self._extract_consensus_points(round_summaries)
            if consensus_pts:
                for cp in consensus_pts:
                    f.write(f"- {cp}\n")
            else:
                f.write("无\n")
            f.write("\n")
            
            f.write(f"## 分歧点\n")
            if round_summaries:
                last_div = round_summaries[-1].get('divergence', '无')
                if last_div != '无':
                    f.write(f"{last_div}\n")
                else:
                    f.write("无\n")
            else:
                f.write("无\n")
            f.write("\n")
            
            f.write(f"## 主持人评议\n")
            if meta.get('consensus_reached'):
                f.write("所有参与者已达成共识，建议采用共识方案。\n")
            else:
                f.write("未达成完全共识，请用户根据以上信息做出最终裁决。\n")
        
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
        """清理旧讨论（跳过活跃和重要的）"""
        if days <= 0:
            return 0

        cutoff = datetime.now().timestamp() - days * 86400

        index_path = os.path.join(self.discussions_path, 'index.json')
        with open(index_path, 'r', encoding='utf-8') as f:
            index = json.load(f)


        to_remove = []
        for d in index['discussions']:
            created = datetime.fromisoformat(d['created']).timestamp()
            if created >= cutoff:
                continue  # 未超过清理期限

            # 跳过正在进行的讨论
            if d.get('status') != 'completed':
                continue

            # 跳过标记为重要的讨论
            if d.get('important', False):
                continue

            to_remove.append(d['id'])

        for rid in to_remove:
            disc_path = os.path.join(self.discussions_path, rid)
            if os.path.exists(disc_path):
                shutil.rmtree(disc_path)

            index['discussions'] = [d for d in index['discussions'] if d['id'] != rid]


        with open(index_path, 'w', encoding='utf-8') as f:
            json.dump(index, f, indent=2, ensure_ascii=False)

        return len(to_remove)


    # ==================== 主驱动循环 ====================
    
    def run_discussion(self, discussion_id: str) -> str:
        """
        运行完整讨论（多轮循环）
        
        注意：sessions_spawn 集成未完成，此方法仅供测试用。
        生产环境请使用 run_discussion_with_inputs()
        
        流程：
        1. 加载讨论元数据
        2. while (未达轮数上限 且 未达成共识):
           - 收集参与者输入（sessions_spawn 调用）
           - 执行轮次
           - 检测共识
           - 更新状态
        3. 生成最终报告（仅在有有效轮次时）
        """
        disc_dir = os.path.join(self.discussions_path, discussion_id)
        meta_path = os.path.join(disc_dir, 'meta.json')
        
        with open(meta_path, 'r', encoding='utf-8') as f:
            meta = json.load(f)
        
        round_summaries = []
        threshold = self._get_defaults().get('consensus_threshold', 'all')
        
        while (meta['current_round'] < meta['max_rounds']
               and not meta.get('consensus_reached')):
            meta['current_round'] += 1

            # 注意：sessions_spawn 是 OpenClaw tool，不是 Python API
            # 实际的参与者调度由 agent 通过 sessions_spawn/yield 执行
            # 此方法仅负责状态管理和轮次控制
            
            # 更新状态
            self.update_discussion_status(discussion_id, 'active',
                                          current_round=meta['current_round'])
            
            # 标记本轮结束，等待外部（如 SOUL.md 驱动的 agent）注入下一轮输入
            # 当外部调用 execute_round() 并更新 meta 后，循环会继续
            
            # 暂时退出循环，由调用方控制后续轮次
            break

        # 生成最终报告（仅在有有效轮次时）
        if len(round_summaries) > 0:
            self.update_discussion_status(discussion_id, 'completed')
            report_path = self.generate_final_report(discussion_id, round_summaries)
            # 自动存档（只针对有效讨论）
            self.archive_discussion(discussion_id)
        else:
            # 0 轮：未执行任何轮次，不归档，保留讨论目录供调试
            report_path = None
        
        return report_path
    
    def run_discussion_with_inputs(self, discussion_id: str, 
                                    get_input_fn=None) -> str:
        """
        带输入收集的讨论运行（用于测试）
        
        Args:
            discussion_id: 讨论ID
            get_input_fn: 获取参与者输入的函数，接受 round_num，返回 dict
        """
        disc_dir = os.path.join(self.discussions_path, discussion_id)
        meta_path = os.path.join(disc_dir, 'meta.json')
        
        with open(meta_path, 'r', encoding='utf-8') as f:
            meta = json.load(f)
        
        round_summaries = []
        threshold = self._get_defaults().get('consensus_threshold', 'all')
        
        while (meta['current_round'] < meta['max_rounds'] 
               and not meta.get('consensus_reached')):
            meta['current_round'] += 1
            
            # 通过回调获取输入（测试用）
            if get_input_fn:
                participant_inputs = get_input_fn(meta['current_round'])
            else:
                participant_inputs = {}
            
            # 执行轮次
            summary = self.execute_round(discussion_id, meta['current_round'], participant_inputs)
            round_summaries.append(summary)
            
            # 检测共识（使用配置的检测模式）
            detection_mode = self._get_defaults().get('consensus_detection', 'auto')
            consensus_result = self.check_consensus_with_mode(participant_inputs, detection_mode)
            meta['consensus_reached'] = consensus_result.get('consensus_reached', False)
            
            # 更新状态
            self.update_discussion_status(
                discussion_id, 
                'active',
                current_round=meta['current_round'],
                consensus_reached=meta['consensus_reached']
            )
            
            if meta['consensus_reached']:
                break
        
        # 生成最终报告
        self.update_discussion_status(discussion_id, 'completed')
        try:
            report_path = self.generate_final_report(discussion_id, round_summaries)
            # 报告生成成功，预计算归档后的路径
            archived_discussion_path = os.path.join(self.discussions_path, 'mmd_archive', discussion_id)
            archived_report_path = os.path.join(archived_discussion_path, 'report_final.md')
        except Exception as e:
            report_path = None
            archived_report_path = None
        finally:
            # 确保归档一定执行，避免讨论处于"已完成但未归档"的不一致状态
            self.archive_discussion(discussion_id)

        return archived_report_path if archived_report_path else report_path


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