# INVESTRAG 正式 Signal 历史回放报告（方案 B / push gate v1 dry-run）

> **覆盖率结论：185/426 = 43.4%。闸门对现存正式 Signal 只能管到 43%，另一半解析不出代码级标的——这是比快速班零流量更根本的限制。**

- 回放输出 schema：`investrag_signal_replay/v1`；随机抽验种子 `seed=20261203`
- 数据源：腾讯历史日 K `fqkline/get`（**qfq 前复权**，现时点口径；缺失回退 `day` 并逐行标注）。
- 量比口径：已收盘 bar `vr = 当日量/昨日量（v/pv）`、`v20 = 当日量/前20根有效bar均量`，与现行 `market_data.closed_snapshot` 完全一致；历史 bar 全部已收盘，仍走 v1 完整 bar 校验（`closed_bars`+`closed_snapshot`）。
- 除权除息：腾讯 qfq 序列除权日 bar 尾部附 FH 信息 dict（cqr=除权日）；信号日（含）之前最近已收盘 bar 落在除权日之后判 `ex_dividend_during_window`，单列标的清单供复算对齐（见 §5）。除权标的**不排除**，逐行带标记。
- 判定：每条 Signal 以 signal_date 当日 15:10（已归档）身份回放 `evaluate_push_gates`（强制 `dry_run`，`collect_all` 全标的求值）；忽略库内已写 `price_status`；`tweet_only=false`（回放全量正式 Signal，非仅推文）。
- 可判定 bar：信号日（含）之前最近一根已收盘 bar；周末/节假日信号回退前一交易日 bar（与 v1.2 `_metrics_for_date` 及现行 `get_t0_snapshot` 历史日回退一致），逐行 bar_date 可审计；交易日序列内部断档判停牌。
- v1.2 对照：同一批已收盘快照按基线 `price_status_writer.classify_t0`（76cb53f，`gray_vr_chg_le` 隐含 5）重判；v1 用 bundled 配置（`gray_vr_chg_le=null`）。
- 信号级三态 = 全部标的可判定时取最强态（reacting>gray>unreacted，与门禁 veto>defer>allow 聚合一致）；**不可判定不入三态分布**。
- 解析：`push_gate.build_signal_context`（signal_targets 优先 / companies 兜底，覆盖 flow/block/梯队/companies）+ 只读扩展兜底（库内 `ticker:`/`stock:`/`stock_code:`/`stocks:` 梯队/裸代码行等 push_gate 未覆盖写法）。
- 零外发：唯一网络路径为腾讯日 K GET（限速+进程内缓存+磁盘缓存），飞书调用计数 0；零写入：KB/生产配置/生产日志前后 SHA-256 全等，产物只落独立回放目录。

## 1. 样本口径与总量

| 指标 | 数量 |
|---|---:|
| 样本总数（signals 顶层 *.md） | 426 |
| 解析成功（≥1 代码级标的） | 210 |
| 可判定（全部标的有信号日或之前已收盘 bar） | 185 |
| 不可判定/不评价（有标的但缺数据或评级未准入） | 25 |
| 解析失败/无代码级标的（不入可判定分母） | 216 |

不可判定原因分类（信号级，去重计数）：

| 原因 | 信号数 |
|---|---:|
| halted | 1 |
| missing_kline | 3 |
| missing_signal_date | 6 |
| outside_kline_window | 1 |
| parse_failed | 216 |
| rating_below_threshold | 14 |

不可判定标的级原因（halted=停牌/零量、outside_kline_window=扩窗后信号日仍早于可得K窗口、missing_kline=缺K线/取数失败；rating_below_threshold 与 missing_signal_date 为信号级原因，无标的行）：

| 原因 | 标的数 |
|---|---:|
| halted | 1 |
| missing_kline | 4 |
| outside_kline_window | 1 |

`outside_kline_window` 单列：动态 n 根扩窗（n=min(max(30, est+25), 500)）后仍取不到的老信号才归此类，不入分母、不混 unreacted。

## 2. 三态分布（可判定样本，v1 bundled 规则）

| 分层 | n | reacting | gray | unreacted |
|---|---:|---:|---:|---:|
| 全体 | 185 | 68 | 21 | 96 |
| 10cm | 31 | 5 | 4 | 22 |
| 20cm | 45 | 7 | 3 | 35 |
| mixed | 109 | 56 | 14 | 39 |

按月（信号月）：

| 月 | n | reacting | gray | unreacted |
|---|---:|---:|---:|---:|
| 2026-05 | 49 | 25 | 4 | 20 |
| 2026-06 | 47 | 25 | 8 | 14 |
| 2026-07 | 20 | 8 | 3 | 9 |
| 2026-08 | 41 | 7 | 6 | 28 |
| 2026-09 | 20 | 1 | 0 | 19 |
| 2026-10 | 2 | 2 | 0 | 0 |
| 2026-12 | 6 | 0 | 0 | 6 |

按评级：

| 评级 | n | reacting | gray | unreacted |
|---|---:|---:|---:|---:|
| A | 31 | 10 | 5 | 16 |
| A+ | 1 | 1 | 0 | 0 |
| A- | 68 | 32 | 12 | 24 |
| B+ | 85 | 25 | 4 | 56 |

## 3. v1.2 旧规则 vs v1 新规则差异对照

- 信号级差异：**0 条**；标的级差异：**0 条**。
- 其中 20cm (5,7] 非单调修复（v1.2 unreacted → v1 gray）：**0 条标的**。
- 除获批的 `gray_vr_chg_le=5→null` 修复外无其他系统性差异（同一批快照、同一数据路径）。

### 3.1 标的级逐条 diff 表

| signal_id | 标的 | bar_date | 板块 | chg% | vr(v/pv) | v20 | v1.2 | v1 | 差异原因 |
|---|---|---|---:|---:|---:|---:|---|---|---|
| （无） | — | — | — | — | — | — | — | — | — |

### 3.2 信号级差异明细

| signal_id | 文件 | signal_date | v1.2 | v1 |
|---|---|---|---|---|
| （无） | — | — | — | — |

### 3.3 20cm (5,7] 修复影响面取证（全部已收盘样本，含未命中修复的）

可判定样本中 20cm 涨幅 (5,7] 共 **44 条标的**，其中量比 vr>2 的 **1 条**；命中非单调修复（v1.2 unreacted→v1 gray）的 **0 条**。未命中的原因逐条可由 vr/v20 复算：vr≤2 不触发灰区量能规则；v20>2 且 chg>3 则两版同判 reacting。

| signal_id | 标的 | bar_date | chg% | vr(v/pv) | v20 | v1.2 | v1 |
|---|---|---|---:|---:|---:|---|---|
| 2026-05-08_胜宏科技_Rubin绝对龙头_量价齐升_调研纪要 | 300476.SZ | 2026-05-08 | 6.0936 | 0.9947 | 1.2100 | unreacted | unreacted |
| 2026-05-19_半导体硅片涨价周期启动_右侧确认 | 688783.SH | 2026-05-19 | 6.2053 | 1.6656 | 2.0298 | reacting | reacting |
| 2026-05-19_半导体硅片涨价周期启动_右侧确认 | 688584.SH | 2026-05-19 | 6.4166 | 1.2800 | 1.9381 | unreacted | unreacted |
| 2026-05-20_OCS供应链数据确认_腾景光库炬光_Bplus | 688195.SH | 2026-05-20 | 5.4364 | 1.2673 | 0.9436 | unreacted | unreacted |
| signal_20260525_韬定律后摩尔时代_Aminus | 300394.SZ | 2026-05-25 | 6.5345 | 0.9152 | 1.0645 | unreacted | unreacted |
| 2026-05-29_HVLP载体铜箔板块景气上修_Aminus | 301511.SZ | 2026-05-29 | 5.1080 | 0.9847 | 1.2542 | unreacted | unreacted |
| 2026-06-02-ccl-cbf-ai-upstream | 688300.SH | 2026-06-02 | 5.1843 | 0.6516 | 1.0074 | unreacted | unreacted |
| 2026-06-02_投顾直播_CPO_PCB_Macom全产业链_A | 300308.SZ | 2026-06-02 | 5.4757 | 1.0752 | 1.1006 | unreacted | unreacted |
| 2026-06-02_投顾直播_CPO_PCB_Macom全产业链_A | 300394.SZ | 2026-06-02 | 6.5782 | 1.0771 | 0.9206 | unreacted | unreacted |
| 2026-06-02_星环科技认知数据库云版本_Aminus | 688692.SH | 2026-06-02 | 6.9174 | 0.9692 | 2.1391 | reacting | reacting |
| 2026-06-04_glass_substrate_tgv_equipment | 688700.SH | 2026-06-04 | 5.7717 | 1.0716 | 0.8667 | unreacted | unreacted |
| signal_2026-06-05_液冷Cage鼎通奕东硕贝德_Aminus | 300322.SZ | 2026-06-05 | 6.8038 | 1.7540 | 2.0124 | reacting | reacting |
| signal_2026-06-05_nuli_jinhua_pai_glass_substrate_copos_catalyst | 688170.SH | 2026-06-05 | 6.7244 | 1.2677 | 1.0315 | unreacted | unreacted |
| 2026-08-12_光互联渗透路径修正_ELS激光器链_Bplus | 688498.SH | 2026-08-12 | 5.7778 | 0.9743 | 0.7818 | unreacted | unreacted |
| 2026-08-12_光互联渗透路径修正_ELS激光器链_Bplus | 300570.SZ | 2026-08-12 | 6.6287 | 1.5212 | 1.1099 | unreacted | unreacted |
| 2026-08-31_液冷Cage双雄_鼎通英伟达验证液冷IO+奕东中报扭亏_连接器B+_Bplus | 301123.SZ | 2026-08-31 | 6.0106 | 1.4058 | 1.2212 | unreacted | unreacted |
| 2026-09-22_国产算力自研替代_平头哥真武V900全栈路线图_Bplus | 688008.SH | 2026-09-22 | 5.5884 | 1.9651 | 2.3741 | reacting | reacting |
| signal_20260526_新易盛27年DSP下单超预期_板块首选_Bplus | 300502.SZ | 2026-05-26 | 6.2295 | 0.9720 | 1.1026 | unreacted | unreacted |
| signal_20260602_NV产业链_工业富联_业绩级_A+ | 300308.SZ | 2026-06-02 | 5.4757 | 1.0752 | 1.1006 | unreacted | unreacted |
| 2026-06-09_VPD垂直供电_AI芯片供电架构升级_Aminus | 300319.SZ | 2026-06-09 | 5.2837 | 0.8952 | 2.0171 | reacting | reacting |
| 2026-06-30_光刻胶_日本断供_国产替代_Aminus | 688268.SH | 2026-06-30 | 6.1630 | 1.0132 | 0.8946 | unreacted | unreacted |
| 2026-08-18_CPO量产测试链重构_Bplus | 688808.SH | 2026-08-18 | 5.1885 | 1.4844 | 0.8587 | unreacted | unreacted |
| 2026-06-11_storage_upstream_materials_price_hike_Aminus | 688019.SH | 2026-06-11 | 6.4926 | 1.6259 | 1.6376 | unreacted | unreacted |
| 2026-06-11_storage_upstream_materials_price_hike_Aminus | 300054.SZ | 2026-06-11 | 6.2588 | 1.3270 | 1.1494 | unreacted | unreacted |
| 2026-06-11_storage_upstream_materials_price_hike_Aminus | 300655.SZ | 2026-06-11 | 5.6653 | 1.5674 | 1.5011 | unreacted | unreacted |
| 2026-06-29_ESC国产化突破_珂玛科技_Aminus | 301611.SZ | 2026-06-29 | 5.5708 | 1.2122 | 1.4262 | unreacted | unreacted |
| signal_2026-06-30_功率半导体16核心标的 | 688396.SH | 2026-06-30 | 5.4970 | 0.8706 | 0.9950 | unreacted | unreacted |
| 2026-07-01_创新药政策拐点BD出海ASCO共振_CXO全链条_Bplus | 688331.SH | 2026-07-01 | 6.7097 | 1.3344 | 1.7275 | unreacted | unreacted |
| 2026-07-01_创新药政策拐点BD出海ASCO共振_CXO全链条_Bplus | 688180.SH | 2026-07-01 | 6.1502 | 1.3945 | 2.1073 | reacting | reacting |
| signal_2026-06-09_鲸鱼哥_HBM生产流程设备材料映射_Aminus | 688072.SH | 2026-06-09 | 5.0218 | 0.8809 | 0.7046 | unreacted | unreacted |
| signal_2026-06-09_鲸鱼哥_HBM生产流程设备材料映射_Aminus | 688120.SH | 2026-06-09 | 6.2065 | 1.1015 | 0.6840 | unreacted | unreacted |
| signal_2026-06-09_鲸鱼哥_HBM生产流程设备材料映射_Aminus | 300054.SZ | 2026-06-09 | 6.4651 | 0.8514 | 0.7262 | unreacted | unreacted |
| signal_2026-06-09_鲸鱼哥_HBM生产流程设备材料映射_Aminus | 688535.SH | 2026-06-09 | 5.8431 | 1.0904 | 0.6089 | unreacted | unreacted |
| signal_2026-06-09_鲸鱼哥_HBM生产流程设备材料映射_Aminus | 688300.SH | 2026-06-09 | 5.4077 | 0.9598 | 0.7088 | unreacted | unreacted |
| signal_20260626_三星十年扩产_存储芯片设备材料_A级 | 688361.SH | 2026-06-26 | 6.9277 | 1.1825 | 0.9885 | unreacted | unreacted |
| signal_20260626_三星十年扩产_存储芯片设备材料_A级 | 688037.SH | 2026-06-26 | 6.5773 | 1.1838 | 1.2666 | unreacted | unreacted |
| signal_20260626_三星十年扩产_存储芯片设备材料_A级 | 688233.SH | 2026-06-26 | 5.3885 | 0.8494 | 1.0657 | unreacted | unreacted |
| 2026-08-10_AI制药全球共振创新药CXO主线_Bplus | 300363.SZ | 2026-08-10 | 5.9198 | 1.1688 | 2.7763 | reacting | reacting |
| 2026-08-10_AI制药全球共振创新药CXO主线_Bplus | 301047.SZ | 2026-08-10 | 5.3612 | 1.3879 | 4.3474 | reacting | reacting |
| 2026-08-25_液冷产业链订单验证窗口_Q3验证Q4放量_类比光模块PCB_A | 300499.SZ | 2026-08-25 | 6.3903 | 1.6539 | 2.4061 | reacting | reacting |
| 2026-05-10_联讯仪器_存储ATE设备_CXO验证 | 688799.SH | 2026-05-08 | 6.9006 | 1.8424 | 1.3361 | unreacted | unreacted |
| signal_2026-06-07_integrated_inductor_AI_server_chain_Aminus | 300811.SZ | 2026-06-05 | 5.0966 | 2.4870 | 2.5648 | reacting | reacting |
| signal_2026-08-16_光模块液冷Cage_中际旭创入股中石科技_外部Cage双雄 | 688668.SH | 2026-08-14 | 5.7864 | 0.9128 | 0.8369 | unreacted | unreacted |
| signal_2026-05-31_青峰见财讯_周末发酵存储器出口174_A | 301511.SZ | 2026-05-29 | 5.1080 | 0.9847 | 1.2542 | unreacted | unreacted |

## 4. 随机抽验样本（10 条，seed 固定可复现，非挑选）

master 可用腾讯日 K（qfq）独立复算下列全部标的行：`chg_pct=(c-pc)/pc*100`、`vr=v/pv`、`v20=v/mean(前20根有效量)`，相对误差 >0.5% 判不一致。

### 2026-05-29_拓荆科技半导体薄膜沉积设备龙头国产替代_A（2026-05-29，A，v1=unreacted / v1.2=unreacted）

文件：`2026-05-29_拓荆科技半导体薄膜沉积设备龙头国产替代_A.md`

| 标的 | bar_date | close(qfq) | prev_close(qfq) | chg% | vr | v20 | adjust | 除权 | v1判定 | 规则 |
|---|---|---:|---:|---:|---:|---:|---|---|---|---|
| 688072.SH | 2026-05-29 | 627.31 | 671.93 | -6.640563 | 0.984381 | 1.250864 | qfq | 否 | unreacted | below_reaction_thresholds |
| 002371.SZ | 2026-05-29 | 629.11 | 658.24 | -4.425451 | 1.309600 | 0.987673 | qfq | 否 | unreacted | below_reaction_thresholds |
| 688012.SH | 2026-05-29 | 297.68 | 303.87 | -2.038022 | 1.435508 | 1.234919 | qfq | 是 | unreacted | below_reaction_thresholds |
| 688082.SH | 2026-05-29 | 228.42 | 243.26 | -6.100469 | 0.948272 | 0.919205 | qfq | 否 | unreacted | below_reaction_thresholds |
| 688037.SH | 2026-05-29 | 245.26 | 263.01 | -6.748690 | 1.257070 | 0.862538 | qfq | 否 | unreacted | below_reaction_thresholds |

### 2026-05-17_谷歌提前下单AIDC电源_HVDC_SST节奏全面提前_Bplus（2026-05-17，B+，v1=gray / v1.2=gray）

文件：`2026-05-17_谷歌提前下单AIDC电源_HVDC_SST节奏全面提前_Bplus.md`

| 标的 | bar_date | close(qfq) | prev_close(qfq) | chg% | vr | v20 | adjust | 除权 | v1判定 | 规则 |
|---|---|---:|---:|---:|---:|---:|---|---|---|---|
| 002851.SZ | 2026-05-15 | 128.10 | 133.12 | -3.771034 | 0.743399 | 1.058011 | qfq | 否 | unreacted | below_reaction_thresholds |
| 300870.SZ | 2026-05-15 | 290.11 | 300.69 | -3.518276 | 1.083383 | 0.949787 | qfq | 否 | unreacted | below_reaction_thresholds |
| 002475.SZ | 2026-05-15 | 73.75 | 75.15 | -1.862891 | 0.897373 | 0.859435 | qfq | 否 | unreacted | below_reaction_thresholds |
| 002484.SZ | 2026-05-15 | 48.40 | 45.64 | 6.046929 | 1.595867 | 1.246618 | qfq | 否 | gray | gray_chg_gt |
| 688676.SH | 2026-05-15 | 92.35 | 95.98 | -3.782038 | 0.798144 | 1.102280 | qfq | 是 | unreacted | below_reaction_thresholds |

### 2026-06-03_Marvell全产业链A股合作_光通信CPO_Aminus（2026-06-03，A-，v1=gray / v1.2=gray）

文件：`2026-06-03_Marvell全产业链A股合作_光通信CPO_Aminus.md`

| 标的 | bar_date | close(qfq) | prev_close(qfq) | chg% | vr | v20 | adjust | 除权 | v1判定 | 规则 |
|---|---|---:|---:|---:|---:|---:|---|---|---|---|
| 600584.SH | 2026-06-03 | 79.98 | 75.20 | 6.356383 | 1.284693 | 1.317973 | qfq | 否 | gray | gray_chg_gt |

### 2026-07-21_AlphaEngine_PCB设备结构性扩张周期_Aminus（2026-07-22，A-，v1=unreacted / v1.2=unreacted）

文件：`2026-07-21_AlphaEngine_PCB设备结构性扩张周期_Aminus.md`

| 标的 | bar_date | close(qfq) | prev_close(qfq) | chg% | vr | v20 | adjust | 除权 | v1判定 | 规则 |
|---|---|---:|---:|---:|---:|---:|---|---|---|---|
| 301200.SZ | 2026-07-22 | 250.05 | 259.46 | -3.626763 | 0.621931 | 0.907259 | qfq | 是 | unreacted | below_reaction_thresholds |
| 688630.SH | 2026-07-22 | 401.00 | 403.45 | -0.607262 | 0.887919 | 1.364732 | qfq | 是 | unreacted | below_reaction_thresholds |
| 688700.SH | 2026-07-22 | 55.86 | 59.49 | -6.101866 | 0.811251 | 1.017771 | qfq | 是 | unreacted | below_reaction_thresholds |
| 600183.SH | 2026-07-22 | 126.00 | 135.67 | -7.127589 | 0.917213 | 1.136828 | qfq | 是 | unreacted | below_reaction_thresholds |
| 002463.SZ | 2026-07-22 | 114.23 | 122.60 | -6.827080 | 0.790415 | 0.964075 | qfq | 是 | unreacted | below_reaction_thresholds |
| 002916.SZ | 2026-07-22 | 337.98 | 350.00 | -3.434286 | 0.726959 | 0.845296 | qfq | 是 | unreacted | below_reaction_thresholds |

### 2026-07-01_存储超级周期_摩根大通预测TAM达1.68万亿_Bplus（2026-07-01，B+，v1=reacting / v1.2=reacting）

文件：`2026-07-01_存储超级周期_摩根大通预测TAM达1.68万亿_Bplus.md`

| 标的 | bar_date | close(qfq) | prev_close(qfq) | chg% | vr | v20 | adjust | 除权 | v1判定 | 规则 |
|---|---|---:|---:|---:|---:|---:|---|---|---|---|
| 603986.SH | 2026-07-01 | 772.01 | 815.00 | -5.274847 | 1.200279 | 1.096467 | qfq | 是 | unreacted | below_reaction_thresholds |
| 301308.SZ | 2026-07-01 | 665.67 | 701.63 | -5.125194 | 1.386572 | 1.174298 | qfq | 是 | unreacted | below_reaction_thresholds |
| 300223.SZ | 2026-07-01 | 259.05 | 248.90 | 4.077943 | 1.045782 | 1.247426 | qfq | 是 | unreacted | below_reaction_thresholds |
| 688766.SH | 2026-07-01 | 870.00 | 766.60 | 13.488129 | 1.291596 | 1.171556 | qfq | 是 | reacting | reacting_chg_gt |
| 688008.SH | 2026-07-01 | 315.30 | 309.31 | 1.936543 | 0.986131 | 1.263834 | qfq | 否 | unreacted | below_reaction_thresholds |

### 2026-05-26_M10材料三条技术路径树脂最大增量_A（2026-05-26，A，v1=reacting / v1.2=reacting）

文件：`2026-05-26_M10材料三条技术路径树脂最大增量_A.md`

| 标的 | bar_date | close(qfq) | prev_close(qfq) | chg% | vr | v20 | adjust | 除权 | v1判定 | 规则 |
|---|---|---:|---:|---:|---:|---:|---|---|---|---|
| 605589.SH | 2026-05-26 | 44.35 | 45.20 | -1.880531 | 0.997682 | 1.014045 | qfq | 否 | unreacted | below_reaction_thresholds |
| 600183.SH | 2026-05-26 | 127.37 | 115.72 | 10.067404 | 0.984106 | 1.237324 | qfq | 否 | reacting | reacting_chg_gt |
| 601208.SH | 2026-05-26 | 53.15 | 53.59 | -0.821049 | 0.834075 | 0.839122 | qfq | 否 | unreacted | below_reaction_thresholds |
| 002886.SZ | 2026-05-26 | 31.59 | 28.72 | 9.993036 | 1.430807 | 2.261373 | qfq | 是 | reacting | reacting_chg_gt |
| 688519.SH | 2026-05-26 | 202.25 | 197.30 | 2.508870 | 0.828262 | 1.152583 | qfq | 是 | unreacted | below_reaction_thresholds |

### 2026-09-21_PCB中游Q3长协到期定价窗口_Bplus（2026-09-21，B+，v1=unreacted / v1.2=unreacted）

文件：`2026-09-21_PCB中游Q3长协到期定价窗口_Bplus.md`

| 标的 | bar_date | close(qfq) | prev_close(qfq) | chg% | vr | v20 | adjust | 除权 | v1判定 | 规则 |
|---|---|---:|---:|---:|---:|---:|---|---|---|---|
| 600183.SH | 2026-09-21 | 146.27 | 143.93 | 1.625790 | 0.766203 | 0.900136 | qfq | 是 | unreacted | below_reaction_thresholds |

### 2026-08-18_douyin_云计算基本面业绩验证_卖水人_Bplus（2026-08-18，B+，v1=unreacted / v1.2=unreacted）

文件：`2026-08-18_douyin_云计算基本面业绩验证_卖水人_Bplus.md`

| 标的 | bar_date | close(qfq) | prev_close(qfq) | chg% | vr | v20 | adjust | 除权 | v1判定 | 规则 |
|---|---|---:|---:|---:|---:|---:|---|---|---|---|
| 300017.SZ | 2026-08-18 | 16.77 | 17.49 | -4.116638 | 0.578783 | 1.160444 | qfq | 是 | unreacted | below_reaction_thresholds |
| 688158.SH | 2026-08-18 | 35.00 | 36.34 | -3.687397 | 0.745201 | 0.930561 | qfq | 否 | unreacted | below_reaction_thresholds |
| 300442.SZ | 2026-08-18 | 69.50 | 72.16 | -3.686048 | 0.763030 | 1.101940 | qfq | 是 | unreacted | below_reaction_thresholds |
| 300738.SZ | 2026-08-18 | 23.03 | 23.62 | -2.497883 | 0.796840 | 0.725867 | qfq | 是 | unreacted | below_reaction_thresholds |

### 2026-05-29_金刚石散热革命_Rubin_2300W_Bplus（2026-05-29，B+，v1=reacting / v1.2=reacting）

文件：`2026-05-29_金刚石散热革命_Rubin_2300W_Bplus.md`

| 标的 | bar_date | close(qfq) | prev_close(qfq) | chg% | vr | v20 | adjust | 除权 | v1判定 | 规则 |
|---|---|---:|---:|---:|---:|---:|---|---|---|---|
| 688028.SH | 2026-05-29 | 117.75 | 135.07 | -12.822981 | 1.101441 | 1.715013 | qfq | 否 | unreacted | below_reaction_thresholds |
| 300179.SZ | 2026-05-29 | 44.95 | 42.83 | 4.949570 | 2.087801 | 2.213082 | qfq | 否 | reacting | reacting_v20_gt |
| 000519.SZ | 2026-05-29 | 19.64 | 19.50 | 0.769428 | 1.245472 | 3.864991 | qfq | 否 | unreacted | below_reaction_thresholds |

### 2026-05-26_快克智能TCB热压键合国产替代_Aminus（2026-05-26，A-，v1=reacting / v1.2=reacting）

文件：`2026-05-26_快克智能TCB热压键合国产替代_Aminus.md`

| 标的 | bar_date | close(qfq) | prev_close(qfq) | chg% | vr | v20 | adjust | 除权 | v1判定 | 规则 |
|---|---|---:|---:|---:|---:|---:|---|---|---|---|
| 603203.SH | 2026-05-26 | 52.53 | 50.74 | 3.531870 | 1.645397 | 1.930261 | qfq | 否 | unreacted | below_reaction_thresholds |
| 600584.SH | 2026-05-26 | 88.04 | 80.02 | 10.022494 | 1.235145 | 1.876852 | qfq | 否 | reacting | reacting_chg_gt |
| 688372.SH | 2026-05-26 | 176.00 | 180.95 | -2.735562 | 0.706589 | 0.833923 | qfq | 否 | unreacted | below_reaction_thresholds |

## 5. 除权除息标记（评估窗口内腾讯 qfq 序列带除权信息）

`000636.SZ`, `000733.SZ`, `000739.SZ`, `000960.SZ`, `000962.SZ`, `000977.SZ`, `001223.SZ`, `001309.SZ`, `002008.SZ`, `002028.SZ`, `002046.SZ`, `002050.SZ`, `002080.SZ`, `002138.SZ`, `002156.SZ`, `002185.SZ`, `002202.SZ`, `002215.SZ`, `002258.SZ`, `002286.SZ`, `002299.SZ`, `002371.SZ`, `002381.SZ`, `002409.SZ`, `002436.SZ`, `002458.SZ`, `002463.SZ`, `002484.SZ`, `002532.SZ`, `002536.SZ`, `002549.SZ`, `002636.SZ`, `002643.SZ`, `002645.SZ`, `002746.SZ`, `002782.SZ`, `002821.SZ`, `002837.SZ`, `002847.SZ`, `002850.SZ`, `002851.SZ`, `002859.SZ`, `002886.SZ`, `002916.SZ`, `002922.SZ`, `002938.SZ`, `002957.SZ`, `003026.SZ`, `003031.SZ`, `300014.SZ`, `300017.SZ`, `300171.SZ`, `300179.SZ`, `300223.SZ`, `300236.SZ`, `300251.SZ`, `300260.SZ`, `300274.SZ`, `300285.SZ`, `300308.SZ`, `300319.SZ`, `300346.SZ`, `300347.SZ`, `300358.SZ`, `300363.SZ`, `300394.SZ`, `300408.SZ`, `300413.SZ`, `300442.SZ`, `300452.SZ`, `300456.SZ`, `300476.SZ`, `300499.SZ`, `300502.SZ`, `300503.SZ`, `300522.SZ`, `300548.SZ`, `300558.SZ`, `300566.SZ`, `300567.SZ`, `300570.SZ`, `300604.SZ`, `300620.SZ`, `300655.SZ`, `300661.SZ`, `300666.SZ`, `300684.SZ`, `300709.SZ`, `300725.SZ`, `300726.SZ`, `300738.SZ`, `300750.SZ`, `300759.SZ`, `300783.SZ`, `300811.SZ`, `300820.SZ`, `300835.SZ`, `300843.SZ`, `300930.SZ`, `300953.SZ`, `300969.SZ`, `300972.SZ`, `300990.SZ`, `301005.SZ`, `301018.SZ`, `301047.SZ`, `301069.SZ`, `301071.SZ`, `301080.SZ`, `301086.SZ`, `301171.SZ`, `301200.SZ`, `301206.SZ`, `301230.SZ`, `301236.SZ`, `301251.SZ`, `301291.SZ`, `301308.SZ`, `301312.SZ`, `301338.SZ`, `301369.SZ`, `301373.SZ`, `301392.SZ`, `301511.SZ`, `301526.SZ`, `301529.SZ`, `301550.SZ`, `301566.SZ`, `301580.SZ`, `301611.SZ`, `600089.SH`, `600111.SH`, `600141.SH`, `600176.SH`, `600183.SH`, `600186.SH`, `600206.SH`, `600219.SH`, `600237.SH`, `600259.SH`, `600276.SH`, `600353.SH`, `600487.SH`, `600511.SH`, `600529.SH`, `600547.SH`, `600549.SH`, `600552.SH`, `600563.SH`, `600584.SH`, `600707.SH`, `600835.SH`, `600900.SH`, `601006.SH`, `601069.SH`, `601088.SH`, `601100.SH`, `601138.SH`, `601398.SH`, `601689.SH`, `601869.SH`, `601899.SH`, `603012.SH`, `603019.SH`, `603039.SH`, `603057.SH`, `603061.SH`, `603078.SH`, `603083.SH`, `603119.SH`, `603124.SH`, `603127.SH`, `603186.SH`, `603228.SH`, `603233.SH`, `603256.SH`, `603259.SH`, `603267.SH`, `603283.SH`, `603290.SH`, `603456.SH`, `603650.SH`, `603678.SH`, `603688.SH`, `603719.SH`, `603738.SH`, `603757.SH`, `603806.SH`, `603926.SH`, `603931.SH`, `603938.SH`, `603939.SH`, `603986.SH`, `603989.SH`, `605016.SH`, `605111.SH`, `605117.SH`, `605376.SH`, `605488.SH`, `688003.SH`, `688008.SH`, `688012.SH`, `688017.SH`, `688019.SH`, `688025.SH`, `688028.SH`, `688035.SH`, `688037.SH`, `688041.SH`, `688072.SH`, `688076.SH`, `688082.SH`, `688097.SH`, `688100.SH`, `688102.SH`, `688106.SH`, `688112.SH`, `688120.SH`, `688131.SH`, `688143.SH`, `688167.SH`, `688181.SH`, `688195.SH`, `688200.SH`, `688222.SH`, `688233.SH`, `688256.SH`, `688313.SH`, `688333.SH`, `688336.SH`, `688368.SH`, `688396.SH`, `688401.SH`, `688403.SH`, `688432.SH`, `688484.SH`, `688498.SH`, `688508.SH`, `688516.SH`, `688518.SH`, `688519.SH`, `688535.SH`, `688536.SH`, `688550.SH`, `688596.SH`, `688601.SH`, `688603.SH`, `688627.SH`, `688629.SH`, `688630.SH`, `688652.SH`, `688668.SH`, `688676.SH`, `688692.SH`, `688696.SH`, `688700.SH`, `688729.SH`, `688757.SH`, `688766.SH`, `688786.SH`, `688800.SH`, `688809.SH`, `688813.SH`

复权口径：全部样本用 **qfq（前复权，回放运行时点）**；上表标的在信号日之前发生过除权，qfq 历史价已整体下调，与「不复权历史价」直接比对会不一致；复算时请用同一 qfq 序列（本报告 close/prev_close 均为 qfq 值），除权日当bar的 chg 为交易所除权口径。


## 5.1 day（不复权回退）标的单列说明

qfqday 缺失回退 day 的共 **35 行**（adjust_counts：{'qfq': 924, 'day': 35}），均为腾讯对该标的不提供 qfq 序列（以科创板为主）；窗口内无除权的标的 day 与 qfq 数值一致。
阈值边缘定义：chg 距板块 reacting 阈值（10cm 7% / 20cm 12%）±1% 以内，或 vr 距 2.0 ±0.2 以内。
**边缘条数：0 条**——0 条边缘，day 回退不影响任何判定，无需 qfq 翻转核对。

取证余量：全部 day 行中 chg 距最近板块阈值最小 **1.8228%**（>1%），vr 距 2.0 最小 **0.3344**（>0.2）。

## 6. 零外发 / 零写入证据

- KB signals 目录前后 SHA-256 清单全等：**True**（10132 个文件；清单见回放输出目录 signals_sha256_before/after.json）。
- 飞书调用计数：**0**（mock 断言+调用计数见 CI 测试）；dry_run 全量：**True**；pushed 任意一条：**False**。
- 生产 `gate_decisions.jsonl`/frontmatter/Signal/生产配置：零写入；决策日志只写独立回放目录 `replay_decisions.jsonl`。
- 腾讯日 K 网络请求：0 次（0 个标的，总耗时 2.9s），磁盘缓存命中 0。

## 7. 入口命令

```bash
BASE=skills-unified/01-investment/investrag-workflow
python3 -B $BASE/scripts/signal_replay.py collect \
  --signals-dir ~/INVESTRAG/03_memory/signals --out /tmp/investrag-signal-replay
python3 -B $BASE/scripts/signal_replay.py report \
  --out /tmp/investrag-signal-replay --markdown /tmp/investrag-signal-replay/report.md
```

collect 断点续跑：重跑同一 --out 自动跳过 signal_id+内容指纹未变的条目；K 线磁盘缓存跨进程复用。

## 8. 运行记录与缺口说明

- 全量运行：426 条正式 Signal 全部回放（`replay_decisions.jsonl` 426 条唯一 signal_id）；断点续跑多轮（腾讯 WAF 间歇 501 限流，礼貌间隔 0.35–0.8s + 同接口备用域名回退 + 磁盘缓存，最终无因限流缺数的条目）。
- 剩余不可判定 11 条（有标的、已准入）：
  - `missing_signal_date` 6 条：frontmatter 无 date/created（文件见 replay_report.json）。
  - `missing_kline` 3 条：000660/005930 为韩股代码（SK海力士/三星电子，腾讯 A 股接口无该市场序列，000660.SZ 返回 2003–2004 年旧证券历史）、839167/839725 北交所代码腾讯 fqkline 返回空序列。
  - `outside_kline_window` 1 条：920725.BJ 扩窗后仅 2026-12-03 一根 bar（新上市），信号日 2026-08-25 早于可得窗口。
  - `halted` 1 条：688072.SH 2026-06-29~07-10 停牌（序列内部断档，指数同期开市）。
- `rating_below_threshold` 14 条（B 13 条、S+ 1 条）：评级准入不可旁路，单列不评价市场反应，不入三态。
- 20cm (5,7] 非单调修复在真实分布上命中 **0 条**：44 条 (5,7] 样本中仅 1 条 vr>2（300811 2026-06-05，vr=2.487 但 v20=2.565>2 且 chg>3，两版同判 reacting）；其余 43 条 vr≤2。§3.3 逐条列出全部 44 条供复算。
- 零写入终验：signals 全目录（含归档，10132 文件）前后 SHA-256 清单全等；聚合清单哈希与顶层 432 文件（426 Signal + 6 其他）逐文件哈希见 `signals_sha256_evidence_20261203.json`。生产 runtime 日志/配置零触碰。
