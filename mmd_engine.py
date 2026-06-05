#!/usr/bin/env python3
"""
MMD 轮次控制执行器
负责管理讨论流程、执行轮次、控制状态机
"""

import argparse
import json
import os
import signal
import time
import threading
import traceback
from datetime import datetime
from typing import List, Dict, Optional


def _get_openclaw_home() -> str:
    """获取 OpenClaw 根目录（优先 OPENCLAW_STATE_DIR 环境变量）"""
    return os.path.expanduser(os.environ.get('OPENCLAW_STATE_DIR', '~/.openclaw'))


class MMDEngine:
    """MMD 讨论引擎"""

    ENGINE_LOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'engine.log')

    @classmethod
    def _log_error(cls, msg: str):
        """记录错误日志到文件，便于排查崩溃原因"""
        try:
            with open(cls.ENGINE_LOG, 'a', encoding='utf-8') as f:
                f.write(f"[{datetime.now().isoformat()}] {msg}\n")
        except Exception:
            pass

    def _validate_discussion_id(self, discussion_id: str) -> bool:
        """验证讨论 ID 安全性，防止路径遍历攻击"""
        if not discussion_id or not isinstance(discussion_id, str):
            self._log_error(f"[security] 讨论ID不合法: {discussion_id}")
            return False
        if len(discussion_id) > 100:
            self._log_error(f"[security] 讨论ID过长: {len(discussion_id)} 字符")
            return False
        for c in ['..', '/', '\\', '\0']:
            if c in discussion_id:
                self._log_error(f"[security] 讨论ID包含危险字符: {discussion_id}")
                return False
        return True

    @staticmethod
    def _format_discussion_time(iso_str: str) -> str:
        """将 ISO 时间戳格式化为 '2026年6月2日 20:23:21'（北京时间）"""
        try:
            dt = datetime.fromisoformat(iso_str)
            return dt.strftime("%Y年%-m月%-d日 %H:%M:%S")
        except Exception:
            return iso_str

    def __init__(self, skill_root: str):
        self.skill_root = skill_root
        self.config = self._load_config()
        self._token_usage = {'input': 0, 'output': 0, 'total': 0}
        self._feishu_token = ''
        self._feishu_token_expires = 0
        self._feishu_token_lock = threading.Lock()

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
        """根据 agentId 获取参与者名（优先飞书名）"""
        participants = self._get_participants()
        for p in participants:
            if p.get('agentId') == agent_id:
                return p.get('feishu_name', '') or p.get('name', agent_id)
        return agent_id
    
    def _get_agent_id(self, name: str) -> Optional[str]:
        """根据名称查找参与者，返回 agentId（支持模糊匹配）"""
        p = self._lookup_participant(name)
        return p.get('agentId') if p else None

    def _format_participant_display(self, name_or_id: str) -> str:
        """格式化参与者展示名：飞书名 (agentId)"""
        p = self._lookup_participant(name_or_id)
        if p:
            display = p.get('feishu_name', '') or p.get('name', '')
            return f"{display} ({p.get('agentId')})"
        return name_or_id

    def _lookup_participant(self, name_or_id: str) -> Optional[dict]:
        """统一查找参与者：支持 name / agentId / feishu_name / aliases / 子串匹配"""
        if not name_or_id:
            return None
        key = name_or_id.strip().lower()
        for p in self.config.get('participants', []):
            if (p.get('name') and p['name'].strip().lower() == key) \
               or (p.get('agentId') and p['agentId'].strip().lower() == key) \
               or (p.get('feishu_name') and p['feishu_name'].strip().lower() == key) \
               or any(a.strip().lower() == key for a in (p.get('aliases') or [])):
                return p
        # 子串匹配（去 emoji，如 "后端" → "后端码农"）
        import re
        emoji_pat = re.compile(r'[\U0001F300-\U0001FAFF\U0001F600-\U0001F64F\U0001F680-\U0001F6FF\U0001F1E0-\U0001F1FF☀-⛿✀-➿]')
        for p in self.config.get('participants', []):
            for field in ['name', 'feishu_name', 'agentId']:
                val = (p.get(field) or '').strip()
                if not val:
                    continue
                clean = emoji_pat.sub('', val).strip().lower()
                if key in clean or clean in key:
                    return p
        return None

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
    
    def create_discussion(self, topic: str, participant_ids: List[str],
                          max_rounds: int = None,
                          references: List[str] = None) -> str:
        """
        创建新讨论

        Args:
            topic: 讨论主题
            participant_ids: 参与者 ID 列表
            max_rounds: 最大轮数（可选，默认使用系统配置）
            references: 历史讨论 ID 列表（可选），作为本次讨论的参考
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
        if references:
            meta['references'] = references
        
        meta_path = os.path.join(disc_dir, 'meta.json')
        with open(meta_path, 'w', encoding='utf-8') as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)
        
        # 初始化 transcript
        transcript_path = os.path.join(disc_dir, 'transcript_full.md')
        with open(transcript_path, 'w', encoding='utf-8') as f:
            f.write(f"# 讨论记录：{topic}\n\n")
            f.write(f"创建时间：{self._format_discussion_time(meta['created'])}\n")
            f.write(f"参与者：{', '.join([self._format_participant_display(pid) for pid in participant_ids])}\n\n")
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
        if not self._validate_discussion_id(discussion_id):
            raise ValueError(f'讨论ID不合法：{discussion_id}')
        disc_dir = os.path.join(self.discussions_path, discussion_id)
        transcript_path = os.path.join(disc_dir, 'transcript_full.md')

        if not os.path.exists(disc_dir):
            raise FileNotFoundError(f'讨论目录不存在：{disc_dir}')
        if not os.path.exists(transcript_path):
            raise FileNotFoundError(f'讨论记录文件不存在：{transcript_path}。请先创建讨论')

        # 先写文件再更新状态——如果顺序反过来，写完状态后崩溃会丢失本轮内容
        # 追加发言到 transcript
        with open(transcript_path, 'a', encoding='utf-8') as f:
            f.write(f"## 第 {round_num} 轮\n\n")
            for pid, content in participant_inputs.items():
                f.write(f"### {self._format_participant_display(pid)}\n{content}\n\n")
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

        # 文件写入后再更新状态，确保内容不会丢失
        self.update_discussion_status(discussion_id, 'active', current_round=round_num)
        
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
            'key_points': {self._get_participant_name(pid): content[:100] for pid, content in participant_inputs.items()},
            'consensus_score': consensus_result.get('consensus_score', 0),
        }
    
    # ==================== 共识检测 ====================

    # 共识等级定义
    CONSENSUS_LEVELS = {
        'full': {
            'threshold': 1.0,
            'description': '各方观点一致或互补，无反对',
            'action': '结束讨论'
        },
        'weak': {
            'threshold': 0.6,
            'description': '方向一致，细节有分歧，无需继续辩论',
            'action': '结束讨论'
        },
        'partial': {
            'threshold': 0.4,
            'description': '部分达成一致，存在分歧',
            'action': '建议继续或用户裁决'
        },
        'none': {
            'threshold': 0.0,
            'description': '存在根本性分歧',
            'action': '用户裁决'
        }
    }

    # 发言衰竭信号词
    EXHAUSTION_SIGNALS = [
        '最后说一句', '没新的了', '同意以上', '没更多', '没什么可说的',
        '说完了', '总结一下', '没有补充', '同意前面', '同意楼上',
        '同意以上观点', '不再补充',
    ]

    # 停用词（主题词检测时过滤）
    STOP_WORDS = {'这个', '那个', '一个', '什么', '怎么', '因为', '所以', '但是',
                  '可以', '需要', '没有', '不是', '就是', '如果', '比较', '已经',
                  '他们', '我们', '你们', '大家', '自己', '可能', '应该', '是否',
                  '目前', '现在', '这样', '那样', '方面', '情况', '问题', '方案'}

    # 分歧焦点提取额外过滤词（通用语气/衔接词）
    FOCAL_STOP_WORDS = {'觉得', '认为', '看来', '不过', '而且', '还有', '另外',
                        '比如', '或者', '然后', '虽然', '但是', '既然', '关于',
                        '第一', '第二', '没有', '这个', '这些', '可以', '应该',
                        '那么', '所以', '因为', '如果', '比较', '问题', '情况',
                        '可能', '很多', '一些', '看到', '知道', '目前', '现在'}

    # 共识度评分默认权重
    DEFAULT_WEIGHTS = {
        'topic_overlap': 0.30,
        'sentiment': 0.30,
        'engagement': 0.20,
        'exhaustion': 0.20,
    }

    def _has_disagreement_keywords(self, text: str) -> bool:
        """检测是否包含反对类关键词"""
        negative_indicators = ['反对', '拒绝', '不适合', '不建议', '不好', '不倾向', '不行', '不可']
        text_lower = text.lower()
        return any(ind in text_lower for ind in negative_indicators)

    def _has_agreement_keywords(self, text: str) -> bool:
        """检测是否包含明确同意类关键词"""
        positive_indicators = ['同意', '支持', '好', '可以', '没问题', '赞成', '可行', '认同', '合理', '不错']
        text_lower = text.lower()
        return any(ind in text_lower for ind in positive_indicators)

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

    def _get_consensus_weights(self) -> dict:
        """从 config 读取共识度权重，缺省返回默认值"""
        defaults = self.config.get('defaults', {})
        config_weights = defaults.get('consensus_weights', {}).get('value', {})
        weights = dict(self.DEFAULT_WEIGHTS)
        weights.update({k: v for k, v in config_weights.items() if k in weights})
        return weights

    def _extract_2grams(self, text: str, extra_stop: set = None) -> set:
        """从文本提取 2-gram 集合，过滤停用词和噪音字符

        保留包含至少一个中文的 bigram，但排除含 CJK 标点的 bigram。
        （规则：两个字符中至少有一个是 CJK 汉字，且不包含 CJK/全角标点）
        """
        chars = list(text)
        grams = set()
        for i in range(len(chars) - 1):
            bg = chars[i] + chars[i + 1]
            # 检查是否包含中文汉字（CJK Unified Ideographs U+4E00-9FFF）
            cjk = any('一' <= c <= '鿿' for c in bg)
            # 检查是否包含标点（排除 CJK 标点 U+3000-303F、全角标点 U+FF00-FFEF、ASCII 标点）
            punct = any(
                '　' <= c <= '〿' or '＀' <= c <= '￯'
                or (0x0021 <= ord(c) <= 0x002f) or (0x003a <= ord(c) <= 0x0040)
                or (0x005b <= ord(c) <= 0x0060) or (0x007b <= ord(c) <= 0x007e)
                for c in bg
            )
            if not cjk or punct:
                continue
            if bg in self.STOP_WORDS:
                continue
            if extra_stop and bg in extra_stop:
                continue
            grams.add(bg)
        return grams

    def _calc_topic_overlap(self, texts: list) -> float:
        """计算主题重叠度：2-gram Jaccard 相似度均值，返回 0.0~1.0"""
        if len(texts) <= 1:
            return 1.0
        grams_list = [self._extract_2grams(t) for t in texts]
        scores = []
        for i in range(len(grams_list)):
            for j in range(i + 1, len(grams_list)):
                union = grams_list[i] | grams_list[j]
                inter = grams_list[i] & grams_list[j]
                scores.append(len(inter) / len(union) if union else 0)
        return sum(scores) / len(scores) if scores else 0.0

    def _calc_sentiment(self, texts: list) -> float:
        """计算情感倾向一致度，返回 0.0~1.0"""
        if len(texts) <= 1:
            return 1.0
        if any(self._has_disagreement_keywords(t) for t in texts):
            return 0.0
        agree_count = sum(1 for t in texts if self._has_agreement_keywords(t))
        return agree_count / len(texts)

    def _calc_engagement(self, texts: list) -> float:
        """计算参与均衡度：发言长度变异系数，返回 0.0~1.0"""
        if len(texts) <= 1:
            return 1.0
        lengths = [len(t) for t in texts]
        mean = sum(lengths) / len(lengths)
        if mean == 0:
            return 1.0
        variance = sum((l - mean) ** 2 for l in lengths) / len(lengths)
        cv = (variance ** 0.5) / mean
        # CV ≤ 0.3 不减分，> 0.3 线性扣减，CV 到 1.5 时归零
        return max(0.0, min(1.0, 1.0 - (cv - 0.3) / 1.2))

    def _extract_focal_divergence(self, texts: list) -> str:
        """提取分歧焦点：各方独有的 2-gram"""
        if len(texts) < 2:
            return ''
        grams_list = [self._extract_2grams(t, extra_stop=self.FOCAL_STOP_WORDS) for t in texts]
        diffs = []
        for i, g in enumerate(grams_list):
            others = set()
            for j in range(len(grams_list)):
                if i != j:
                    others |= grams_list[j]
            unique = sorted(g - others, key=len, reverse=True)[:3]
            if unique:
                diffs.append(f"参与者{i+1}用词侧重点不同：「{'」、「'.join(unique)}」")
        return '；'.join(diffs) if diffs else ''

    def _check_majority_by_topic(self, participant_inputs: dict) -> bool:
        """基于主题词重叠率检测多数一致（支持中文连续文本）"""
        all_texts = list(participant_inputs.values())
        if len(all_texts) < 2:
            return False

        # 从每条发言提取 2-gram（2字连续片段），用于中文主题重叠检测
        all_grams = []
        for text in all_texts:
            # 提取长度≥2 且包含中文的连续片段
            grams = set()
            chars = list(text)
            for i in range(len(chars) - 1):
                bigram = chars[i] + chars[i + 1]
                # 过滤停用词和纯 ASCII（英文/数字）
                if bigram not in self.STOP_WORDS and any('一' <= c <= '鿿' for c in bigram):
                    grams.add(bigram)
            all_grams.extend(grams)

        from collections import Counter
        counter = Counter(all_grams)
        total = len(all_texts)

        # 存在半数以上参与者共同提及的 2-gram → 多数一致
        for gram, count in counter.most_common(10):
            if count > total / 2:
                return True
        return False

    def _check_content_exhaustion(self, current_inputs: dict,
                                   previous_summary: dict) -> bool:
        """检测当前轮是否出现发言衰竭"""
        all_text = ' '.join(current_inputs.values())

        for signal in self.EXHAUSTION_SIGNALS:
            if signal in all_text:
                return True

        if previous_summary:
            prev_content = ' '.join(
                v for v in previous_summary.get('key_points', {}).values())
            prev_len = len(prev_content)
            curr_len = len(all_text)
            if prev_len > 100 and curr_len < prev_len * 0.3:
                return True

        all_agree_only = all(
            self._has_agreement_keywords(v) and len(v) < 50
            for v in current_inputs.values()
        )
        if all_agree_only:
            return True

        return False

    def _check_exhaustion_for_scoring(self, current_inputs: dict) -> bool:
        """评分引擎专用的发言衰竭检测（不含 all_agree_only）

        评分中不应将「全员同意」视为衰竭——同意是共识的正面信号。
        仅检测信号词和内容萎缩。
        """
        all_text = ' '.join(current_inputs.values())
        for signal in self.EXHAUSTION_SIGNALS:
            if signal in all_text:
                return True
        return False

    def _compute_consensus_score(self, participant_inputs: dict) -> dict:
        """计算 0-100 共识度分数（裁判员引擎）

        Returns:
            dict: {
                'score': int (0-100),
                'components': {topic_overlap/sentiment/engagement/exhaustion: {pct, score, max}},
                'focal_divergence': str
            }
        """
        texts = list(participant_inputs.values())
        if not texts:
            return {'score': 0, 'components': {}, 'focal_divergence': ''}

        w = self._get_consensus_weights()
        topic_pct = self._calc_topic_overlap(texts)
        sent_pct = self._calc_sentiment(texts)
        engag_pct = self._calc_engagement(texts)
        exhaust_pct = 0.0 if self._check_exhaustion_for_scoring(participant_inputs) else 1.0

        score = int(round((
            topic_pct * w['topic_overlap'] +
            sent_pct * w['sentiment'] +
            engag_pct * w['engagement'] +
            exhaust_pct * w['exhaustion']
        ) * 100))

        def _dim(name, pct, weight):
            return {'pct': round(pct, 2), 'score': round(pct * weight * 100), 'max': round(weight * 100)}

        return {
            'score': score,
            'components': {
                'topic_overlap': _dim('topic_overlap', topic_pct, w['topic_overlap']),
                'sentiment': _dim('sentiment', sent_pct, w['sentiment']),
                'engagement': _dim('engagement', engag_pct, w['engagement']),
                'exhaustion': _dim('exhaustion', exhaust_pct, w['exhaustion']),
            },
            'focal_divergence': self._extract_focal_divergence(texts),
        }

    def _should_activate_coach(self, score_data: dict) -> bool:
        """裁判员数据决定是否激活教练员"""
        comps = score_data.get('components', {})
        score = score_data.get('score', 0)

        # 条件1：主题重叠高 + 情感倾向低 → 聚焦分歧
        if comps.get('topic_overlap', {}).get('pct', 0) >= 0.6 \
           and comps.get('sentiment', {}).get('pct', 0) < 0.5:
            return True

        # 条件2：总分≥80 → 确认收束
        if score >= 80:
            return True

        # 条件3：发言衰竭 + 总分≥60 → 确认收尾
        if comps.get('exhaustion', {}).get('pct', 0) < 0.3 and score >= 60:
            return True

        return False

    def _build_coach_prompt(self, score_data: dict) -> str:
        """构建教练员 LLM prompt（只传结构化数据，不传原始发言）"""
        comps = score_data.get('components', {})
        diver = score_data.get('focal_divergence', '')
        prompt = f"""你是讨论主持人，请根据以下态势数据生成本轮引导建议。

## 共识态势
共识度：{score_data.get('score', 0)}/100
- 主题重叠：{comps.get('topic_overlap', {}).get('pct', 0) * 100:.0f}%
- 情感倾向：{comps.get('sentiment', {}).get('pct', 0) * 100:.0f}%
- 参与均衡度：{comps.get('engagement', {}).get('pct', 0) * 100:.0f}%
- 发言饱和度：{comps.get('exhaustion', {}).get('pct', 0) * 100:.0f}%
分歧焦点：{diver or '无'}

## 约束
请回复严格的 JSON 格式（不要额外解释）：
{{
  "active": true,
  "type": "focused_disagreement" | "nearing_consensus" | "exhaustion_confirm",
  "focus_area": "本轮最需要聚焦的具体问题（50字内）",
  "reasoning": "基于以上态势数据，为什么需要聚焦这个领域（50字内）",
  "confidence": "high" | "medium"
}}

禁止出现：表达你自己的观点偏好、评判哪方观点更好、建议提前结束。"""
        return prompt

    @staticmethod
    def _parse_coach_response(raw: str) -> dict:
        """解析教练员 LLM 的 JSON 输出，解析失败安全返回 {'active': False}"""
        if not raw or not raw.strip():
            return {'active': False}
        try:
            import json
            data = json.loads(raw)
            if isinstance(data, dict) and data.get('active') in (True, 'true', 'True'):
                return {
                    'active': True,
                    'type': data.get('type', ''),
                    'focus_area': data.get('focus_area', ''),
                    'reasoning': data.get('reasoning', ''),
                    'confidence': data.get('confidence', 'medium'),
                }
        except (json.JSONDecodeError, TypeError):
            pass
        return {'active': False}

    def _generate_coach_guidance(self, score_data: dict) -> dict:
        """生成教练员引导建议（条件触发）"""
        if not self._should_activate_coach(score_data):
            return {'active': False}

        prompt = self._build_coach_prompt(score_data)
        moderator_id = self.config.get('moderator_agent', '')
        if not moderator_id:
            return {'active': False}

        try:
            raw = self._call_agent(moderator_id, prompt)
            return self._parse_coach_response(raw)
        except Exception:
            return {'active': False}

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
            return self._check_majority_by_topic(participant_inputs)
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
        
        return f"""判断以下讨论参与者的观点一致程度：

{inputs_text}

请分析：
1. 参与者是否在讨论同一主题？
2. 各方观点方向是否一致？（如都认为某项技术重要，或都倾向某种方案）
3. 是否存在明显反对意见？
4. 一致程度如何？（1-10分）

回复格式（只回复以下格式之一）：
- FULL_CONSENSUS|评分|各方观点一致或互补，无反对：<简要描述>
- WEAK_CONSENSUS|评分|方向一致，细节有分歧，无需继续辩论：<简要描述>
- NO_CONSENSUS|评分|存在根本性分歧：<分歧简要描述>

评分示例：
- 完全一致（观点相同或互补，无任何人反对） → FULL_CONSENSUS|9|...
- 趋势一致（都认可大方向，但具体路径有差异） → WEAK_CONSENSUS|7|...
- 部分趋同（部分问题一致，但核心点仍有争议） → WEAK_CONSENSUS|5|...
- 明显分歧（存在根本性的观点对立） → NO_CONSENSUS|2|..."""

    def parse_llm_consensus_response(self, llm_output: str) -> dict:
        """
        解析 LLM 返回的共识判断结果

        Args:
            llm_output: LLM 的原始输出

        Returns:
            dict: {
                'consensus_reached': bool,
                'level': str,  # 'full' | 'weak' | 'none'
                'content': str,
                'score': int,
                'reasoning': str
            }
        """
        llm_output = llm_output.strip()
        content = llm_output
        score = 5
        level = 'none'

        if llm_output.startswith('FULL_CONSENSUS'):
            level = 'full'
            parts = llm_output.split('|', 2)
            if len(parts) >= 2:
                try:
                    score = int(parts[1].strip())
                except ValueError:
                    pass
            content = parts[2] if len(parts) >= 3 else llm_output
        elif llm_output.startswith('WEAK_CONSENSUS'):
            level = 'weak'
            parts = llm_output.split('|', 2)
            if len(parts) >= 2:
                try:
                    score = int(parts[1].strip())
                except ValueError:
                    pass
            content = parts[2] if len(parts) >= 3 else llm_output

        consensus_reached = level in ('full', 'weak')
        return {
            'consensus_reached': consensus_reached,
            'level': level,
            'content': content,
            'score': score,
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
                'level': str,  # 'full' | 'weak' | 'none'
                'detection_mode': str,
                'content': str,
            }
        """
        if mode is None:
            mode = self._get_defaults().get('consensus_detection', 'auto')

        def _attach_score(result_dict):
            """追加共识度评分到返回 dict"""
            score_data = self._compute_consensus_score(participant_inputs)
            result_dict['consensus_score'] = score_data['score']
            result_dict['components'] = score_data['components']
            result_dict['focal_divergence'] = score_data['focal_divergence']
            return result_dict

        def _result(reached, level_label, content):
            return _attach_score({
                'consensus_reached': reached,
                'level': level_label,
                'detection_mode': mode,
                'content': content,
            })

        if mode == 'fast':
            result = self.check_consensus(participant_inputs, 'all')
            return _result(result, 'full' if result else 'none',
                           '共识' if result else '未共识')

        elif mode == 'llm':
            prompt = self.generate_llm_consensus_prompt(participant_inputs)
            return _result(False, 'none', '需LLM判断') | {'prompt': prompt}

        elif mode == 'auto':
            values = list(participant_inputs.values())

            if len(set(values)) == 1:
                return _result(True, 'full', '共识（完全一致）')

            any_negative = any(self._has_disagreement_keywords(v) for v in values)
            if any_negative:
                return _result(False, 'none', '未共识（存在反对意见）')

            all_agree = all(self._has_agreement_keywords(v) for v in values)
            if all_agree:
                return _result(True, 'full', '共识（全部同意）')

            prompt = self.generate_llm_consensus_prompt(participant_inputs)
            moderator_id = self.config.get('moderator_agent', '')
            if moderator_id:
                try:
                    llm_result = self._call_agent(moderator_id, prompt)
                    if not llm_result.startswith('['):
                        parsed = self.parse_llm_consensus_response(llm_result)
                        reached = parsed['consensus_reached']
                        level = parsed.get('level', 'full' if reached else 'none')
                        return _result(reached, level, parsed.get('content', 'LLM判断'))
                except Exception as e:
                    self._log_error(f"[consensus] LLM 判断失败: {e}")

            return _result(False, 'none', '未共识（无法确定）')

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
            f.write(f"- 讨论时间：{self._format_discussion_time(meta['created'])}\n")
            f.write(f"- 参与者：{', '.join([self._format_participant_display(pid) for pid in meta['participants']])}\n")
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
            f.write("\n")

            # 共识度变化（从 round_summaries 读取评分数据）
            scores = []
            for s in round_summaries:
                sc = s.get('consensus_score')
                if isinstance(sc, (int, float)):
                    scores.append(sc)
            if scores:
                f.write(f"## 共识度变化\n\n")
                f.write("| 轮次 | 共识度 |\n")
                f.write("|------|--------|\n")
                for i, sc in enumerate(scores):
                    bar = '█' * (sc // 10) + '░' * (10 - sc // 10)
                    f.write(f"| {i+1} | {sc}/100 {bar} |\n")
                if len(scores) >= 2:
                    trend = '↗' if scores[-1] > scores[0] else '↘' if scores[-1] < scores[0] else '→'
                    f.write(f"\n趋势：{trend}（从第 1 轮 {scores[0]} 到第 {len(scores)} 轮 {scores[-1]}）\n")
                f.write("\n")

            tu = self._token_usage
            f.write(f"## 资源消耗\n")
            f.write(f"- 输入 Token：{tu['input']:,}\n")
            f.write(f"- 输出 Token：{tu['output']:,}\n")
            f.write(f"- 总计 Token：{tu['total']:,}\n")
        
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

        import shutil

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


    # ==================== 程序化串行调度 ====================

    def _execute_spawn_loop(self, discussion_id: str, topic: str,
                            participant_names: list, max_rounds: int,
                            current_round: int, history_ref: str) -> tuple:
        """执行多轮讨论主循环

        Returns:
            (current_round, consensus_reached, round_summaries, all_inputs)
        """
        consensus_reached = False
        round_summaries = []
        all_inputs = []
        last_score_data = None
        detection_mode = self._get_defaults().get('consensus_detection', 'auto')

        while current_round < max_rounds and not consensus_reached:
            current_round += 1
            self._feishu_send_message(f"══════════ 第 {current_round} 轮 ({current_round}/{max_rounds}) ══════════")

            # 构建上轮上下文摘要
            prev_context = ""
            if round_summaries:
                lines = []
                for i, s in enumerate(round_summaries):
                    c = s.get('consensus', '暂无')
                    d = '、'.join(s.get('key_points', {}).values())
                    lines.append(f"第{i+1}轮：{c} | {d[:100]}")
                prev_context = "\n".join(lines)

            # 教练员引导（基于上一轮态势，仅未共识时）
            coach = {}
            if last_score_data and detection_mode in ('auto', 'llm'):
                coach = self._generate_coach_guidance(last_score_data)

            participant_inputs = {}
            for name in participant_names:
                agent_id = self._get_agent_id(name)
                if not agent_id:
                    self._feishu_send_message(f"⚠️ 未找到 {self._format_participant_display(name)} 的 agent 配置，跳过")
                    continue

                display = self._format_participant_display(name)
                self._feishu_send_message(f"🔵 {display} 开始发言...")

                prompt = self._build_spawn_prompt(
                    topic, current_round, max_rounds, name,
                    prev_context, participant_inputs,
                    history_ref=history_ref,
                    consensus_score_data=last_score_data,
                    coach_guidance=coach if current_round > 1 else None,
                )
                agent_timeout = self._get_defaults().get('round_timeout_ms', 120000) // 1000
                response = self._call_agent(agent_id, prompt, timeout=agent_timeout)
                participant_inputs[name] = response

                self._feishu_send_message(f"{response.strip()}\n\n✅ {display} 发言完毕")

            # 落盘保存本轮讨论记录
            summary = self.execute_round(discussion_id, current_round, participant_inputs)
            round_summaries.append(summary)
            all_inputs.append(participant_inputs)
            self._feishu_send_message(f"📋 第{current_round}轮：共识={summary.get('consensus','暂无')}")

            # 共识检测（自动附加共识度评分）
            threshold = self._get_defaults().get('consensus_threshold', 'all')
            consensus_result = self.check_consensus_with_mode(participant_inputs, detection_mode)
            consensus_reached = consensus_result.get('consensus_reached', False)
            level = consensus_result.get('level', 'none')

            # 从检测结果中提取评分数据
            last_score_data = {
                'score': consensus_result.get('consensus_score', 0),
                'components': consensus_result.get('components', {}),
                'focal_divergence': consensus_result.get('focal_divergence', ''),
            }
            round_summaries[-1]['consensus_score'] = last_score_data['score']

            # 如果未达成明确共识，检查发言是否已衰竭
            if not consensus_reached:
                prev_summary = round_summaries[-1] if round_summaries else None
                if self._check_content_exhaustion(participant_inputs, prev_summary):
                    if threshold == 'majority':
                        # majority 模式下衰竭视为弱共识，结束讨论
                        consensus_reached = True
                        level = 'weak'
                        self._feishu_send_message(f"✅ 各方观点趋同，讨论结束")
                    else:
                        self._feishu_send_message(f"💡 发言已衰竭，等待共识检测结果")

            self.update_discussion_status(
                discussion_id, 'active',
                current_round=current_round,
                consensus_reached=consensus_reached
            )

            if consensus_reached:
                score_str = f"（共识度 {last_score_data['score']}/100）" if last_score_data else ''
                reason = consensus_result.get('content', '提前结束') if level != 'weak' else '各方观点趋同，无实质分歧'
                self._feishu_send_message(f"✅ 共识达成（{level}）{reason} {score_str}")

        return current_round, consensus_reached, round_summaries, all_inputs

    def spawn_discussion(self, discussion_id: str) -> dict:
        """
        程序化运行完整多轮讨论（不依赖 AI 手动调 sessions_spawn）。

        使用 `openclaw agent --agent <id> --message <prompt> --json`
        通过 CLI 串行调度每个参与者，自动完成多轮循环和共识检测。

        Args:
            discussion_id: 讨论 ID

        Returns:
            dict: {
                'status', 'topic', 'participants', 'total_rounds',
                'max_rounds', 'consensus_reached', 'report_path',
                'rounds': [{'round_num', 'summary', 'participants'}]
            }
        """
        if not self._validate_discussion_id(discussion_id):
            return {'status': 'error', 'error': 'invalid_id',
                    'message': f'讨论ID不合法：{discussion_id}'}
        disc_dir = os.path.join(self.discussions_path, discussion_id)
        meta_path = os.path.join(disc_dir, 'meta.json')

        if not os.path.exists(disc_dir):
            self._log_error(f"[spawn_discussion] 讨论目录不存在：{discussion_id}")
            return {'status': 'error', 'error': 'not_found', 'message': f'讨论目录不存在：{discussion_id}，请先创建讨论'}
        if not os.path.exists(meta_path):
            self._log_error(f"[spawn_discussion] 元数据文件不存在：{meta_path}")
            return {'status': 'error', 'error': 'meta_missing', 'message': f'讨论元数据已损坏：{discussion_id}'}

        with open(meta_path, 'r', encoding='utf-8') as f:
            meta = json.load(f)

        topic = meta['topic']
        participant_names = meta['participants']
        max_rounds = meta['max_rounds']

        # 防重复启动锁
        if not self._acquire_spawn_lock(discussion_id):
            return {
                'status': 'locked',
                'discussion_id': discussion_id,
                'topic': topic,
                'participants': [self._format_participant_display(n) for n in participant_names],
                'total_rounds': 0,
                'max_rounds': max_rounds,
                'consensus_reached': False,
                'report_path': None,
                'rounds': [],
            }

        current_round = meta.get('current_round', 0)
        consensus_reached = False
        round_summaries = []
        all_inputs = []

        self.update_discussion_status(discussion_id, 'active', current_round=current_round)
        self._token_usage = {'input': 0, 'output': 0, 'total': 0}
        display_names = [self._format_participant_display(n) for n in participant_names]
        if current_round > 0:
            self._feishu_send_message(f"🔄 讨论继续（第 {current_round + 1}/{max_rounds} 轮）")
        else:
            self._feishu_send_message(f"🔄 讨论开始：{topic}\n参与者：{', '.join(display_names)}\n轮数：{max_rounds} 轮")

        try:
            # 加载历史参考（只加载一次）
            history_ref = self._load_historical_references(discussion_id) if meta.get('references') else ''

            current_round, consensus_reached, round_summaries, all_inputs = \
                self._execute_spawn_loop(
                    discussion_id, topic, participant_names, max_rounds,
                    current_round, history_ref)

            # 生成最终报告并发送到飞书（循环结束后只生成一次）
            report_path = self.generate_final_report(discussion_id, round_summaries)
            tu = self._token_usage
            token_line = f"\n\n📊 消耗 Token：输入 {tu['input']:,} / 输出 {tu['output']:,} / 总计 {tu['total']:,}"
            try:
                with open(report_path, 'r', encoding='utf-8') as f:
                    report_content = f.read()
                # 飞书消息有长度限制，报告截取前 2000 字符
                display = report_content[:2000]
                if len(report_content) > 2000:
                    display += "\n\n...（完整报告已保存本地）"
                self._feishu_send_message(f"══════════ 讨论结束 ══════════\n📝 报告已生成\n\n{display}{token_line}")
            except Exception as e:
                self._feishu_send_message(f"══════════ 讨论结束 ══════════\n📝 报告已生成")
                self._log_error(f"[spawn_discussion] 读取报告失败: {e}")

        except Exception as e:
            tb = traceback.format_exc()
            self._log_error(f"[spawn_discussion] discussion_id={discussion_id} 异常：{e}\n{tb}")
            self._feishu_send_message(f"⚠️ 讨论异常中断：{e}")
            self.update_discussion_status(discussion_id, 'active')
            report_path = None
        finally:
            self._release_spawn_lock()

        result = {
            'status': 'completed',
            'discussion_id': discussion_id,
            'topic': topic,
            'participants': [self._format_participant_display(n) for n in participant_names],
            'total_rounds': current_round,
            'max_rounds': max_rounds,
            'consensus_reached': consensus_reached,
            'report_path': report_path,
            'token_usage': dict(self._token_usage),
            'rounds': [],
        }
        for i, (s, inp) in enumerate(zip(round_summaries, all_inputs)):
            result['rounds'].append({
                'round_num': i + 1,
                'summary': s,
                'participants': {k: v[:100] for k, v in inp.items()},
            })

        return result

    def _acquire_spawn_lock(self, discussion_id: str) -> bool:
        """获取 spawn 锁。如旧进程存活则自动杀掉，新讨论覆盖旧讨论。
        返回 True 表示成功获得锁。"""
        lock_path = os.path.join(self.discussions_path, '.spawn.lock')

        if os.path.exists(lock_path):
            try:
                with open(lock_path, 'r') as f:
                    lock = json.load(f)
                pid = lock.get('pid', 0)
                try:
                    os.kill(pid, 0)  # 信号0：只检查进程是否存在
                    if pid == os.getpid():
                        # 锁文件是自己的，直接跳出、覆盖锁文件（已持有锁）
                        self._log_error(f"[spawn_lock] 重复获取锁 PID={pid}，覆盖锁")
                    else:
                        # 旧进程还活着 → 杀掉，新讨论覆盖旧讨论
                        old_did = lock.get('discussion_id', '')
                        self._log_error(f"[spawn_lock] 杀掉旧进程 PID={pid}（讨论ID={old_did}），新讨论={discussion_id}")
                        os.kill(pid, signal.SIGTERM)
                        # 等1秒让进程退出，finally 中的清理跑完
                        time.sleep(1)
                        try:
                            os.kill(pid, 0)  # 还活着？
                            os.kill(pid, signal.SIGKILL)  # 强制杀掉
                        except ProcessLookupError:
                            pass  # 已经死了
                except ProcessLookupError:
                    pass  # PID 已死，清除旧锁继续
                except PermissionError:
                    # 无权操作旧进程，可能早已不是同一个进程了，忽略
                    pass
            except (json.JSONDecodeError, IOError):
                pass  # 锁文件损坏，覆盖

        try:
            with open(lock_path, 'w') as f:
                json.dump({
                    'pid': os.getpid(),
                    'discussion_id': discussion_id,
                    'timestamp': datetime.now().isoformat(),
                }, f)
            return True
        except IOError as e:
            self._log_error(f"[acquire_spawn_lock] 写入锁失败: {e}")
            return True

    def _release_spawn_lock(self):
        """释放 spawn 锁（只删自己持有的）"""
        lock_path = os.path.join(self.discussions_path, '.spawn.lock')
        try:
            if os.path.exists(lock_path):
                with open(lock_path, 'r') as f:
                    lock = json.load(f)
                if lock.get('pid') == os.getpid():
                    os.remove(lock_path)
        except (json.JSONDecodeError, IOError):
            pass

    def _summarize_inputs(self, inputs: dict) -> str:
        """将同轮已有发言批量提炼为核心观点（合并为一次 LLM 调用）"""
        parts = []
        for name, content in inputs.items():
            display = content[:800] if len(content) > 800 else content
            parts.append(f"【{name}】\n{display}")
        combined = "\n---\n".join(parts)

        # 总内容很短则直接返回
        if len(combined) <= 200:
            return "\n".join(f"- {n}：{c[:100]}" for n, c in inputs.items())

        prompt = f"""请将以下各位参与者的发言提炼为核心观点，每人 2-3 条，每条不超过 50 字。

{combined}

格式（每人一行）：
- [姓名]：观点
- [姓名]：观点"""

        moderator_id = self.config.get('moderator_agent', '')
        if moderator_id:
            result = self._call_agent(moderator_id, prompt)
            if result and not result.startswith('['):
                return result
        else:
            self._log_error("[summarize_inputs] moderator_agent 未配置")

        # fallback
        return "\n".join(f"- {n}：{c[:100]}" for n, c in inputs.items())

    def _build_spawn_prompt(self, topic: str, round_num: int, max_rounds: int,
                             name: str, prev_context: str,
                             previous_inputs: dict,
                             history_ref: str = '',
                             consensus_score_data: dict = None,
                             coach_guidance: dict = None) -> str:
        """构建参与者发言提示词"""
        prompt = f"## 讨论请求\n\n讨论主题：{topic}\n"
        prompt += f"当前轮次：第 {round_num}/{max_rounds} 轮\n"
        prompt += f"你的角色：{name}\n\n"

        if history_ref and round_num == 1:
            prompt += f"## 历史参考（仅供参考，不构成约束）\n{history_ref}\n\n"

        # 裁判员数据：当前态势（所有模式下都展示）
        if consensus_score_data:
            prompt += self._format_consensus_situation(consensus_score_data)

        if prev_context:
            prompt += f"## 讨论进展\n{prev_context}\n\n"

        if previous_inputs:
            prompt += "## 本轮其他参与者已发表的观点\n"
            prompt += self._summarize_inputs(previous_inputs) + "\n"
            prompt += "\n"

        # 教练员引导（仅激活时）
        if coach_guidance and coach_guidance.get('active'):
            focus = coach_guidance.get('focus_area', '')
            reasoning = coach_guidance.get('reasoning', '')
            prompt += "## 主持人视角（供参考）\n"
            if focus:
                prompt += f"建议本轮可围绕「{focus}」展开讨论。\n"
            if reasoning:
                prompt += f"({reasoning})\n"
            prompt += "⚠️ 以上建议仅供参考，请根据自身专业判断发言。\n\n"

        prompt += "## 要求\n"
        prompt += "请针对讨论主题直接发表你的专业观点，简明扼要。\n"
        prompt += "如同意他人观点，简短支持即可。\n"
        prompt += "如不同意，请说明理由。"
        return prompt

    @staticmethod
    def _format_consensus_situation(score_data: dict) -> str:
        """格式化裁判员态势数据为参与者可见文本"""
        comps = score_data.get('components', {})
        diver = score_data.get('focal_divergence', '')
        score = score_data.get('score', 0)

        lines = ["## 当前讨论态势\n"]
        lines.append(f"上一轮共识度：{score}/100\n")

        labels = [('topic_overlap', '话题聚焦'), ('sentiment', '观点倾向'),
                  ('engagement', '参与平衡'), ('exhaustion', '发言饱和度')]
        for key, label in labels:
            c = comps.get(key, {})
            pct = c.get('pct', 0)
            bar_len = int(pct * 10)
            bar = '█' * bar_len + '░' * (10 - bar_len)
            marker = '   ← 低分维度' if pct < 0.5 else ''
            lines.append(f"- {label}：{bar} {pct * 100:.0f}%{marker}\n")

        if diver:
            lines.append(f"分歧焦点：{diver}\n")
        return ''.join(lines)

    def _load_historical_references(self, discussion_id: str) -> str:
        """加载当前讨论引用的历史讨论结论

        Args:
            discussion_id: 当前讨论 ID

        Returns:
            str: 格式化后的历史参考文本，无引用时返回空字符串
        """
        meta = self._load_meta(discussion_id)
        ref_ids = meta.get('references', [])
        if not ref_ids:
            return ''

        # 过滤自引用（防止误将自身 ID 传入）
        ref_ids = [rid for rid in ref_ids if rid != discussion_id]
        if not ref_ids:
            return ''

        blocks = []
        for ref_id in ref_ids:
            ref_dir = os.path.join(self.discussions_path, ref_id)
            if not os.path.isdir(ref_dir):
                self._log_error(f"[references] 历史讨论目录不存在：{ref_id}")
                continue

            # 优先读 report_final.md，其次读 transcript_summary.md
            ref_text = ''
            for fname in ('report_final.md', 'transcript_summary.md'):
                fpath = os.path.join(ref_dir, fname)
                if os.path.isfile(fpath):
                    with open(fpath, 'r', encoding='utf-8') as f:
                        ref_text = f.read().strip()
                    break

            if not ref_text:
                self._log_error(f"[references] 历史讨论无报告可读：{ref_id}")
                continue

            # 取报告摘要部分（前 500 字）
            ref_text = ref_text[:500]

            # 尝试读取 meta 获取主题和共识状态
            ref_meta_path = os.path.join(ref_dir, 'meta.json')
            ref_topic = ref_id
            consensus_tag = ''
            if os.path.isfile(ref_meta_path):
                with open(ref_meta_path, 'r', encoding='utf-8') as f:
                    ref_meta = json.load(f)
                ref_topic = ref_meta.get('topic', ref_id)
                if not ref_meta.get('consensus_reached', False):
                    consensus_tag = ' ⚠️未达成共识'

            blocks.append(f"- 📅 {ref_topic}{consensus_tag}\n  > {ref_text}")

        return '\n\n'.join(blocks)

    def _get_openclaw_cmd(self) -> str:
        """获取 openclaw 命令路径（优先环境变量 → 配置 → PATH）"""
        import shutil
        # 1. 环境变量最优先
        env_path = os.environ.get('OPENCLAW_PATH', '')
        if env_path:
            return env_path
        # 2. 配置中的自定义路径
        custom_path = self.config.get('openclaw_path', '')
        if custom_path:
            return custom_path
        # 3. 在 PATH 中查找
        found = shutil.which('openclaw')
        if found:
            return found
        # 4. 默认名（依赖系统 PATH）
        return 'openclaw'

    def _call_agent(self, agent_id: str, prompt: str, timeout: int = 180) -> str:
        """通过 OpenClaw CLI 调用参与者 agent，返回其发言"""
        import subprocess
        import json as _json

        agent_name = self._get_participant_name(agent_id)
        try:
            cmd = self._get_openclaw_cmd()
            result = subprocess.run(
                [cmd, "agent", "--agent", agent_id,
                 "--message", prompt, "--json"],
                capture_output=True, text=True, timeout=timeout
            )
            if result.returncode != 0:
                err = result.stderr.strip() or f"exit code {result.returncode}"
                return f"[{agent_name} ({agent_id}) 响应异常：{err}]"

            data = _json.loads(result.stdout)
            payloads = data.get('result', {}).get('payloads', [])
            if payloads and payloads[0].get('text'):
                usage = data.get('result', {}).get('meta', {}).get('agentMeta', {}).get('usage', {})
                if usage:
                    self._token_usage['input'] += usage.get('input', 0)
                    self._token_usage['output'] += usage.get('output', 0)
                    self._token_usage['total'] += usage.get('total', 0)
                return payloads[0]['text']

            return f"[{agent_name} ({agent_id}) 未返回有效内容]"

        except subprocess.TimeoutExpired:
            return f"[{agent_name} ({agent_id}) 响应超时（{timeout}秒）]"
        except _json.JSONDecodeError:
            return f"[{agent_name} ({agent_id}) 响应解析失败]"
        except FileNotFoundError:
            return "[Error: openclaw 命令未找到]"
        except Exception as e:
            return f"[Error: {e}]"

    def _get_feishu_token(self, app_id: str, app_secret: str) -> str:
        """统一获取飞书 tenant_access_token（带缓存+并发防护）"""
        with self._feishu_token_lock:
            # 缓存命中（预留30秒缓冲）
            if self._feishu_token and time.time() < self._feishu_token_expires - 30:
                return self._feishu_token

        import urllib.request
        import json as _json
        try:
            req = urllib.request.Request(
                "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
                data=_json.dumps({"app_id": app_id, "app_secret": app_secret}).encode(),
                headers={"Content-Type": "application/json"})
            resp = _json.loads(urllib.request.urlopen(req, timeout=15).read())
            token = resp.get("tenant_access_token", "")
            expire = resp.get("expire", 7200)
            if token:
                with self._feishu_token_lock:
                    self._feishu_token = token
                    self._feishu_token_expires = time.time() + expire
            return token
        except Exception as e:
            self._log_error(f"[feishu] 获取 token 失败: {e}")
            # 失败时尝试用旧缓存（仍在有效期内）
            with self._feishu_token_lock:
                if self._feishu_token and time.time() < self._feishu_token_expires:
                    return self._feishu_token
            return ""

    def _feishu_send_message(self, text: str):
        """通过飞书 API 直接发送消息到当前会话（群聊或私聊，实时发送）"""
        try:
            import urllib.request, json as _json

            # 1. 获取凭据和接收者
            app_id, app_secret = self._get_feishu_credentials()
            receive_id, id_type = self._get_feishu_receiver()
            if not all([app_id, app_secret, receive_id, id_type]):
                print("[feishu_send_message] 缺少飞书配置或接收者，跳过", flush=True)
                return

            # 2. 获取 tenant_access_token
            token = self._get_feishu_token(app_id, app_secret)
            if not token:
                print("[feishu_send_message] 获取 token 失败", flush=True)
                return

            # 3. 发送消息（自动适配群聊 chat_id / 私聊 open_id）
            msg_body = _json.dumps({
                "receive_id": receive_id,
                "msg_type": "text",
                "content": _json.dumps({"text": text}, ensure_ascii=False)
            }, ensure_ascii=False).encode("utf-8")
            req = urllib.request.Request(
                f"https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type={id_type}",
                data=msg_body,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json"
                })
            urllib.request.urlopen(req, timeout=15)
        except Exception as e:
            tb = traceback.format_exc()
            self._log_error(f"[feishu_send_message] {e}\n{tb}")

    def _get_feishu_credentials(self):
        """从 openclaw 配置中读取飞书凭据"""
        try:
            import json as _json
            config_path = os.path.join(_get_openclaw_home(), "openclaw.json")
            with open(config_path) as f:
                oc_cfg = _json.load(f)
            master = self.config.get('moderator_agent', 'discussion-master')
            acct = oc_cfg.get('channels', {}).get('feishu', {}).get('accounts', {}).get(master, {})
            return acct.get('appId', ''), acct.get('appSecret', '')
        except Exception:
            return '', ''

    def _get_feishu_receiver(self):
        """从 session 中获取飞书消息接收者，支持群聊和私聊

        按最后活跃时间排序，选最近使用的 session 作为接收者。
        这样无论用户在群聊还是私聊发起讨论，消息都会发到正确的地方。

        Returns:
            (receive_id, receive_id_type) 或 (None, None)
        """
        try:
            import json as _json
            sessions_path = os.path.join(
                _get_openclaw_home(), "agents",
                self.config.get('moderator_agent', 'discussion-master'),
                "sessions", "sessions.json")
            if not os.path.exists(sessions_path):
                return None, None
            with open(sessions_path) as f:
                sessions = _json.load(f)

            candidates = []
            for key, session in sessions.items():
                if 'subagent' in key:
                    continue
                dc = session.get('deliveryContext', {})
                to_val = dc.get('to', '')
                last_at = session.get('lastInteractionAt', 0)

                if to_val.startswith('chat:'):
                    gid = to_val.split(':', 1)[1]
                    if gid:
                        candidates.append((last_at, gid, 'chat_id'))
                elif to_val.startswith('user:'):
                    uid = to_val.split(':', 1)[1]
                    if uid:
                        candidates.append((last_at, uid, 'open_id'))

            if not candidates:
                return None, None
            candidates.sort(key=lambda x: x[0], reverse=True)
            return candidates[0][1], candidates[0][2]
        except Exception:
            return None, None

    @staticmethod
    def _get_feishu_bot_name(app_id: str, app_secret: str) -> str:
        """调用飞书 Bot API 获取机器人显示名称（无实例可调用，独立实现）"""
        try:
            import urllib.request, json as _json
            req = urllib.request.Request(
                "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
                data=_json.dumps({"app_id": app_id, "app_secret": app_secret}).encode(),
                headers={"Content-Type": "application/json"})
            resp = _json.loads(urllib.request.urlopen(req, timeout=15).read())
            token = resp.get("tenant_access_token", "")
            if not token:
                return ""
            req = urllib.request.Request(
                "https://open.feishu.cn/open-apis/bot/v3/info",
                headers={"Authorization": f"Bearer {token}"})
            resp = _json.loads(urllib.request.urlopen(req, timeout=15).read())
            return resp.get("bot", {}).get("app_name", "")
        except Exception:
            return ""

    def _load_meta(self, discussion_id: str) -> dict:
        """加载讨论元数据"""
        meta_path = os.path.join(self.discussions_path, discussion_id, 'meta.json')
        with open(meta_path, 'r', encoding='utf-8') as f:
            return json.load(f)

    def _save_meta(self, discussion_id: str, meta: dict):
        """保存讨论元数据"""
        meta_path = os.path.join(self.discussions_path, discussion_id, 'meta.json')
        with open(meta_path, 'w', encoding='utf-8') as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)

    def step_discussion(self, discussion_id: str) -> dict:
        """
        步进式讨论：每次调用 spawn 一个参与者并返回结构化结果。

        由 AI 循环调用。每次返回 action 字段指示 AI 下一步操作：

        - response: {action, round, max_rounds, participant, response, round_start}
          AI 输出"⏳ XXX发言中... ✅ XXX已发言"，然后继续 step

        - round_complete: {action, round, max_rounds, summary, discussion_complete}
          AI 输出本轮摘要。未完成则继续 step，完成则结束

        - complete: {action, report_path}
          AI 展示最终报告
        """
        if not self._validate_discussion_id(discussion_id):
            return {'action': 'error', 'error': 'invalid_id',
                    'message': f'讨论ID不合法：{discussion_id}'}
        meta = self._load_meta(discussion_id)
        participants = meta['participants']
        max_rounds = meta['max_rounds']

        # 初始化步进状态
        if '_step_round' not in meta:
            meta['_step_round'] = meta.get('current_round', 0) + 1
            meta['_step_idx'] = 0
            meta['_step_responses'] = {}
            meta['_step_summaries'] = []
            self.update_discussion_status(
                discussion_id, 'active',
                current_round=meta.get('current_round', 0))
            self._save_meta(discussion_id, meta)

        # ====== 讨论已完成（共识或轮数上限） ======
        if meta.get('consensus_reached') or meta['_step_round'] > max_rounds:
            report_path = self.generate_final_report(
                discussion_id, meta.get('_step_summaries', []))
            if meta['_step_round'] <= max_rounds:
                meta['_step_round'] = max_rounds + 1
                self._save_meta(discussion_id, meta)
            return {
                'action': 'complete',
                'report_path': report_path,
                'hint': '讨论已结束，读取报告展示给用户',
            }

        # ====== 本轮全部发言完毕 → 收尾 ======
        if meta['_step_idx'] >= len(participants):
            summary = self.execute_round(
                discussion_id, meta['_step_round'], meta['_step_responses'])
            meta['_step_summaries'].append(summary)

            detection_mode = self._get_defaults().get('consensus_detection', 'auto')
            consensus_result = self.check_consensus_with_mode(
                meta['_step_responses'], detection_mode)
            meta['consensus_reached'] = consensus_result.get('consensus_reached', False)

            self.update_discussion_status(
                discussion_id, 'active',
                current_round=meta['_step_round'],
                consensus_reached=meta['consensus_reached'])

            if meta['consensus_reached'] or meta['_step_round'] >= max_rounds:
                meta['_step_round'] = max_rounds + 1
                report_path = self.generate_final_report(
                    discussion_id, meta['_step_summaries'])
                self._save_meta(discussion_id, meta)
                return {
                    'action': 'complete',
                    'report_path': report_path,
                    'hint': '讨论已结束，读取报告展示给用户',
                }

            meta['_step_round'] += 1
            meta['_step_idx'] = 0
            meta['_step_responses'] = {}
            self._save_meta(discussion_id, meta)
            return {
                'action': 'round_complete',
                'round': meta['_step_round'] - 1,
                'max_rounds': max_rounds,
                'summary': summary,
                'discussion_complete': False,
                'hint': '继续步进，不要询问用户',
            }

        # ====== 派发下一个参与者 ======
        name = participants[meta['_step_idx']]
        agent_id = self._get_agent_id(name)
        if not agent_id:
            meta['_step_idx'] += 1
            self._save_meta(discussion_id, meta)
            return {
                'action': 'response',
                'round': meta['_step_round'],
                'max_rounds': max_rounds,
                'participant': name,
                'response': f'[未找到 {self._format_participant_display(name)} 的 agent 配置]',
                'round_start': meta['_step_idx'] == 1,
                'hint': '跳过该参与者，继续步进',
            }

        prev_context = ''
        if meta['_step_summaries']:
            lines = []
            for i, s in enumerate(meta['_step_summaries']):
                c = s.get('consensus', '暂无')
                d = '、'.join(
                    v[:80] for v in s.get('key_points', {}).values())
                lines.append(f"第{i+1}轮：{c} | {d}")
            prev_context = '\n'.join(lines)

        prompt = self._build_spawn_prompt(
            meta['topic'], meta['_step_round'], max_rounds,
            name, prev_context, meta['_step_responses'])

        agent_timeout = self._get_defaults().get('round_timeout_ms', 120000) // 1000
        response = self._call_agent(agent_id, prompt, timeout=agent_timeout)

        meta['_step_responses'][name] = response
        meta['_step_idx'] += 1
        meta['current_round'] = meta['_step_round']
        self._save_meta(discussion_id, meta)

        round_start = meta['_step_idx'] == 1
        return {
            'action': 'response',
            'round': meta['_step_round'],
            'max_rounds': max_rounds,
            'participant': name,
            'response': response,
            'round_start': round_start,
            'hint': '继续步进，不要询问用户',
        }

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

    def get_content(self, discussion_id: str, content_type: str = 'transcript') -> str:
        """获取讨论内容（完整记录或报告）

        Args:
            discussion_id: 讨论 ID
            content_type: 'transcript'（完整记录）, 'report'（最终报告）, 'summary'（摘要）

        Returns:
            文件内容，文件不存在时返回错误提示
        """
        if not self._validate_discussion_id(discussion_id):
            return '错误：讨论ID不合法'
        disc_dir = os.path.join(self.discussions_path, discussion_id)
        files = {
            'transcript': 'transcript_full.md',
            'report': 'report_final.md',
            'summary': 'transcript_summary.md',
        }
        filename = files.get(content_type, 'transcript_full.md')
        filepath = os.path.join(disc_dir, filename)
        if not os.path.exists(filepath):
            archive_dir = os.path.join(self.discussions_path, 'mmd_archive', discussion_id)
            if os.path.exists(archive_dir):
                filepath = os.path.join(archive_dir, filename)
        if not os.path.exists(filepath):
            return f"[讨论 {discussion_id} 的 {filename} 不存在]"
        with open(filepath, 'r', encoding='utf-8') as f:
            return f.read()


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
        print("  python3 mmd_engine.py spawn <discussion_id>")
        print("  python3 mmd_engine.py step <discussion_id>")
        print("  python3 mmd_engine.py get <discussion_id> [transcript|report|summary]")
        print("  python3 mmd_engine.py status <discussion_id>")
        print("  python3 mmd_engine.py list")
        print("  python3 mmd_engine.py cleanup")
        return
    
    cmd = sys.argv[1]
    
    if cmd == 'create':
        parser = argparse.ArgumentParser()
        parser.add_argument('topic', nargs='?', default='测试讨论')
        parser.add_argument('participants', nargs='?', default='后端码农,前端码农')
        parser.add_argument('max_rounds', type=int, nargs='?', default=None)
        parser.add_argument('--ref', default='', help='历史讨论ID，多个用逗号分隔')
        args = parser.parse_args(sys.argv[2:])

        participants = args.participants.split(',')
        references = [r.strip() for r in args.ref.split(',') if r.strip()] if args.ref else []
        did = engine.create_discussion(args.topic, participants, args.max_rounds, references=references)
        ref_info = f" ref={references}" if references else ''
        print(f"讨论已创建: {did} (max_rounds={args.max_rounds}{ref_info})")

    elif cmd == 'round':
        did = sys.argv[2]
        round_num = int(sys.argv[3])
        inputs = json.loads(sys.argv[4]) if len(sys.argv) > 4 else {}
        summary = engine.execute_round(did, round_num, inputs)
        print(f"第 {round_num} 轮完成:")
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    
    elif cmd == 'get':
        did = sys.argv[2] if len(sys.argv) > 2 else ''
        content_type = sys.argv[3] if len(sys.argv) > 3 else 'transcript'
        if not did:
            print("用法: python3 mmd_engine.py get <discussion_id> [transcript|report|summary]")
            sys.exit(1)
        content = engine.get_content(did, content_type)
        print(f"===CONTENT_START===")
        print(content)
        print(f"===CONTENT_END===")

    elif cmd == 'status':
        did = sys.argv[2]
        if not engine._validate_discussion_id(did):
            print("错误：讨论ID不合法")
            sys.exit(1)
        disc_dir = os.path.join(engine.discussions_path, did, 'meta.json')
        with open(disc_dir, 'r') as f:
            print(json.dumps(json.load(f), indent=2, ensure_ascii=False))
    
    elif cmd == 'list':
        index_path = os.path.join(engine.discussions_path, 'index.json')
        if not os.path.exists(index_path):
            print("[]")
            return
        with open(index_path, 'r', encoding='utf-8') as f:
            index = json.load(f)
        discussions = []
        for d in index.get('discussions', []):
            discussions.append({
                'id': d.get('id', ''),
                'topic': d.get('topic', ''),
                'created': d.get('created', ''),
                'status': d.get('status', ''),
                'participants': d.get('participants', []),
            })
        print(json.dumps(discussions, indent=2, ensure_ascii=False))

    elif cmd == 'cleanup':
        removed = engine.cleanup_old_discussions(engine._get_defaults().get('auto_archive_days', 3))
        print(f"清理完成，删除 {removed} 个讨论")

    elif cmd == 'spawn':
        did = sys.argv[2] if len(sys.argv) > 2 else None
        if not did:
            print("错误：请指定 discussion_id")
            sys.exit(1)
        result = engine.spawn_discussion(did)
        print("\n===RESULT===")
        print(json.dumps(result, indent=2, ensure_ascii=False))

    elif cmd == 'step':
        did = sys.argv[2] if len(sys.argv) > 2 else None
        if not did:
            print("错误：请指定 discussion_id")
            sys.exit(1)
        result = engine.step_discussion(did)
        print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()