#!/usr/bin/env python3
"""测试 step_discussion 所有分支路径"""
import json, os, sys, tempfile, unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mmd_engine import MMDEngine


class TestStepDiscussion(unittest.TestCase):
    """step_discussion 分支覆盖测试"""

    def setUp(self):
        # 临时目录模拟 skill_root
        self.tmpdir = tempfile.TemporaryDirectory()
        self.skill_root = self.tmpdir.name

        # 创建 config.json 和 mmd_discussions/
        os.makedirs(os.path.join(self.skill_root, 'mmd_discussions'))

        self._write_config({
            'defaults': {
                'max_rounds': {'value': 3, 'range': [1, 10], 'type': 'integer'},
                'consensus_detection': {'value': 'fast', 'options': ['fast', 'llm', 'auto'], 'type': 'enum'},
            },
            'participants': [
                {'name': '后端码农', 'agentId': 'backend'},
                {'name': '前端码农', 'agentId': 'frontend'},
            ]
        })

        self.engine = MMDEngine(self.skill_root)

    def tearDown(self):
        self.tmpdir.cleanup()

    # ---- 辅助方法 ----

    def _write_config(self, cfg):
        with open(os.path.join(self.skill_root, 'config.json'), 'w') as f:
            json.dump(cfg, f, ensure_ascii=False)

    def _create_discussion(self, topic='test', participants=None, max_rounds=3):
        if participants is None:
            participants = ['后端码农', '前端码农']
        did = self.engine.create_discussion(topic, participants, max_rounds)
        return did

    def _read_meta(self, did):
        path = os.path.join(self.engine.discussions_path, did, 'meta.json')
        with open(path) as f:
            return json.load(f)

    def _set_meta(self, did, meta):
        path = os.path.join(self.engine.discussions_path, did, 'meta.json')
        with open(path, 'w') as f:
            json.dump(meta, f, ensure_ascii=False)

    def _set_step_state(self, did, step_round, step_idx, responses=None, summaries=None,
                        consensus=False):
        meta = self._read_meta(did)
        meta['_step_round'] = step_round
        meta['_step_idx'] = step_idx
        meta['_step_responses'] = responses or {}
        meta['_step_summaries'] = summaries or []
        meta['consensus_reached'] = consensus
        self._set_meta(did, meta)
        return meta

    def _set_current_round(self, did, r):
        meta = self._read_meta(did)
        meta['current_round'] = r
        self._set_meta(did, meta)

    # ---- Tests ----

    def test_first_call_initializes_state(self):
        """首次调用初始化 _step_round=1, _step_idx=0"""
        did = self._create_discussion()
        with patch.object(self.engine, '_call_agent', return_value='测试发言内容'):
            r = self.engine.step_discussion(did)

        self.assertEqual(r['action'], 'response')
        self.assertEqual(r['participant'], '后端码农')
        self.assertEqual(r['round'], 1)
        self.assertEqual(r['round_start'], True)

    def test_first_call_from_already_active(self):
        """已在第2轮时首次调用 step，从 current_round 继续"""
        did = self._create_discussion(topic='active_start')
        self._set_current_round(did, 2)
        with patch.object(self.engine, '_call_agent', return_value='hello'):
            r = self.engine.step_discussion(did)
        self.assertEqual(r['action'], 'response')
        self.assertEqual(r['round'], 3)  # current_round + 1

    def test_round_start_second_participant(self):
        """同一轮第二个参与者 round_start=false"""
        did = self._create_discussion()
        self._set_step_state(did, step_round=1, step_idx=0)
        with patch.object(self.engine, '_call_agent', return_value='发言'):
            r1 = self.engine.step_discussion(did)
        self.assertEqual(r1['round_start'], True)

        with patch.object(self.engine, '_call_agent', return_value='发言2'):
            r2 = self.engine.step_discussion(did)
        self.assertEqual(r2['round_start'], False)

    def test_round_complete_not_final(self):
        """所有参与者发言后，非最后一轮返回 round_complete + discussion_complete=false"""
        did = self._create_discussion(max_rounds=3)
        # 设状态：第1轮，2个参与者都发过言了(_step_idx=2)
        self._set_step_state(did, step_round=1, step_idx=2,
                             responses={'后端码农': 'a', '前端码农': 'b'})

        with patch.object(self.engine, 'check_consensus_with_mode',
                          return_value={'consensus_reached': False}):
            r = self.engine.step_discussion(did)

        self.assertEqual(r['action'], 'round_complete')
        self.assertEqual(r['round'], 1)
        self.assertEqual(r['discussion_complete'], False)
        # 状态已经推进到下一轮
        meta = self._read_meta(did)
        self.assertEqual(meta['_step_round'], 2)
        self.assertEqual(meta['_step_idx'], 0)

    def test_complete_on_consensus(self):
        """共识达成 → complete"""
        did = self._create_discussion(max_rounds=3)
        self._set_step_state(did, step_round=1, step_idx=2,
                             responses={'后端码农': '同意', '前端码农': '同意'})

        with patch.object(self.engine, 'check_consensus_with_mode',
                          return_value={'consensus_reached': True}):
            r = self.engine.step_discussion(did)

        self.assertEqual(r['action'], 'complete')
        self.assertIn('report_path', r)

    def test_complete_on_max_rounds(self):
        """最后一轮结束 → complete（即使无共识）"""
        did = self._create_discussion(max_rounds=2)
        self._set_step_state(did, step_round=2, step_idx=2,
                             responses={'后端码农': 'x', '前端码农': 'y'})

        with patch.object(self.engine, 'check_consensus_with_mode',
                          return_value={'consensus_reached': False}):
            r = self.engine.step_discussion(did)

        self.assertEqual(r['action'], 'complete')
        self.assertIn('report_path', r)

    def test_guard_check_consensus_already_true(self):
        """meta 中 consensus_reached=True 时直接返回 complete"""
        did = self._create_discussion()
        self._set_step_state(did, step_round=1, step_idx=2,
                             responses={'a': 'b'}, consensus=True)
        r = self.engine.step_discussion(did)
        self.assertEqual(r['action'], 'complete')

    def test_guard_check_step_round_ge_max(self):
        """_step_round >= max_rounds 时直接返回 complete"""
        did = self._create_discussion(max_rounds=2)
        self._set_step_state(did, step_round=2, step_idx=2,
                             responses={'a': 'b'})
        r = self.engine.step_discussion(did)
        self.assertEqual(r['action'], 'complete')

    def test_agent_not_found_skips(self):
        """参与者 agentId 不存在 → 返回带错误信息的 response"""
        did = self._create_discussion(participants=['不存在的人'])
        r = self.engine.step_discussion(did)
        self.assertEqual(r['action'], 'response')
        self.assertIn('未找到', r['response'])

    def test_full_3_round_flow(self):
        """完整 3 轮流程：response ×6 → round_complete ×2 → complete"""
        did = self._create_discussion(topic='full_flow', max_rounds=3)
        results = []

        with patch.object(self.engine, '_call_agent', return_value='分析结论...'):
            with patch.object(self.engine, 'check_consensus_with_mode',
                              return_value={'consensus_reached': False}):
                for _ in range(20):
                    r = self.engine.step_discussion(did)
                    results.append(r['action'])
                    if r['action'] == 'complete':
                        break

        # 3轮 × 2人 = 6次 response，2次 round_complete（前2轮），最后 complete
        self.assertEqual(results.count('response'), 6)
        self.assertEqual(results.count('round_complete'), 2)
        self.assertEqual(results.count('complete'), 1)
        self.assertEqual(len(results), 9)

    def test_immediate_complete_on_first_call(self):
        """如果 consensus_reached=True 且 _step_round 已设，直接 complete"""
        did = self._create_discussion()
        self._set_step_state(did, step_round=1, step_idx=0,
                             consensus=True)
        r = self.engine.step_discussion(did)
        self.assertEqual(r['action'], 'complete')

    def test_round_complete_generates_summary(self):
        """round_complete 包含正确摘要字段"""
        did = self._create_discussion(max_rounds=2)
        self._set_step_state(did, step_round=1, step_idx=2,
                             responses={'后端码农': '云服务好', '前端码农': '云服务好'})

        with patch.object(self.engine, 'check_consensus_with_mode',
                          return_value={'consensus_reached': False}):
            r = self.engine.step_discussion(did)

        self.assertEqual(r['action'], 'round_complete')
        self.assertIn('summary', r)
        self.assertIn('consensus', r['summary'])

    def test_prev_context_includes_prior_summaries(self):
        """后续轮次 prompt 包含前几轮摘要"""
        did = self._create_discussion(max_rounds=3)
        summaries = [{'consensus': '一致', 'divergence': '无', 'key_points': {'A': 'x'}}]
        self._set_step_state(did, step_round=2, step_idx=0,
                             responses={}, summaries=summaries)

        orig_build = self.engine._build_spawn_prompt
        captured = {}

        def spy_build(topic, r, m, name, ctx, prev_in):
            captured['ctx'] = ctx
            return orig_build(topic, r, m, name, ctx, prev_in)

        self.engine._build_spawn_prompt = spy_build
        with patch.object(self.engine, '_call_agent', return_value='hello'):
            self.engine.step_discussion(did)

        self.assertIn('第1轮', captured['ctx'])
        self.assertIn('一致', captured['ctx'])

    def test_call_agent_error_response(self):
        """_call_agent 返回错误消息仍能正常处理"""
        did = self._create_discussion()
        with patch.object(self.engine, '_call_agent',
                          return_value='[backend 响应异常：timeout]'):
            r = self.engine.step_discussion(did)

        self.assertEqual(r['action'], 'response')
        self.assertEqual(r['participant'], '后端码农')
        self.assertTrue(r['response'].startswith('[backend'))

    def test_max_rounds_1(self):
        """max_rounds=1：一轮后直接 complete"""
        did = self._create_discussion(max_rounds=1)

        with patch.object(self.engine, '_call_agent', return_value='ok'):
            with patch.object(self.engine, 'check_consensus_with_mode',
                              return_value={'consensus_reached': False}):
                r1 = self.engine.step_discussion(did)
                self.assertEqual(r1['action'], 'response')

                r2 = self.engine.step_discussion(did)
                self.assertEqual(r2['action'], 'response')

                r3 = self.engine.step_discussion(did)
                self.assertEqual(r3['action'], 'complete')

    def test_single_participant(self):
        """单参与者讨论：每个轮次只有一个人发言"""
        did = self._create_discussion(participants=['后端码农'], max_rounds=2)

        with patch.object(self.engine, '_call_agent', return_value='ok'):
            with patch.object(self.engine, 'check_consensus_with_mode',
                              return_value={'consensus_reached': False}):
                r1 = self.engine.step_discussion(did)
                self.assertEqual(r1['action'], 'response')
                self.assertEqual(r1['participant'], '后端码农')
                self.assertEqual(r1['round_start'], True)

                r2 = self.engine.step_discussion(did)
                self.assertEqual(r2['action'], 'round_complete')
                self.assertEqual(r2['discussion_complete'], False)

                r3 = self.engine.step_discussion(did)
                self.assertEqual(r3['action'], 'response')

                r4 = self.engine.step_discussion(did)
                self.assertEqual(r4['action'], 'complete')


if __name__ == '__main__':
    unittest.main(verbosity=2)
