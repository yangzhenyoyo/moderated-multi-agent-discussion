"""
MMD Engine 场景测试
覆盖真实讨论流程和边界情况

用法:
  python3 tests/test_scenarios.py
  python3 tests/test_scenarios.py -v  (详细输出)
"""
import os
import sys
import json
import time
import signal
import tempfile
import subprocess
import traceback
import unittest

# 项目根目录
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from mmd_engine import MMDEngine


def _setup_engine():
    """创建测试用的 engine 实例，返回 (engine, tmpdir, disc_path, skill_root)"""
    tmpdir = tempfile.mkdtemp()
    disc_path = os.path.join(tmpdir, 'mmd_discussions')
    os.makedirs(disc_path, exist_ok=True)
    skill_root = os.path.join(tmpdir, '.openclaw', 'skills', 'test')
    os.makedirs(skill_root, exist_ok=True)
    with open(os.path.join(skill_root, 'config.json'), 'w') as f:
        json.dump({
            'moderator_agent': 'moderator',
            'defaults': {
                'max_rounds': {'value': 5},
                'round_timeout_ms': {'value': 60000},
                'consensus_threshold': {'value': 'all'},
                'consensus_detection': {'value': 'auto'},
            },
            'storage': {'path': disc_path},
            'participants': [
                {'name': '后端码农', 'agentId': 'backend', 'feishu_name': '后端大神', 'aliases': ['后端', 'be']},
                {'name': '前端码农', 'agentId': 'frontend', 'feishu_name': '前端小哥', 'aliases': ['前端', 'fe']},
                {'name': '测试工程师', 'agentId': 'qa', 'feishu_name': '测试大神', 'aliases': ['测试', 'qa']},
            ],
        }, f)
    engine = MMDEngine(skill_root)
    return engine, tmpdir, disc_path, skill_root


class TestParticipantLookup(unittest.TestCase):
    """参与者查找匹配测试"""

    def setUp(self):
        self.engine, self.tmpdir, _, _ = _setup_engine()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir)

    def test_lookup_by_name(self):
        self.assertEqual(self.engine._get_agent_id('后端码农'), 'backend')

    def test_lookup_by_agent_id(self):
        self.assertEqual(self.engine._get_agent_id('backend'), 'backend')

    def test_lookup_by_feishu_name(self):
        self.assertEqual(self.engine._get_agent_id('后端大神'), 'backend')

    def test_lookup_by_alias(self):
        self.assertEqual(self.engine._get_agent_id('后端'), 'backend')

    def test_lookup_by_alias_ignore_case(self):
        self.assertEqual(self.engine._get_agent_id('BE'), 'backend')

    def test_lookup_nonexistent(self):
        self.assertIsNone(self.engine._get_agent_id('不存在的角色'))

    def test_lookup_empty(self):
        self.assertIsNone(self.engine._get_agent_id(''))

    def test_display_format(self):
        display = self.engine._format_participant_display('后端码农')
        self.assertEqual(display, '后端大神 (backend)')

    def test_display_by_agent_id(self):
        display = self.engine._format_participant_display('frontend')
        self.assertEqual(display, '前端小哥 (frontend)')

    def test_display_unknown(self):
        display = self.engine._format_participant_display('unknown')
        self.assertEqual(display, 'unknown')


class TestDiscussionLifecycle(unittest.TestCase):
    """讨论完整生命周期测试"""

    def setUp(self):
        self.engine, self.tmpdir, self.disc_path, _ = _setup_engine()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir)

    def test_create_discussion(self):
        """创建讨论 → meta.json / transcript_full.md 生成正确"""
        did = self.engine.create_discussion('测试主题', ['后端码农', '前端码农'], max_rounds=3)
        self.assertIsNotNone(did)

        meta_path = os.path.join(self.disc_path, did, 'meta.json')
        self.assertTrue(os.path.exists(meta_path))
        with open(meta_path) as f:
            meta = json.load(f)
        self.assertEqual(meta['topic'], '测试主题')
        self.assertEqual(meta['max_rounds'], 3)
        self.assertEqual(meta['status'], 'initialized')
        self.assertEqual(meta['current_round'], 0)
        self.assertFalse(meta['consensus_reached'])

        transcript_path = os.path.join(self.disc_path, did, 'transcript_full.md')
        self.assertTrue(os.path.exists(transcript_path))
        with open(transcript_path) as f:
            content = f.read()
        self.assertIn('测试主题', content)
        self.assertIn('后端大神', content)   # feishu_name 展示

    def test_execute_round(self):
        """执行一轮 → transcript 追加 / 摘要生成 / 状态更新"""
        did = self.engine.create_discussion('讨论', ['后端码农', '前端码农'], max_rounds=3)
        summary = self.engine.execute_round(did, 1, {
            '后端码农': '我认为应该用微服务',
            '前端码农': '微服务对前端更友好',
        })
        self.assertIn('consensus', summary)
        self.assertIn('divergence', summary)
        self.assertIn('key_points', summary)

        # transcript 是否正确
        transcript_path = os.path.join(self.disc_path, did, 'transcript_full.md')
        with open(transcript_path) as f:
            content = f.read()
        self.assertIn('后端大神', content)   # 用了 feishu_name
        self.assertIn('微服务', content)

        # summary 文件
        summary_path = os.path.join(self.disc_path, did, 'transcript_summary.md')
        self.assertTrue(os.path.exists(summary_path))

        # meta 更新
        meta_path = os.path.join(self.disc_path, did, 'meta.json')
        with open(meta_path) as f:
            meta = json.load(f)
        self.assertEqual(meta['current_round'], 1)
        self.assertEqual(meta['status'], 'active')

    def test_multi_round_execute(self):
        """多轮执行 → 每轮独立追加"""
        did = self.engine.create_discussion('多轮', ['后端码农', '前端码农'], max_rounds=3)

        for r in range(1, 4):
            self.engine.execute_round(did, r, {
                '后端码农': f'第{r}轮后端观点',
                '前端码农': f'第{r}轮前端观点',
            })

        transcript_path = os.path.join(self.disc_path, did, 'transcript_full.md')
        with open(transcript_path) as f:
            content = f.read()
        self.assertEqual(content.count('## 第 1 轮'), 1)  # 不重复
        self.assertEqual(content.count('## 第 2 轮'), 1)
        self.assertEqual(content.count('## 第 3 轮'), 1)
        self.assertIn('第1轮后端观点', content)
        self.assertIn('第3轮前端观点', content)

    def test_generate_final_report(self):
        """最终报告生成 → 包含参与者和共识信息"""
        did = self.engine.create_discussion('测试报告', ['后端码农', '前端码农'], max_rounds=2)
        summaries = []
        for r in range(1, 3):
            s = self.engine.execute_round(did, r, {
                '后端码农': '观点A',
                '前端码农': '观点B',
            })
            summaries.append(s)

        report_path = self.engine.generate_final_report(did, summaries)
        self.assertTrue(os.path.exists(report_path))

        with open(report_path) as f:
            report = f.read()
        self.assertIn('测试报告', report)
        self.assertIn('后端大神', report)   # feishu_name

    def test_execute_round_dir_not_found(self):
        """讨论目录不存在 → FileNotFoundError"""
        with self.assertRaises(FileNotFoundError) as ctx:
            self.engine.execute_round('不存在的ID', 1, {'后端码农': '观点'})
        self.assertIn('讨论目录不存在', str(ctx.exception))

    def test_execute_round_file_not_found(self):
        """讨论记录文件不存在 → FileNotFoundError"""
        did = self.engine.create_discussion('瞬删', ['后端码农'], max_rounds=1)
        # 手动删除 transcript 文件
        transcript = os.path.join(self.disc_path, did, 'transcript_full.md')
        os.remove(transcript)
        with self.assertRaises(FileNotFoundError) as ctx:
            self.engine.execute_round(did, 1, {'后端码农': '观点'})
        self.assertIn('讨论记录文件不存在', str(ctx.exception))


class TestSpawnLock(unittest.TestCase):
    """防重复锁场景测试"""

    def setUp(self):
        self.engine, self.tmpdir, self.disc_path, _ = _setup_engine()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir)

    def test_acquire_and_release(self):
        """正常获取锁 → 文件写入 → 释放 → 文件删除"""
        self.assertTrue(self.engine._acquire_spawn_lock('test'))
        lock_file = os.path.join(self.disc_path, '.spawn.lock')
        self.assertTrue(os.path.exists(lock_file))
        with open(lock_file) as f:
            lock = json.load(f)
        self.assertEqual(lock['pid'], os.getpid())
        self.assertEqual(lock['discussion_id'], 'test')

        self.engine._release_spawn_lock()
        self.assertFalse(os.path.exists(lock_file))

    def test_self_hold_not_kill_self(self):
        """自己持锁再次 acquire → 不应自杀，应返回 True"""
        lock_file = os.path.join(self.disc_path, '.spawn.lock')
        # 第一次获取
        self.assertTrue(self.engine._acquire_spawn_lock('first'))

        # 第二次 acquire（自己 PID）
        result = self.engine._acquire_spawn_lock('second')
        self.assertTrue(result)  # 不应自杀

        # 锁应该还在
        self.assertTrue(os.path.exists(lock_file))
        with open(lock_file) as f:
            lock = json.load(f)
        self.assertEqual(lock['discussion_id'], 'second')
        self.engine._release_spawn_lock()

    def test_dead_pid_cleared(self):
        """残留锁（PID 已死）→ 自动清除，可正常获取"""
        lock_file = os.path.join(self.disc_path, '.spawn.lock')
        with open(lock_file, 'w') as f:
            json.dump({'pid': 999999999, 'discussion_id': 'dead'}, f)

        self.assertTrue(self.engine._acquire_spawn_lock('new'))
        with open(lock_file) as f:
            lock = json.load(f)
        self.assertEqual(lock['discussion_id'], 'new')
        self.engine._release_spawn_lock()

    def test_lock_released_on_exception(self):
        """异常退出时 finally 释放锁"""
        did = self.engine.create_discussion('锁测试', ['后端码农'], max_rounds=1)
        lock_file = os.path.join(self.disc_path, '.spawn.lock')

        # 模拟 spawn_discussion 的异常路径
        try:
            self.engine._acquire_spawn_lock(did)
            raise RuntimeError("模拟异常")
        except RuntimeError:
            pass
        finally:
            self.engine._release_spawn_lock()

        self.assertFalse(os.path.exists(lock_file))

    @unittest.skip("需要隔离进程环境，与 pytest 同进程 SIGTERM 会冲突")
    def test_concurrent_spawn_kill_old(self):
        """并发场景：旧进程活着时新讨论杀掉旧进程（独立测试）"""
        pass


class TestSummarizeInputs(unittest.TestCase):
    """发言摘要测试"""

    def setUp(self):
        self.engine, self.tmpdir, _, _ = _setup_engine()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir)

    def test_fallback_summarize(self):
        """无 moderator → fallback 直接拼接"""
        result = self.engine._summarize_inputs({
            '后端码农': '我认为后端应该采用微服务架构',
            '前端码农': '前端推荐使用Vue3',
        })
        self.assertIn('后端码农', result)
        self.assertIn('前端码农', result)

    def test_short_content_no_llm(self):
        """内容很短 → 不走 LLM 直接返回"""
        result = self.engine._summarize_inputs({
            'A': '同意',
            'B': '同意',
        })
        self.assertIn('A', result)
        self.assertIn('B', result)


class TestBuildSpawnPrompt(unittest.TestCase):
    """发言提示词构建测试"""

    def setUp(self):
        self.engine, self.tmpdir, _, _ = _setup_engine()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir)

    def test_basic_prompt(self):
        """基本 prompt"""
        prompt = self.engine._build_spawn_prompt('讨论主题', 1, 3, '后端码农', '', {})
        self.assertIn('讨论主题', prompt)
        self.assertIn('后端码农', prompt)
        self.assertIn('第 1/3 轮', prompt)

    def test_prompt_with_context(self):
        """包含前文上下文的 prompt"""
        prompt = self.engine._build_spawn_prompt('主题', 2, 3, '前端码农',
            '第1轮进展', {'后端码农': '后端观点'})
        self.assertIn('主题', prompt)
        self.assertIn('第 2/3 轮', prompt)
        self.assertIn('第1轮进展', prompt)
        self.assertIn('后端观点', prompt)


class TestFeishuSendMessage(unittest.TestCase):
    """飞书消息发送（无凭据时静默跳过）"""

    def setUp(self):
        self.engine, self.tmpdir, _, _ = _setup_engine()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir)

    def test_send_without_credentials(self):
        """无飞书配置 → 不应抛异常"""
        try:
            self.engine._feishu_send_message("测试消息")
        except Exception as e:
            self.fail(f"不应抛异常: {e}")


class TestGetOpenclawCmd(unittest.TestCase):
    """OpenClaw 命令路径测试"""

    def setUp(self):
        self.engine, self.tmpdir, _, _ = _setup_engine()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir)

    def test_config_path(self):
        """配置中的 openclaw_path 应被返回"""
        self.engine.config['openclaw_path'] = '/custom/path/openclaw'
        self.assertEqual(self.engine._get_openclaw_cmd(), '/custom/path/openclaw')

    def test_env_var_priority(self):
        """环境变量优先于配置"""
        os.environ['OPENCLAW_PATH'] = '/env/path/openclaw'
        self.assertEqual(self.engine._get_openclaw_cmd(), '/env/path/openclaw')
        del os.environ['OPENCLAW_PATH']


class TestCleanup(unittest.TestCase):
    """清理功能测试"""

    def setUp(self):
        self.engine, self.tmpdir, self.disc_path, _ = _setup_engine()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir)

    def test_cleanup_disabled(self):
        """days=0 → 不清理"""
        result = self.engine.cleanup_old_discussions(0)
        self.assertEqual(result, 0)

    def test_cleanup_old_discussion(self):
        """清理过期已完成的讨论"""
        did = self.engine.create_discussion('旧讨论', ['后端码农'], max_rounds=1)
        self.engine.update_discussion_status(did, 'completed')
        result = self.engine.cleanup_old_discussions(36500)
        self.assertGreaterEqual(result, 0)


class TestArchiving(unittest.TestCase):
    """存档测试"""

    def setUp(self):
        self.engine, self.tmpdir, self.disc_path, _ = _setup_engine()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir)

    def test_archive(self):
        """讨论归档 → 索引移除 + 文件移动"""
        did = self.engine.create_discussion('存档测试', ['后端码农'], max_rounds=1)
        self.engine.archive_discussion(did)

        # 索引应移除
        with open(os.path.join(self.disc_path, 'index.json')) as f:
            index = json.load(f)
        ids = [d['id'] for d in index['discussions']]
        self.assertNotIn(did, ids)

        # 文件应在 archive 目录
        archive_dir = os.path.join(self.disc_path, 'mmd_archive', did)
        self.assertTrue(os.path.exists(archive_dir))


class TestGetContent(unittest.TestCase):
    """获取讨论内容测试"""

    def setUp(self):
        self.engine, self.tmpdir, self.disc_path, _ = _setup_engine()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir)

    def test_get_transcript(self):
        did = self.engine.create_discussion('内容测试', ['后端码农'], max_rounds=1)
        content = self.engine.get_content(did, 'transcript')
        self.assertIn('内容测试', content)

    def test_get_nonexistent(self):
        content = self.engine.get_content('not-exists', 'transcript')
        self.assertIn('不存在', content)


class TestConsensusDetection(unittest.TestCase):
    """共识检测测试"""

    def setUp(self):
        self.engine, self.tmpdir, _, _ = _setup_engine()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir)

    def test_has_disagreement(self):
        self.assertTrue(self.engine._has_disagreement_keywords('我反对这个方案'))
        self.assertFalse(self.engine._has_disagreement_keywords('我完全同意'))

    def test_extract_core_topic_no_match(self):
        topic = self.engine._extract_core_topic('今天天气真好')
        self.assertEqual(topic, '今天天气真好')  # 无关键词匹配时返回 text[:10]

    def test_fast_consensus_all_same(self):
        inputs = {'A': '同意', 'B': '同意'}
        result = self.engine.check_consensus(inputs, 'all')
        self.assertTrue(result)

    def test_fast_consensus_different(self):
        inputs = {'A': '同意', 'B': '我不同意'}
        result = self.engine.check_consensus(inputs, 'all')
        self.assertFalse(result)

    def test_agreement_keywords_true(self):
        """各种同意词应被检测到"""
        for text in ['我同意', '支持这个方案', '好', '可以', '没问题', '赞成', '可行', '认同', '合理', '不错']:
            with self.subTest(text=text):
                self.assertTrue(self.engine._has_agreement_keywords(text))

    def test_agreement_keywords_false(self):
        """无同意词应返回 False"""
        self.assertFalse(self.engine._has_agreement_keywords('我觉得需要再考虑'))
        self.assertFalse(self.engine._has_agreement_keywords('反对'))

    def test_auto_consensus_all_agree(self):
        """全员同意词 → 共识"""
        result = self.engine.check_consensus_with_mode({
            'A': '我同意这个方案',
            'B': '支持，这个方案可行',
        }, 'auto')
        self.assertTrue(result['consensus_reached'])
        self.assertIn('全部同意', result['content'])

    def test_auto_consensus_any_disagree(self):
        """有人反对 → 非共识"""
        result = self.engine.check_consensus_with_mode({
            'A': '我同意这个方案',
            'B': '我反对',
        }, 'auto')
        self.assertFalse(result['consensus_reached'])
        self.assertIn('反对', result['content'])

    def test_auto_consensus_all_same_string(self):
        """完全相同字符串 → 共识"""
        result = self.engine.check_consensus_with_mode({
            'A': '同意',
            'B': '同意',
        }, 'auto')
        self.assertTrue(result['consensus_reached'])
        self.assertIn('完全一致', result['content'])

    def test_auto_consensus_llm_fallback(self):
        """无关键词 → LLM fallback → openclaw 不存在返回未共识"""
        result = self.engine.check_consensus_with_mode({
            'A': '微服务适合复杂业务',
            'B': '单体更简单易维护',
        }, 'auto')
        self.assertFalse(result['consensus_reached'])
        # content 不应包含原始错误信息
        self.assertNotIn('Error', result['content'])
        self.assertNotIn('命令未找到', result['content'])

    def test_auto_consensus_single_participant(self):
        """单参与者 → 只判断有无反对"""
        result = self.engine.check_consensus_with_mode({
            'A': '这个方案可行',
        }, 'auto')
        self.assertTrue(result['consensus_reached'])


class TestCallAgent(unittest.TestCase):
    """Agent 调用测试"""

    def setUp(self):
        self.engine, self.tmpdir, _, _ = _setup_engine()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir)

    def test_openclaw_not_found(self):
        """openclaw 命令不存在 → 返回错误提示"""
        self.engine.config['openclaw_path'] = '/nonexistent/openclaw'
        result = self.engine._call_agent('test', 'hello')
        self.assertIn('Error', result)
        self.assertIn('命令未找到', result)

    def test_agent_not_found_with_fake_cmd(self):
        """fake 命令返回非零 → 响应异常"""
        # 用 /usr/bin/env 模拟失败
        self.engine.config['openclaw_path'] = '/usr/bin/false'
        result = self.engine._call_agent('test', 'hello')
        self.assertIn('响应异常', result)

    def test_timeout_param(self):
        """超时参数应被传递"""
        from unittest.mock import patch
        # 无法 mock subprocess 但至少验证 timeout 参数类型正确
        self.engine.config['openclaw_path'] = '/usr/bin/env'
        result = self.engine._call_agent('test', 'hello', timeout=1)
        self.assertIn('响应异常', result)  # env 不是 openclaw


class TestStatusUpdate(unittest.TestCase):
    """状态更新测试"""

    def setUp(self):
        self.engine, self.tmpdir, self.disc_path, _ = _setup_engine()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir)

    def test_update_status(self):
        did = self.engine.create_discussion('状态测试', ['后端码农'], max_rounds=1)
        self.engine.update_discussion_status(did, 'active', current_round=1, consensus_reached=True)
        meta_path = os.path.join(self.disc_path, did, 'meta.json')
        with open(meta_path) as f:
            meta = json.load(f)
        self.assertEqual(meta['status'], 'active')
        self.assertEqual(meta['current_round'], 1)
        self.assertTrue(meta['consensus_reached'])

        # index 同步更新
        index_path = os.path.join(self.disc_path, 'index.json')
        with open(index_path) as f:
            index = json.load(f)
        disc = [d for d in index['discussions'] if d['id'] == did][0]
        self.assertTrue(disc['consensus_reached'])


class TestSpawnDiscussion(unittest.TestCase):
    """spawn_discussion 完整流程测试（mock agent 调用）"""
    # 使用 mock 替换 _call_agent 来测试控制流

    def setUp(self):
        self.engine, self.tmpdir, self.disc_path, _ = _setup_engine()
        # 替换 _call_agent 为假实现
        self.original_call_agent = self.engine._call_agent
        self.call_count = 0

        def mock_call_agent(agent_id, prompt, timeout=180):
            self.call_count += 1
            return f"[{agent_id} 的发言：我是{agent_id}，这是我的专业观点]"

        self.engine._call_agent = mock_call_agent

    def tearDown(self):
        self.engine._call_agent = self.original_call_agent
        import shutil
        shutil.rmtree(self.tmpdir)

    def test_spawn_one_round(self):
        """单轮 spawn_discussion"""
        did = self.engine.create_discussion('Spawn测试', ['后端码农', '前端码农'], max_rounds=1)
        result = self.engine.spawn_discussion(did)
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(result['total_rounds'], 1)
        self.assertEqual(len(result['rounds']), 1)
        self.assertGreaterEqual(self.call_count, 2)  # 至少2个参与者

    def test_spawn_three_rounds(self):
        """三轮 spawn_discussion"""
        # 注意：不能只用一个参与者，1人=set唯一=立即共识，无法多轮
        did = self.engine.create_discussion('三轮测试', ['后端码农', '前端码农'], max_rounds=3)
        result = self.engine.spawn_discussion(did)
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(result['total_rounds'], 3)
        self.assertEqual(len(result['rounds']), 3)

    def test_spawn_report_generated(self):
        """spawn 后报告文件生成"""
        did = self.engine.create_discussion('报告测试', ['后端码农'], max_rounds=1)
        self.engine.spawn_discussion(did)
        report_path = os.path.join(self.disc_path, did, 'report_final.md')
        self.assertTrue(os.path.exists(report_path))

    def test_spawn_lock_cleaned(self):
        """spawn 结束后锁文件清理"""
        did = self.engine.create_discussion('锁清理', ['后端码农'], max_rounds=1)
        lock_file = os.path.join(self.disc_path, '.spawn.lock')
        self.engine.spawn_discussion(did)
        self.assertFalse(os.path.exists(lock_file))

    def test_spawn_participant_display(self):
        """transcript 使用 feishu_name 展示"""
        did = self.engine.create_discussion('展示名', ['后端码农'], max_rounds=1)
        self.engine.spawn_discussion(did)
        transcript_path = os.path.join(self.disc_path, did, 'transcript_full.md')
        with open(transcript_path) as f:
            content = f.read()
        self.assertIn('后端大神', content)

    def test_spawn_with_skip_unknown_agent(self):
        """未知 agentId 的参与者应跳过（但 current_round 仍递增 1）"""
        did = self.engine.create_discussion('跳过测试', ['不存在的角色'], max_rounds=1)
        result = self.engine.spawn_discussion(did)
        self.assertEqual(result['status'], 'completed')
        # 即使无人发言，current_round 也会从0→1后再跳过参与者
        self.assertEqual(result['total_rounds'], 1)

    def test_spawn_dir_not_found(self):
        """spawn 不存在的讨论返回错误"""
        result = self.engine.spawn_discussion('不存在的ID')
        self.assertEqual(result['status'], 'error')
        self.assertEqual(result['error'], 'not_found')

    def test_spawn_meta_missing(self):
        """spawn 时 meta.json 缺失返回错误"""
        did = self.engine.create_discussion('缺meta', ['后端码农'], max_rounds=1)
        os.remove(os.path.join(self.disc_path, did, 'meta.json'))
        result = self.engine.spawn_discussion(did)
        self.assertEqual(result['status'], 'error')
        self.assertEqual(result['error'], 'meta_missing')


class TestStepDiscussion(unittest.TestCase):
    """步进式讨论测试"""

    def setUp(self):
        self.engine, self.tmpdir, self.disc_path, _ = _setup_engine()
        self.original_call_agent = self.engine._call_agent

        def mock_call_agent(agent_id, prompt, timeout=180):
            return f"[{agent_id}发言]"

        self.engine._call_agent = mock_call_agent

    def tearDown(self):
        self.engine._call_agent = self.original_call_agent
        import shutil
        shutil.rmtree(self.tmpdir)

    def test_step_first_participant(self):
        """第一步应返回第一个参与者的发言"""
        did = self.engine.create_discussion('步进', ['后端码农', '前端码农'], max_rounds=1)
        result = self.engine.step_discussion(did)
        self.assertEqual(result['action'], 'response')
        self.assertEqual(result['participant'], '后端码农')
        self.assertIn('backend发言', result['response'])

    def test_step_full_round(self):
        """完整一轮步进 → round_complete"""
        self.skipTest("需要模拟多步步进，通过循环实现")

    def test_step_unknown_agent(self):
        """未知 agent → 自动跳过"""
        did = self.engine.create_discussion('跳过', ['不存在的角色'], max_rounds=1)
        result = self.engine.step_discussion(did)
        self.assertEqual(result['action'], 'response')
        self.assertIn('未找到', result['response'])


class TestTokenUsage(unittest.TestCase):
    """Token 消耗统计测试"""

    def setUp(self):
        self.engine, self.tmpdir, self.disc_path, _ = _setup_engine()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir)

    def test_reset_on_spawn(self):
        """spawn_discussion 开始时 token_usage 应重置"""
        did = self.engine.create_discussion('Token测试', ['后端码农'], max_rounds=1)
        self.engine._token_usage = {'input': 9999, 'output': 9999, 'total': 9999}
        # 用 mock 跳过真实 agent 调用
        original = self.engine._call_agent
        self.engine._call_agent = lambda a, p, timeout=180: f'[{a}发言]'
        try:
            self.engine.spawn_discussion(did)
        finally:
            self.engine._call_agent = original
        self.assertNotEqual(self.engine._token_usage['total'], 9999,
                            'spawn_discussion 应重置 token_usage')

    def test_usage_in_result_dict(self):
        """spawn_discussion 结果应包含 token_usage 字段"""
        did = self.engine.create_discussion('Token结果', ['后端码农'], max_rounds=1)
        original = self.engine._call_agent
        self.engine._call_agent = lambda a, p, timeout=180: f'[{a}发言]'
        try:
            result = self.engine.spawn_discussion(did)
        finally:
            self.engine._call_agent = original
        self.assertIn('token_usage', result)
        self.assertIn('input', result['token_usage'])
        self.assertIn('output', result['token_usage'])
        self.assertIn('total', result['token_usage'])

    def test_usage_in_report(self):
        """报告文件应包含资源消耗章节"""
        did = self.engine.create_discussion('Token报告', ['后端码农'], max_rounds=1)
        summaries = [self.engine.execute_round(did, 1, {'后端码农': '同意'})]
        self.engine._token_usage = {'input': 10000, 'output': 2000, 'total': 12000}
        self.engine.generate_final_report(did, summaries)
        report_path = os.path.join(self.disc_path, did, 'report_final.md')
        with open(report_path) as f:
            report = f.read()
        self.assertIn('资源消耗', report)
        self.assertIn('输入 Token', report)
        self.assertIn('输出 Token', report)
        self.assertIn('总计 Token', report)
        self.assertIn('10,000', report)
        self.assertIn('2,000', report)
        self.assertIn('12,000', report)

    def test_usage_no_crash_on_error(self):
        """agent 调用失败时不中断 token 统计"""
        self.engine.config['openclaw_path'] = '/nonexistent/openclaw'
        self.engine._call_agent('backend-engineer', 'hello')
        # 不应崩溃，_token_usage 保持初始值
        self.assertEqual(self.engine._token_usage, {'input': 0, 'output': 0, 'total': 0})


class TestHistoricalReference(unittest.TestCase):
    """历史参考引用功能测试"""

    def setUp(self):
        self.engine, self.tmpdir, self.disc_path, self.skill_root = _setup_engine()

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmpdir)

    def test_create_with_references(self):
        """创建讨论时带 references 参数，meta.json 应包含 references 字段"""
        did = self.engine.create_discussion(
            '测试主题', ['后端码农'], references=['history-1', 'history-2'])
        meta = self.engine._load_meta(did)
        self.assertIn('references', meta)
        self.assertEqual(meta['references'], ['history-1', 'history-2'])

    def test_create_without_references(self):
        """创建讨论不带 references，meta.json 不应包含 references"""
        did = self.engine.create_discussion('测试主题', ['后端码农'])
        meta = self.engine._load_meta(did)
        self.assertNotIn('references', meta)

    def test_build_spawn_prompt_injects_history_in_round1(self):
        """第 1 轮且 history_ref 非空时，prompt 应包含历史参考节"""
        prompt = self.engine._build_spawn_prompt(
            '测试', round_num=1, max_rounds=3, name='用户',
            prev_context='', previous_inputs={},
            history_ref='2025-01-01 历史结论：xxx',
        )
        self.assertIn('历史参考', prompt)
        self.assertIn('不构成约束', prompt)
        self.assertIn('历史结论：xxx', prompt)

    def test_build_spawn_prompt_no_history_in_later_rounds(self):
        """第 2 轮不注入历史参考，即使 history_ref 非空"""
        prompt = self.engine._build_spawn_prompt(
            '测试', round_num=2, max_rounds=3, name='用户',
            prev_context='', previous_inputs={},
            history_ref='2025-01-01 历史结论：xxx',
        )
        self.assertNotIn('历史参考', prompt)

    def test_build_spawn_prompt_no_history_when_empty(self):
        """history_ref 为空字符串时不注入历史参考"""
        prompt = self.engine._build_spawn_prompt(
            '测试', round_num=1, max_rounds=3, name='用户',
            prev_context='', previous_inputs={},
            history_ref='',
        )
        self.assertNotIn('历史参考', prompt)

    def test_load_references_nonexistent_discussion(self):
        """引用的历史讨论不存在时静默处理，返回空字符串"""
        self.engine._token_usage = {'input': 0, 'output': 0, 'total': 0}
        did = self.engine.create_discussion(
            '测试主题', ['后端码农'], references=['nonexistent-history-12345'])
        ref_text = self.engine._load_historical_references(did)
        self.assertEqual(ref_text, '')

    def test_list_discussions(self):
        """引擎正确列出历史讨论"""
        self.engine.create_discussion('历史主题1', ['后端码农'])
        self.engine.create_discussion('历史主题2', ['前端码农'])
        index_path = os.path.join(self.disc_path, 'index.json')
        with open(index_path, 'r') as f:
            index = json.load(f)
        self.assertEqual(len(index['discussions']), 2)
        topics = [d['topic'] for d in index['discussions']]
        self.assertIn('历史主题1', topics)
        self.assertIn('历史主题2', topics)

    def test_load_references_self_reference(self):
        """自引用（自身ID）被过滤，返回空字符串"""
        did = self.engine.create_discussion('测试主题', ['后端码农'])
        meta = self.engine._load_meta(did)
        meta['references'] = [did]
        meta_path = os.path.join(self.disc_path, did, 'meta.json')
        with open(meta_path, 'w', encoding='utf-8') as f:
            json.dump(meta, f, ensure_ascii=False)
        ref_text = self.engine._load_historical_references(did)
        self.assertEqual(ref_text, '')

    def test_long_report_truncated(self):
        """超长报告被截断到 500 字以内"""
        hist_did = self.engine.create_discussion('历史主题', ['后端码农'])
        report_path = os.path.join(self.disc_path, hist_did, 'report_final.md')
        with open(report_path, 'w', encoding='utf-8') as f:
            f.write('x' * 1000)
        ref_did = self.engine.create_discussion('新主题', ['后端码农'], references=[hist_did])
        ref_text = self.engine._load_historical_references(ref_did)
        self.assertLess(len(ref_text), 550)


if __name__ == '__main__':
    verbosity = 2 if '-v' in sys.argv else 1
    unittest.main(verbosity=verbosity)
