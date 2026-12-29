# PosTR · ACL 原稿语义干预 pilot

[实验结果与局限](RESULTS.md) · [30 组定稿样本](review.csv) · [按模型汇总](pilot_means.csv) · [逐轮评分](scored_draws.csv) · [两种对照](control_means.csv)

仅在 Later 热启动的收盘回放中替换当前日 Narrative（News Trader）。原始报告来自同仓库 acl/PosTR_v3.zip **内的 PosTR_formal 面板**。评分使用最初提供的 score.py，Git blob 为 99b0fddeca763c8b7168f2022f1a4dc75e1278af；不调用 v2/v3 策略。另两位交易员、行情、估计历史和前仓均固定在各自方法的原始值。不同样本互不传播干预。反事实只用于测量响应，不估计其盈亏。

## 数据与审阅

- source/ 中的 README.md、review.csv、cases.jsonl 是收到的初稿，initial_a/b.json 是两次初审意见，review_a/b.json 是定稿审阅意见。两名独立 AI 审阅者检查，主控复核；不是两名人类标注员。审阅仅依据文本和可见评级，未根据干预结果挑选样本。
- 保留原编号，替换 6 个股票日，均来自 Later 同一只股票的真实历史输入，保持干预符号。D06 与 D07 原文分别重复评级下调和最佳芯片股观点；D10 与同日评级上调冲突；D13 与 D14 在其他标题中重复上调指引或增长目标；D18 重复营收超预期。D14 取同一事件较早、没有重复披露的交易日。其他改写见 prepare.py 的 ALIGN。样本中只有原始新闻来自冻结档案，另两版标题是实验文本。
- 最终 review.csv 给出新标题和逐条终审意见。D07 高估版的让步搭配略生硬；D09 不推荐买入不等同于卖出；D18 其他标题重复股息背景但未重复目标建议。以上样本全部计入。
- source/later_subset.jsonl 为复核原 30 组和新 6 组所需的历史 Narrative 请求。cases.jsonl 才是定稿输入。prepare.py 验证原请求、时间、数字与占位符，检查单个标题以外的内容不变。frozen.json 记录调用前锁定的输入和协议哈希。
- 模型按 config/ 固定各自历史部署和参数。Repeat 的模型请求哈希与原始请求一致；Paraphrase 与 Edit 只改变该标题。模型仅收到 requests.jsonl 内的 spec，不接触外层实验编号、股票代码、条件名、标签、其他组回答或后市信息。

## 请求、回答和评分

- originals.jsonl：从历史日志提取的 450 条原始回答，逐一核对三态概率、硬目标、服务版本及模型请求哈希。原始轮次 0–2 在本包中统一记为 1–3。
- requests.jsonl：450 种唯一请求，每种独立调用三轮。schedule.jsonl：按固定随机数种子打乱的 1,350 个任务；每个模型内按打乱的队列并发执行。raw.jsonl：实际调用的逐次尝试，包含重试、原始返回文本 text、服务、完成状态、时间、耗时等。按 sha 查请求，按 item/model/condition/draw 关联任务，attempt 为尝试序号。响应 ID 以 SHA-256 保存，凭证和 HTTP 请求头不入档。
- answers.jsonl：每格首个合规回答，分布在 [0,1]、总和容差 1e−6，仓位取模型选择的最大值（含并列），证据非空，严格五键、无重复键，完成状态 stop。不同服务返回 ID 不代表不同概率向量，audit.json 列出三轮概率完全相同的组数。
- scored_draws.csv 和 pilot_means.csv 为提供的脚本原样输出。stock_day_means.csv 将同一模型同一股票日三轮取均值。signed_effects.csv 中正负和持平按三轮均值统计，绝对值不超过 1e−12 视为持平，仅用于统计计数。
- control_means.csv：对每个量 g，repeat_abs、para_abs、edit_abs 为相对 Original 的绝对变化。para_net 和 edit_net 各扣除 repeat_abs；excess 是 edit_abs − para_abs，重问项在相减时抵消，须与 edit_net 一起看。方法间差是两个 excess 的差，非原始仓位差。
- condition_values.csv：四个条件的 1,800 行原始概率、净方向、相消量与仓位，便于逐项核查配对差。
- date_intervals.csv：补充描述区间。先按同一股票日平均三轮，跨模型时再等权；每个任务内按交易日期同步有放回抽样 10,000 次，携带同日所有股票、模型和方法，取股票日均值的 2.5% 和 97.5% 分位。小样本、人工选题、相邻日期依赖、模型共用样本和多指标选择均限制外推。此表不用于筛样。

## 离线复核

在本目录下，令 ARCHIVE 指向同仓库 acl/PosTR_v3.zip（Git blob 43af06ecf3254213bdf212ebdf5b8faa3a3d92b7）。Python 3.12、NumPy 2.5.5。以下命令不调用模型；先校验交付文件，再复算。

```bash
sha256sum -c SHA256SUMS
python -B prepare.py
python -B protocol.py "$ARCHIVE"
python -B score.py "$ARCHIVE"
python -B export.py "$ARCHIVE"
python -B score.py "$ARCHIVE" answers.jsonl
python -B conditions.py "$ARCHIVE"
python -B analyze.py
```

## 采集入口

已完整归档，无需重新请求。collect.py 需要 openai 3.61.0、azure-identity 1.27.0，使用已获授权的 Azure 凭证，AZURE_OPENAI_ENDPOINT 与 AZURE_OPENAI_SCOPE 由调用方环境提供，API 版本默认 2025-04-01-preview。只向与历史配置兼容的已授权网关发送请求。准备好 frozen.json 的独立新运行目录可运行 python -B collect.py，随后运行上述导出及评分。已有 raw.jsonl 时仅补缺，完整运行会直接退出。收集按模型限制并发与速率；格式失败最多 6 次，连续 6 次均为空白长度截断才允许再试 3 次。网络故障独立退避。
