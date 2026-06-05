# MMD 共识检测机制

## 目录

1. [现状与问题](#一现状与问题)
2. [百分比共识度评分](#二百分比共识度评分)
3. [裁判员 + 教练员主持人体系](#三裁判员--教练员主持人体系)
4. [公式与代码对照](#四公式与代码对照)
5. [共识度与讨论流程集成](#五共识度与讨论流程集成)
6. [三种检测模式](#六三种检测模式)
7. [关键词列表](#七关键词列表)
8. [配置项](#八配置项)
9. [数据流汇总](#九数据流汇总)
10. [测试覆盖](#十测试覆盖)

---

> **本文档定位**: 实现计划。描述的功能尚未在 `mmd_engine.py` 中实现，为下一阶段开发提供设计依据。

---

## 一、现状与问题

### 1.1 当前架构

MMD 现有的共识检测采用**双层检测架构**：先用关键词快速判断，确认不了再调用 LLM 做语义分析。

### 1.2 核心问题

| 问题 | 表现 | 影响 |
|------|------|------|
| **无连续度量** | 只返回离散等级 (full/weak/none)，没有 0-100 分数 | 无法追踪讨论的收敛趋势 |
| **`partial` 等级不可达** | 定义了但没有任何代码路径输出 `partial` | 等级体系与实现脱节 |
| **分数来源单一** | LLM 路才有 1-10 分，关键词路直接返回布尔 | 信号维度少，缺乏可解释性 |
| **主持人轮间被动** | 只拼接上轮摘要传给参与者，没有态势分析和定向引导 | 讨论容易散焦，收敛效率低 |
| **参与者信息不对称** | 参与者不知道群体共识状态，只能凭自己的感觉发言 | 没有外部信号驱动自然收敛 |

---

## 二、百分比共识度评分

### 2.1 设计目标

- **每轮必算**：无论是否达成共识，每轮结束都计算 0-100 分
- **多信号融合**：综合 4 个维度加权计算，而非单一路径
- **可配置权重**：默认权重硬编码，config.json 可覆盖
- **可解释性强**：每个维度独立算分，可以展示给参与者看

### 2.2 与共识检测的关系

**共识度百分比与共识检测是独立的两条线，互不干扰：**

| | 共识检测 (consensus_detection) | 共识度评分 (consensus_score) |
|---|---|---|
| 职责 | 判断讨论能否结束 | 量化讨论的共识深度，供追踪和展示 |
| 输出 | `consensus_reached: bool` | `consensus_score: 0-100` |
| 决策权 | 讨论流程控制 | 参与者参考、报告展示 |
| 计算方式 | 关键词 → LLM 语义分析 | 4 维加权确定性计算 |

**关键原则**：

> `consensus_reached` 由现有逻辑（关键词 → LLM 语义分析）决定。
> 4 维分数是辅助透明度数据，不参与 `consensus_reached` 的判定。

两套数据的冲突场景及其处理方式：

| 场景 | 共识检测判定 | 4 维分数 | 行为 |
|------|------------|---------|------|
| 有人明确反对 (如"不行") | `reached=False` | 可能 ≥60（其他维度拉高） | 以检测判定为准，不结束。参与者看到分数≥60但被反对，继续讨论 |
| LLM 说 FULL 但发言极不均衡 | `reached=True` | 可能 <60 | 以检测判定为准，可结束。分数仅留作报告追踪 |

这样设计的原因是：共识检测是**安全决策**，宁愿保守（不结束）也不要虚假共识。而分数是**信息展示**，两者目标不同，不应相互覆盖。

> **关于 partial 等级**: partial (31-59) 表示"部分一致但存在分歧"，介于 weak 和 none 之间。由于其不参与 `consensus_reached` 的判定（只有 ≥60 才算可结束）、当前也无 LLM prompt 路径输出，partial 将在评分体系中**保留定义但不作为判定输出**。在报告和展示中用分数透明展示即可。

### 2.3 四维评分模型

| 维度 | 默认权重 | 计算方式 |
|------|----------|----------|
| **主题重叠 (topic_overlap)** | 30% | 各方 2-gram 集合的 Jaccard 相似度均值。单人参与 = 满分 |
| **情感倾向 (sentiment)** | 30% | 有人反对→0 分；全员同意→满分；混合→同意人数占比×满分 |
| **参与均衡 (engagement)** | 20% | 发言长度变异系数 CV：带容差的线性映射。单人 = 满分 |
| **发言衰竭 (exhaustion)** | 20% | 复用 `_check_content_exhaustion` 检测逻辑。未衰竭→满分；衰竭→0 |

> 单人场景说明：评分引擎对所有维度都返回满分（100 分），但这**不影响** `consensus_reached` 的决定。单参与者讨论没有共识判定的意义，`consensus_reached` 由现有共识检测逻辑决定，而检测逻辑会正确处理单参与者（见 `check_consensus` 实现：单参与者且无反对词时可能判定有共识）。分数展示的价值在于——即使用户自己讨论一个问题，也能看到"聚焦程度"等维度数据。

### 2.4 评分算法详解

#### 主题重叠 (Topic Overlap)

```
输入: 每位参与者的发言文本
步骤:
  1. 从每段文本提取 2-gram（连续两字）
  2. 过滤停用词和非中文字符
  3. 计算每对参与者的 Jaccard 相似度: J(A,B) = |A∩B| / |A∪B|
  4. 2 人以上: 取所有配对 Jaccard 的均值
  5. 单人: 直接 1.0
输出: Jaccard × 权重满分 (30 分封顶)
```

#### 情感倾向 (Sentiment)

```
输入: 每位参与者的发言文本
步骤:
  1. 检测每位发言的同意词/反对词
  2. 至少一人有反对词 → 该项 0 分
  3. 全员有同意词 → 权重满分
  4. 混合情况 → (同意人数 / 总人数) × 权重满分
输出: 0 ~ 权重满分 (30 分封顶)
```

#### 参与均衡 (Engagement)

```
输入: 每位参与者的发言长度 (字符数)
步骤:
  1. 计算均值 mean 和标准差 std
  2. 变异系数 CV = std / mean
  3. CV ≤ 0.3 不减分（2 人讨论正常差异容忍）
  4. CV > 0.3 按以下公式扣减:
     得分 = weight_max × max(0, 1 - (CV - 0.3) / 1.2)
     ↑ CV 到 1.5 时归零
  5. 单人 → 满分
输出: 0 ~ 权重满分 (20 分封顶)
```

示例：
- 双方发言 [200, 180]: mean=190, std=14, CV=0.07 → 不减分 → 20/20
- 双方发言 [200, 50]: mean=125, std=106, CV=0.85 → 得分 = 20 × max(0, 1-(0.85-0.3)/1.2) ≈ 20 × 0.54 ≈ 10.8/20
- 极端 [500, 20]: mean=260, std=339, CV=1.3 → 得分 ≈ 20 × 0.17 ≈ 3.3/20

#### 发言衰竭 (Exhaustion)

```
输入: 每位参与者的发言文本 + 上轮摘要
步骤:
  1. 触发条件（任一即可）:
     - 出现衰竭信号词（最后说一句/没新的了/同意以上/不再补充 等）
     - 内容量萎缩到上轮的 30% 以下
     - 全部发言很短且只有同意词
  2. 衰竭触发 → 0 分
  3. 未衰竭 → 满分
输出: 0 或 权重满分 (20 分封顶)
```

> 注意：当发言衰竭触发时，该项得 0 分将拉低总分，所以**不太可能**同时满足"衰竭 0 分"和"总分 ≥60 激活教练员"两个条件；即便巧合满足，教练员输出的 `exhaustion_confirm` 也只是"确认是否有新观点"，而非"确认结束"。

### 2.5 总分计算

```python
consensus_score = topic_overlap_score + sentiment_score + engagement_score + exhaustion_score
# 理论上满分 = 30 + 30 + 20 + 20 = 100
```

### 2.6 分歧焦点 (Focal Divergence)

在计算主题重叠时额外提取：对比各参与者的 2-gram，找出各自独有（不在其他人集合中）的 bigram。

```
提取流程:
  1. 获取每人的 2-gram 集合（已过滤停用词和非中文）
  2. 对每人: 计算独有 bigram = 自己的集合 - 其他人的集合并集
  3. 对每人的独有 bigram 再过滤一次停用词，去除 "觉得"、"认为"、"但是" 等通用噪音
  4. 取最长的 3 个独有 bigram 作为该参与者的倾向标识
  5. 格式化输出
```

```
示例:
  - 后端码农独有: "MySQL"、"事务性"、"数据分"
  - 前端码农独有: "GraphQL"、"API网"
  → 分歧焦点: "数据库选型 (MySQL vs GraphQL) 存在不同倾向"
```

---

## 三、裁判员 + 教练员主持人体系

### 3.1 设计理念

将主持人的角色拆分为两层，各司其职：

```
裁判员 (Referee)               教练员 (Coach)
  ├─ 确定性代码，不经过 LLM       ├─ 条件触发，只在有明确模式时介入
  ├─ 输出结构化数据，0 偏置        ├─ 只读裁判员数据，不读原始发言
  ├─ 每轮必算                     ├─ 受格式约束输出 JSON
  └─ 数据透明，参与者可验证        └─ 建议标注「⚠️ 仅供参考」
```

### 3.2 裁判员：每轮必算

**职责**: 共识度评分 + 态势数据 + 分歧焦点提取

**输出结构**（注入参与者 prompt）：

```
上一轮共识度：62/100
- 话题聚焦：████████░░ 80%
- 观点倾向：██░░░░░░░░ 17%   ← 低分维度高亮
- 参与平衡：████████░░ 75%
- 发言饱和度：████████░░ 70%
分歧焦点：数据库选型（MySQL vs PostgreSQL）
```

**设计原则**:
- 纯确定性计算，不调用 LLM
- 数据客观可验证，不存在偏置
- 低分维度自动高亮，帮助参与者快速定位问题
- 分歧焦点基于 2-gram 差异提取（二次停用词过滤降噪）

### 3.3 教练员：条件触发

**职责**: 基于裁判员数据，提供可选的方向性引导

**激活条件**（至少满足一项）：

| 裁判员数据模式 | 引导类型 | 说明 | 分数阈值说明 |
|---------------|----------|------|-------------|
| 主题重叠 ≥60% + 情感倾向 <50% | `focus_disagreement` | 聚焦分歧：大多数维度已趋同，分歧集中在一个点上 | 仅以此为激活阈值，与 consensus_reached (≥60) 无关 |
| 总分 ≥ 80 | `nearing_consensus` | 确认收束：接近共识，询问是否还有未表达的观点 | 严格高于结束阈值 (≥60)，仅用于活跃气氛 |
| 发言衰竭 <30% + 总分 ≥ 60 | `exhaustion_confirm` | 确认收尾：发言已衰竭，确认是否可结束 | 与 consensus_reached 的阈值一致但语义不同——教练员仅确认，不决策 |

**阈值独立性**：教练员的激活阈值仅决定「是否介入引导」，不影响 `consensus_reached` 判定。两者解耦：

```
共识检测阈值 60 → 判定讨论是否结束（绝对线）
教练员阈值 80 → 判定是否在接近结束时需要"活跃气氛"（非绝对线）
```

**未激活场景**:
- 主题重叠低（大家各说各话）→ 不激活，避免 LLM 猜测应该聚焦什么
- 各维度均匀中低分 → 不激活，讨论仍在早期，无需引导

**安全约束**:
1. 教练员的 prompt **只传入结构化分数数据**，不传参与者原始发言。防止教练员对讨论内容形成自己的观点偏好
2. 教练员 **禁止输出「可结束」的判断**。结束只由共识检测逻辑决定
3. 教练输出必须为 **严格 JSON 格式**，解析失败 → 安全返回 `active: False`
4. 注入参与者 prompt 时标注 **「⚠️ 仅供参考」**

**教练员 prompt 结构**:

```
你是讨论主持人，请根据以下态势数据生成本轮引导建议。

## 共识态势
共识度：62/100
- 主题重叠：80%
- 情感倾向：17%
- 参与均衡度：75%
- 发言饱和度：70%
分歧焦点：数据库选型（MySQL vs PostgreSQL）

## 约束
请回复严格的 JSON 格式（不要额外解释）：
{
  "active": true,
  "type": "focused_disagreement" | "nearing_consensus" | "exhaustion_confirm",
  "focus_area": "本轮最需要聚焦的具体问题（50字内）",
  "reasoning": "基于以上态势数据，为什么需要聚焦这个领域（50字内）",
  "confidence": "high" | "medium"
}

禁止出现：表达你自己的观点偏好、评判哪方观点更好、建议提前结束。
```

### 3.4 注入参与者 prompt

教练员输出解析后，通过 `_build_spawn_prompt()` 注入到下一轮的参与者 prompt 中：

```
## 当前讨论态势
上一轮共识度：62/100
- 话题聚焦：████████░░ 80%
- 观点倾向：██░░░░░░░░ 17%
- 参与平衡：████████░░ 75%
- 发言饱和度：████████░░ 70%
分歧焦点：数据库选型（MySQL vs PostgreSQL）

## 主持人视角（供参考）
从整体来看，当前讨论在架构层面已较为一致，
主要在数据库选型上存在不同看法。
建议本轮可就此交换更具体的理由。
⚠️ 以上建议仅供参考，请根据自身专业判断发言。
```

**对 fast 模式的说明**: `fast` 模式下教练员不激活，但裁判员数据（态势 + 分歧焦点）**仍然展示**给参与者，因为展示结构化数据不消耗额外的 LLM token。

---

## 四、公式与代码对照

### 主题重叠 (Topic Overlap)

```python
def _calc_topic_overlap(self, texts: list[str]) -> float:
    """返回 0.0~1.0 的 Jaccard 均值"""
    if len(texts) <= 1:
        return 1.0
    grams_list = []
    for t in texts:
        chars = list(t)
        g = set()
        for i in range(len(chars) - 1):
            bg = chars[i] + chars[i + 1]
            if bg not in self.STOP_WORDS and any('一' <= c <= '鿿' for c in bg):
                g.add(bg)
        grams_list.append(g)
    scores = []
    for i in range(len(grams_list)):
        for j in range(i + 1, len(grams_list)):
            union = grams_list[i] | grams_list[j]
            inter = grams_list[i] & grams_list[j]
            scores.append(len(inter) / len(union) if union else 0)
    return sum(scores) / len(scores)  # mean pairwise Jaccard
```

### 情感倾向 (Sentiment)

```python
def _calc_sentiment(self, texts: list[str]) -> float:
    """返回 0.0~1.0 的情感一致度"""
    if len(texts) <= 1:
        return 1.0
    # 任何人反对 → 0
    if any(self._has_disagreement_keywords(t) for t in texts):
        return 0.0
    agree_count = sum(1 for t in texts if self._has_agreement_keywords(t))
    return agree_count / len(texts)
```

### 参与均衡 (Engagement)

```python
def _calc_engagement(self, texts: list[str]) -> float:
    """返回 0.0~1.0 的参与均衡度"""
    if len(texts) <= 1:
        return 1.0
    lengths = [len(t) for t in texts]
    mean = sum(lengths) / len(lengths)
    if mean == 0:
        return 1.0
    variance = sum((l - mean) ** 2 for l in lengths) / len(lengths)
    cv = (variance ** 0.5) / mean
    # CV ≤ 0.3 不减分，> 0.3 线性扣减，CV 到 1.5 时归零
    return max(0.0, 1.0 - (cv - 0.3) / 1.2)
```

### 分歧焦点 (Focal Divergence)

```python
def _extract_focal_divergence(self, texts: list[str]) -> str:
    """提取分歧焦点：各方独有的 2-gram（二次过滤停用词后的前 3 个）"""
    if len(texts) < 2:
        return ''
    extra_stop = {'觉得', '认为', '看来', '不过', '而且', '还有', '另外',
                  '比如', '或者', '然后', '虽然', '但是', '既然', '关于',
                  '第一', '第二', '没有', '这个', '这些', '可以', '应该'}
    grams_list = []
    for t in texts:
        chars = list(t)
        g = set()
        for i in range(len(chars) - 1):
            bg = chars[i] + chars[i + 1]
            if bg not in self.STOP_WORDS and bg not in extra_stop \
               and any('一' <= c <= '鿿' for c in bg):
                g.add(bg)
        grams_list.append(g)
    # 对每人找独有 bigram
    diffs = []
    for i, g in enumerate(grams_list):
        others = set()
        for j in range(len(grams_list)):
            if i != j:
                others |= grams_list[j]
        unique = sorted(g - others, key=len, reverse=True)[:3]
        if unique:
            diffs.append(f"参与者{i+1}：「{'、'.join(unique)}」")
    return '；'.join(diffs) if diffs else ''
```

### 总分

```python
def _compute_consensus_score(self, participant_inputs: dict) -> dict:
    """计算 0-100 共识度分数"""
    texts = list(participant_inputs.values())
    w = self._get_consensus_weights()

    topic_pct = self._calc_topic_overlap(texts)
    sent_pct  = self._calc_sentiment(texts)
    engag_pct = self._calc_engagement(texts)

    # exhaustion: 二分（需上轮摘要，另传入）
    exhaust_pct = 0.0 if self._check_content_exhaustion(...) else 1.0

    score = (
        topic_pct * w['topic_overlap'] +
        sent_pct  * w['sentiment'] +
        engag_pct * w['engagement'] +
        exhaust_pct * w['exhaustion']
    ) * 100

    return {
        'score': round(score),
        'components': {
            'topic_overlap': {'pct': round(topic_pct, 3), 'score': round(topic_pct * w['topic_overlap'] * 100), 'max': round(w['topic_overlap'] * 100)},
            'sentiment':     {'pct': round(sent_pct, 3), 'score': round(sent_pct * w['sentiment'] * 100), 'max': round(w['sentiment'] * 100)},
            'engagement':    {'pct': round(engag_pct, 3), 'score': round(engag_pct * w['engagement'] * 100), 'max': round(w['engagement'] * 100)},
            'exhaustion':    {'pct': round(exhaust_pct, 3), 'score': round(exhaust_pct * w['exhaustion'] * 100), 'max': round(w['exhaustion'] * 100)},
        },
        'focal_divergence': self._extract_focal_divergence(texts),
    }
```

---

## 五、共识度与讨论流程集成

### 5.1 每轮结束流程

```
收到本轮所有参与者发言
         │
         ▼
执行轮次 (execute_round)
  └─ 写入完整记录
  └─ 生成摘要
         │
         ▼
共识检测 (check_consensus_with_mode)
  └─ 关键词 → LLM 语义分析
  └─ 追加: consensus_score + components + focal_divergence
         │
         ▼
裁判员评分 (_compute_consensus_score)     ← 在 _execute_spawn_loop 中调用
  └─ topic_overlap + sentiment + engagement + exhaustion
  └─ 产出: 0-100 score + 四维拆解 + focal_divergence
         │
         ├─ 注入 consensus_result dict
         ├─ 存入 round_summary
         │
         ▼
（如 consensus_reached=False）
  └─ 教练员条件触发 (_generate_coach_guidance)
       └─ _should_activate_coach → 判断是否激活
       └─ 激活 → _build_coach_prompt → _call_agent → _parse_coach_response
       └─ 未激活 → 跳过
         │
         ▼
构建下一轮 prompt (_build_spawn_prompt)
  └─ 已有: 主题 + 轮次 + 上轮摘要
  └─ 新增: 当前讨论态势（裁判员数据）
  └─ 新增: 主持人视角（教练员建议，仅激活时）
         │
         ▼
下一轮开始
```

> **说明**: `_compute_consensus_score()` 在 `_execute_spawn_loop()` 中调用（在 `check_consensus_with_mode` 之后），不是在 `execute_round()` 内部。评分的产出通过 `consensus_result` dict 传播，再存入 `round_summary`。

### 5.2 共识度收敛曲线

最终报告 (`report_final.md`) 新增「共识度变化」章节：

```
## 共识度变化

| 轮次 | 共识度 | 话题聚焦 | 观点倾向 | 参与平衡 | 发言饱和度 |
|------|--------|----------|----------|----------|------------|
| 1    | 35/100 | 40%      | 10%      | 85%      | 90%        |
| 2    | 62/100 | 80%      | 30%      | 75%      | 70%        |
| 3    | 88/100 | 90%      | 85%      | 80%      | 90%        |

趋势：↗ (从 35 到 88，显著收敛)
```

---

## 六、三种检测模式

| 模式 | 配置值 | 裁判员评分 | 教练员引导 | LLM 调用 | 适用场景 |
|------|--------|-----------|-----------|----------|---------|
| 快速检测 | `fast` | ✅ 必算（展示数据） | ❌ 不激活 | 无 | 日常讨论，极端省 token |
| 智能检测 | `auto` | ✅ 必算（展示数据） | ✅ 条件激活 | 关键词不确定时 | **默认推荐** |
| 深度检测 | `llm` | ✅ 必算（展示数据） | ✅ 条件激活 | 每轮都调 | 重要决策 |

裁判员评分在所有模式下都执行，确保每轮都有共识度数据展示。教练员只在 `auto` 和 `llm` 模式下激活。

---

## 七、关键词列表

### 7.1 反对词（一票否决）

```
反对, 拒绝, 不适合, 不建议, 不好, 不倾向, 不行, 不可
```

出现任意一个此轮情感倾向维度得 0 分，同时 `consensus_reached = False`。

### 7.2 同意词

```
同意, 支持, 好, 可以, 没问题, 赞成, 可行, 认同, 合理, 不错
```

用于情感倾向维度的分数计算（反对优先）。

### 7.3 发言衰竭信号词

```
最后说一句, 没新的了, 同意以上, 没更多, 没什么可说的,
说完了, 总结一下, 没有补充, 同意前面, 同意楼上,
同意以上观点, 不再补充
```

### 7.4 停用词（主题词检测 + 分歧焦点提取时过滤）

基础停用词：
```
这个, 那个, 一个, 什么, 怎么, 因为, 所以, 但是,
可以, 需要, 没有, 不是, 就是, 如果, 比较, 已经,
他们, 我们, 你们, 大家, 自己, 可能, 应该, 是否,
目前, 现在, 这样, 那样, 方面, 情况, 问题, 方案
```

分歧焦点额外过滤（通用语气/衔接词）：
```
觉得, 认为, 看来, 不过, 而且, 还有, 另外, 比如,
或者, 然后, 虽然, 但是, 既然, 关于, 第一, 第二,
没有, 这个, 这些, 可以, 应该
```

---

## 八、配置项

### 8.1 config.json 新增

```json
"consensus_weights": {
  "value": {
    "topic_overlap": 0.30,
    "sentiment": 0.30,
    "engagement": 0.20,
    "exhaustion": 0.20
  },
  "description": "共识度各维度权重，总和应≈1.0",
  "type": "object"
}
```

### 8.2 现有配置项

```json
"consensus_threshold": {
  "value": "majority",
  "description": "共识达成条件",
  "options": ["all", "majority"]
},
"consensus_detection": {
  "value": "auto", 
  "description": "共识检测模式（fast快速检测省token/llm深度检测更准确/auto智能判断）",
  "options": ["fast", "llm", "auto"]
}
```

---

## 九、数据流汇总

```
participant_inputs
       │
       ▼
_execute_spawn_loop()  (主循环)
  │
  ├─ 1. execute_round(discussion_id, round, inputs)
  │     └─ _generate_summary()
  │          └─ check_consensus_with_mode()
  │               └─ 已有: consensus_reached + level + content
  │
  ├─ 2. _compute_consensus_score(inputs)   ← 确定性评分引擎
  │     └─ topic_overlap: Jaccard 均值
  │     └─ sentiment: 同意/反对词分析
  │     └─ engagement: 长度变异系数 (CV 容差 0.3)
  │     └─ exhaustion: 发言衰竭检测
  │     └─ focal_divergence: 独有 2-gram 提取（二次停用词过滤）
  │     └─ return: {score, components, focal_divergence}
  │
  ├─ 3. consensus_result['consensus_score'] = score_data['score']
  │     consensus_result['components'] = score_data['components']
  │     consensus_result['focal_divergence'] = score_data['focal_divergence']
  │     round_summaries[-1]['consensus_score'] = score_data['score']
  │
  ├─ 4. if not consensus_reached:
  │       coach = _generate_coach_guidance(score_data, inputs)
  │       └─ _should_activate_coach(score_data)
  │       └─ [激活] _build_coach_prompt(score_data)
  │       └─ [激活] _call_agent(moderator, prompt)
  │       └─ [激活] _parse_coach_response(raw)
  │       └─ [未激活] return {'active': False}
  │
  ├─ 5. _build_spawn_prompt(next_round,
  │             consensus_score_data=score_data,
  │             coach_guidance=coach)
  │     └─ 已有: topic + round + prev_context + history_ref
  │     └─ 新增: 当前讨论态势（裁判员数据）
  │     └─ 新增: 主持人视角（教练员建议，条件注入）
  │
  └─ 6. participant receives enriched prompt → next round
```

---

## 十、测试覆盖

| # | 测试场景 | 说明 |
|---|----------|------|
| 1 | `test_consensus_score_full_agreement` | 双方完全一致 → score 100 |
| 2 | `test_consensus_score_disagreement` | 存在反对 → sentiment 维度 0 分 |
| 3 | `test_consensus_score_single_participant` | 单人 → 各维度满分（score 100），但不影响 consensus_reached |
| 4 | `test_consensus_score_mixed` | 混合情况 → 中间值 |
| 5 | `test_consensus_score_weight_config` | config 权重覆盖生效 |
| 6 | `test_consensus_score_engagement_balanced` | 双方长度相近 → 不减分 (CV≤0.3) → 20/20 |
| 7 | `test_consensus_score_engagement_imbalanced` | 一方长篇/一方短 → 扣分 (CV>0.3) → 约 10/20 |
| 8 | `test_consensus_score_exhaustion` | 发言衰竭 → exhaustion 维度 0 |
| 9 | `test_consensus_score_focal_divergence` | 分歧焦点提取（含噪音过滤验证） |
| 10 | `test_consensus_score_independent_from_detection` | 分数与 consensus_reached 互不干扰 |
| 11 | `test_consensus_score_high_score_with_disagreement` | 有人反对但其他维度拉高总分 → 共识检测仍判不结束 |
| 12 | `test_coach_activation_focus` | 主题重叠高 + 情感倾向低 → 激活聚焦分歧 |
| 13 | `test_coach_activation_nearing` | 总分≥80 → 激活确认收束 |
| 14 | `test_coach_activation_exhaustion` | 衰竭触发 + 总分≥60 → 激活确认收尾 |
| 15 | `test_coach_no_activation_scattered` | 主题重叠低 → 不激活 |
| 16 | `test_coach_json_parse_failure` | JSON 解析失败 → active: False 安全返回 |
| 17 | `test_fast_mode_shows_referee_data` | fast 模式展示裁判员数据但不激活教练 |
| 18 | `test_auto_consensus_all_agree` | 原有关键词共识测试（不变） |
| 19 | `test_auto_consensus_any_disagree` | 原有关键词不共识测试（不变） |
| 20 | `test_auto_consensus_llm_fallback` | 原有 LLM fallback 测试（不变） |
| 21 | `test_fast_consensus_all_same` | 原有 fast 模式测试（不变） |
