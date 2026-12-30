# PosTR 上游小样本试验包

先读 [给代码同学的任务说明](给代码同学的Prompt.md)。包中是试验输入和离线评分代码，没有 API 客户端、密钥、未来标签、模型试跑回答或既有完整行情档案。

## 运行方式

在本目录使用装有 NumPy 的 Python。上游主评分只需 PosTR_v3.zip，原指标复核另外需要 PosTR_v2.zip。用全新目录保存输出。不要用 Python 的 -O 选项关闭断言。

```sh
python -B selfcheck.py /path/to/results/acl
```

这一步仅用临时模拟回答检查等输入、单个角色替换、并列秩、常数日和抵消公式，并报告同日期旧版参考，不发起模型调用。requests.jsonl、manifest.csv、schedule.csv 已生成。若要由源文件重建，单独复制包后运行以下命令并核对哈希。

```sh
python -B build.py /path/to/PosTR_cross_model_time_results.zip
```

### 采集

- requests.jsonl 中有 576 种请求。只把记录中的 spec 交给原有授权部署，沿用原模型别名映射和 settings.json。顶层 sha256 是对 spec 以 Python json.dumps(sort_keys=True, ensure_ascii=False, separators=(',', ':')) 序列化后计算的 SHA-256。不要改变任一组的模型、消息或采样设置。请勿将含密钥的请求头、凭据或账户日志打包。
- 按 schedule.csv 指定的 request_id、draw 次序运行。前 24 条 smoke=1，覆盖首日两股、三角色、两臂和各两轮。重复请求保持独立，关闭答案缓存，断点续跑按槽位去重。若 provider 的实际模型版本与原部署不一致，应停止并说明。
- 每次响应交给 traders_next.validate(text, spec['messages'])。保留首个有效回答。记录 accepted.jsonl 每行四个必填键 request_id、draw（整数 1 或 2）、sha256（原请求散列）、text（原始完整回复字符串）。可以另附实际服务版本和尝试编号。attempts.jsonl 记录有效及无效的全部尝试与用量。
- 伪代码如下，client_call 由项目的现有客户端提供。先完成前 24 个槽位的检查，再继续剩余槽位，首批不重复请求。

```python
req = {r["request_id"]: r for r in requests}
for slot in schedule:
    r = req[slot["request_id"]]
    draw = int(slot["draw"])
    # Dispatch r["spec"] only. Skip successfully archived slots.
    text = client_call(r["spec"])
    validate(text, r["spec"]["messages"])
    save_accepted(dict(request_id=r["request_id"], draw=draw, sha256=r["sha256"], text=text))
```

### 评分

请在解压后的新目录运行，将已有回答路径传给两个脚本，无须覆盖旧目录。主评分只用原报告、同日配对和真实下一收盘区间的收益。保留原来约定的 Market 残差评分便于对照，原结果完整交回。调整原因是避免把旧模型系数的迁移问题误判为上游问题。如果已经看过试点结果，应把新增指标标为探索性。

    python -B score.py /path/to/results/acl /path/to/accepted.jsonl pilot_upstream
    python -B reference_score.py /path/to/results/acl /path/to/accepted.jsonl pilot_reference

主脚本复用 reference_score.py 中的输入校验、文件读取与 d、f 变换，不调用其 Market、仓位或交易评估函数。原脚本的 gain 为 Full−Public 净方向与 Market 标准化误差的截面协方差，量纲不同。新版没有旧窗口拟合的系数，也不走 tanh。

### 表格读法

- blind_subset.csv 已按任务说明确定 40 个角色与股票日的组合，含两臂各两轮共 160 份回答的证据、输入和核验空栏。blind_audit.csv 含全部 1,152 份，均不含后市标签。先核对再看成绩。manifest.csv 的事件标签来自原始包的变化，新入包不等于首次披露。
- 01_repro.csv 取同股同日同角色两次独立请求。每轮取 z=(d,f)Full−(d,f)Public，d=pL−pS，f=pF。change_cross_df 是两轮 z 跨日增量的内积均值，两个坐标单列，level 是未差分内积。独立重问假设下，内积反映是否有可重复的变化。有限样本可以为负，正值也可能包含输入形式和上下文变化。events.csv 按材料更新或冲突分层。新闻新增与整包不变为两个分别统计的标记，没有新增标题时也可能有其他变化，两组统计不能相加。by_event.csv 为逐项记录。
- 02_noise.csv 按原返回的 position 统计 flat_rate，pF 为 Flat 概率均值。repeat_flip 按评分日看两轮目标是否不同。概率总变差 TV 是 L1 距离的一半。比较跨日四种重问配对的 TV 均值与前后两日各自重问 TV 的均值。extra_tv 是前者减后者。这四种组合不是四份独立数据。
- 03_rank_gaps.csv 以次日实际收盘收益为排序参照，每天对八股算 Spearman 相关。每轮分别算 Full 与对照，再在同日同轮取差。mean 按有效配对先平均轮次再平均交易日。正值偏向 Full。draw1、draw2、有效配对数、逐日与逐股剔除的最低值也给出。increment_rankic 是 dFull−d对照 本身与收益的秩相关，不等于两个 RankIC 之差。团队使用三个角色 d 的均值。drop 表示仅将指定角色改用同一轮 Public，检验该角色对简单团队读出的边际影响。这不是 PosTR 的聚合归因。
- 04_ranks.csv 的 rankic 是各组自身的平均日秩相关，delta_rankic 是前后两个日期净方向之差的秩相关，ic 是 Pearson 相关。近似相等的值先保留 12 位小数，并列取平均秩。常数日没有定义，记 nan 并报告覆盖。方向命中率排除净方向或已实现收益为零的股票，direction_n 为每日每轮平均覆盖数。gross_spread_bp 用当日 d 去截面均值后除以绝对值之和，若全相同就不持仓。仅表示单位总敞口、不扣费的平均日毛收益，不能作为交易业绩。team_J1_abs_y 行以配对平均 J 对当日信号后一个区间的绝对收益做截面相关，其他不适用字段留 nan。daily.csv、daily_gaps.csv 可检查日期集中度。
- 05_J.csv 比较一日 J 的跨日四种配对与两日各自同日重问，抵消率逐配对判断后平均，零移动记为不达一半。fixed_matched 要求每一角色前后两日的四份报告目标相同，且团队内有分歧。样本为零时不出该行。J_detail.csv 保留配对记录。归因仅基于相同股票日的比较。
- 预测目标是对哪个仓位的条件期望净收益最高的主观概率。没有把单次实际收益强行分箱计算 Brier 或校准度。无参数读数亦不能消除十个日期的估计误差。两个窗口特意覆盖财报更新，不能当独立泛化验证。
