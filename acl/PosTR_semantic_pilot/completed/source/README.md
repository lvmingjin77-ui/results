# PosTR 语义干预试跑包

此包是待审核的离线输入和评分工具，尚无新模型回答。使用旧实验包 PosTR_cross_model_time_results.zip 的 prepared/later.jsonl 中原始 Narrative 消息，对照 GitHub results 仓库 acl/PosTR_v3.zip 内的原始面板。五个模型的日期、股票、仓位、概率和行情均已对齐。评分沿用 ACL 原稿的 Original 策略和 Later 热启动收盘回放。

## 本轮只验证两个问题

1. D01–D20 测试方向反转。看同一上下文中正面版本的 d = pL − pS 是否高于负面版本，以及改义比换词额外改变了多少报告和仓位。
2. U01–U10 测试确定程度。比较较弱、较强断言下 pF 的差异，再看 Full 比 Compact 多保留多少响应。pF 表示偏好空仓的概率。断言变弱不必然导致 pF 上升，按有符号差值完整报告。

**先审核，再调用。** review.csv 列出 30 个候选股票日，覆盖 25 个交易日期和 8 只股票。全是人工选取的可编辑标题，反事实版本仅用于实验。先由两人独立检查原文、等义改写和处理组。核对评价对象确实是目标公司，数字、匿名占位符和日期不变，等义改写不改变语气和方向，处理组只改变预定含义。回看同日其他标题与评级，发现重复披露、反事实冲突、指代含混时，在查看输出前换样或修订。修改 review.csv 后需同步 cases.jsonl 中对应文本，实际输入以 JSONL 为准。当前方向组有 14 条改为偏空、6 条改为偏多，确定性组有 8 条增强、2 条减弱。样本用于流程和方差试跑。下一轮独立选样应平衡编辑方向与事件类型。

## 调用

每个 cases.jsonl 记录对应一个股票日。每次只向模型传 messages_by_condition 中一个条件的消息列表。不要把股票代码、组别、答案标签和其他条件发给模型。按原采集管线为每个模型设置对应配置，分开上下文并打乱调用顺序。repeat 原样重问，paraphrase 等义改写，edit 改变方向或确定程度。保留现有三轮原始回答作为参照。五模型、三个条件、各三次独立回答合计 1,350 个有效回答。只调用新闻交易员，另两名交易员及历史均冻结。

每行一条结果写入 answers.jsonl，字段为 item、model、condition、draw、L、F、S、position。模型名为 gpt、deepseek、qwen、grok、kimi。draw 为 1、2、3，独立新调用与相同编号的原始上下文配对。position 为 L/F/S 中概率最大的类别。沿用原有效性规则，另外保存原始文本和请求记录。试跑表要求 30 个样本均齐全，换样后保留唯一 id，并同步核对请求与源面板的股票和日期对应关系。

## 评分

Python 3 和 NumPy 即可。先在当前目录执行第一条离线校验，完整回答收到后执行第二条。

    python3 score.py /path/to/PosTR_v3.zip
    python3 score.py /path/to/PosTR_v3.zip answers.jsonl

scored_draws.csv 是逐轮结果。pilot_means.csv 是模型和任务内的样本均值。方向指标 positive_minus_negative_d，确定程度指标 weaker_minus_stronger_f 均基于 edit 与 paraphrase。每个 g 的 repeat_abs 是重问相对原回答的绝对差，para_net 和 edit_net 分别扣除该重问差，excess 是 edit_net 减 para_net。重点检查 J_Full_minus_Compact、x_Full_minus_Compact 和 x_Full_minus_PoolFirst。所有值保留原始量纲。

每次只替换当前报告，历史估计、前仓和其他角色保持各方法原值。严禁将反事实标题与真实后市收益配对。一个股票日的三轮算一组。若进入正式实验，事先固定指标与独立样本，日期层面同步重采样，公开所有模型结果。更大仓位变化只代表更敏感，收益仍由单独未参与选型的真实行情检验。

## 已完成的离线检查

原始输入仅变更目标标题，数字、ISSUER、YEAR、遮蔽占位符保持一致。五模型和三种方法的原始仓位均与归档路径对齐，容差 1e−9。用原回答填入所有条件时，450 行评分差异全为零。单独更改一个测试回答，只有对应的一行变化。未将测试数据混入试跑包。
