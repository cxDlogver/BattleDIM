# RFLOMA 复现与数据清单

本清单对应 ASCE 主稿及补充材料。RFLOMA 从压力特征识别新发泄漏，随后用告警压力计算重心并匹配真值。正式评分文件、定位明细和中间告警包可以按实验前缀逐一对应。 [方法与论文梳理](../../leak_detection/documentation/RFLOMA方法与实验梳理.md)

## 当前版本和历史迭代

| 内容 | 当前使用 | 历史记录 |
| --- | --- | --- |
| RFLOMA 代码 | [统一入口](../../leak_detection/methods/wdn_ld/__main__.py)与[实验编排](../../leak_detection/methods/wdn_ld/rfloma/) | [上次整理前的脚本](../../leak_detection/methods/history/pre_consolidation/)与[泵响应探索](../../leak_detection/methods/history/experiments/) |
| RFLOMA Notebook | [顺序复现实验](../../leak_detection/methods/notebooks/experiment.ipynb) · [投稿结果与图表](../../leak_detection/methods/notebooks/paper_figures.ipynb) | [检测、模型修正和早期实验 Notebook](../../leak_detection/methods/history/notebooks/) |
| RFLOMA 论文 | [ASCE LaTeX 源稿](../../leak_detection/documentation/manuscript/asce_jwrpm/latex_source/)与[正式投稿包](../../leak_detection/documentation/manuscript/asce_jwrpm/submission_package/) | [Elsevier 和 LaTeX 历版](../../leak_detection/documentation/history/manuscript/)、[中文草稿](../../leak_detection/documentation/history/drafts/)和[ASCE 投稿核对](../../leak_detection/documentation/history/asce_verification/) |
| 定位和仿真 | [SARLL 代码与 Notebook](../../leak_localization/methods/)及[情景生成](../../datasets/l_town/scenario_generation/) | [定位原型](../../leak_localization/methods/history/)、[仿真 Notebook 和生成器](../../datasets/l_town/scenario_generation/history/) |

当前代码与 Notebook 同在各阶段的 `methods/`，Python 代码统一导入 `wdn_ld.*`。情景生成的现行脚本位于 `scenario_generation/simulation/`。历史文件保留原名和源代码，用于追溯论文演进。早期文件清单见 [历史实验数据说明](history/历史实验数据说明.md)。

## 论文章节与代码目录

| `wdn_ld/` 下的目录 | 读写与职责 |
| --- | --- |
| [data_preprocessing/](../../leak_detection/methods/wdn_ld/data_preprocessing/) | 读取年度仿真工作簿及缓存，维护基准的传感器与事件定义，拼接年度压力和漏量真值。 |
| [dynamic_hydraulic_feature_correction/](../../leak_detection/methods/wdn_ld/dynamic_hydraulic_feature_correction/) | 计算并扣除泵响应，按 SFLI 反馈更新已有泄漏的压力基线。 |
| [sequential_fuzzy_leakage_identification/](../../leak_detection/methods/wdn_ld/sequential_fuzzy_leakage_identification/) | 运行多尺度模糊推理和门控累积，写出 AB/C 告警日、日压力及告警压力。 |
| [localization_evaluation/](../../leak_detection/methods/wdn_ld/localization_evaluation/) | 从告警压力匹配单管模板，计算重心和真实事件命中，生成定位明细和合并评分。 |
| [ablation_studies/](../../leak_detection/methods/wdn_ld/ablation_studies/) | 管理消融组顺序和表头，提供传统 CUSUM 与关闭噪声容忍的检测变体。 |

## 输入与加工过程

| 层级 | 正式数据 | 加工和用途 |
| --- | --- | --- |
| 水力模型 | `L-TOWN_v2_Model.inp`、`L-TOWN_v2_Real.inp`及关闭水泵对照模型 `L-TOWN_v2_Model_PumpOff.inp` | 原标称模型为按 T1 水位自动启停的 Ideal Model，用于两年主实验与消融；PumpOff 保留相同管网参数但将 PUMP_1 初始状态设为关闭并移除两条启停规则。两年迁移与单年入口使用 Real Model 管网坐标。 [管网模型](../../datasets/l_town/network_models/) |
| 基准观测与真值 | `2018_real_leak.xlsx`、`2019_SCADA.xlsx`；`2018_leak_demand.csv`、`2019_leak_demand.csv` | SCADA 工作簿和原始真值是基准证据。两年的流量序列拼接并对空列补零，生成两年评分用 `leak_demands.csv`。事件时段由公共 `benchmark.py` 从两份年度 YAML 提取，按连续时间边界合并为 `leak_data`；单年事件为 `leak_2019_data`。 [基准观测](../../datasets/l_town/benchmark_observations/) · [真值](../../datasets/l_town/benchmark_observations/leakage_ground_truth/) · [事件定义](../../leak_detection/methods/wdn_ld/benchmark.py) |
| 年度有漏、无漏工况 | Ideal 的 `(no_)leak_dataset_{2018,2019}`，Real 的 `real_(no_)dataset_{2018,2019}` | 仿真工作簿保存在各场景的 `Measurements.xlsx`。按工作表缓存为 pickle 供压力建模。2018 无漏缓存由检测与定位共用。 [仿真场景](../../datasets/l_town/simulated_scenarios/) · [检测年度缓存](../../leak_detection/analysis_inputs/historical/annual_simulation_cache/) · [共享无漏基线](../../experimental_results/historical/hydraulic_baselines/) |
| 泵修正与水力验证 | `PUMP_DMA_AB.pickle`、`PUMP_DMA_C.pickle`、`PUMP_AB_model.pickle`、`PUMP_C_model.pickle`；`pressure_reset.pickle`和早期试验表 | 前两份是工况差分与回归训练的输入，随后两份是已拟合的随机森林。`pressure_reset`用于复现强漏遮蔽弱漏的案例。 [校准输入](../../leak_detection/analysis_inputs/historical/pump_response_calibration/) · [共享泵模型](../../experimental_results/historical/pump_response_models/) · [验证情景](../../leak_detection/analysis_inputs/historical/hydraulic_validation/) |
| 实验压力 | `pressure*.pickle`、`fix_pressure*.pickle`、`real_pressure*.pickle`、`real_fix_pressure*.pickle` | `pressure`是无漏基线减有漏压力的差值。`fix_pressure`再扣除泵工况预测。带年份的文件是年度特征，两年版本由年度表按时间顺序拼接。归档为 15 分钟的压力特征，检测逐日聚合。 [压力特征](../../leak_detection/analysis_inputs/historical/pressure_features/) |
| 评分与空间模板 | `leak_demands.csv`、`sensor_sort.pickle` | 前者提供两年事件的漏量曲线，后者提供单管–传感器模板。原定位评估与 SARLL 使用的共享灵敏度矩阵对应不同的读取路径。 [评分输入和模板](../../leak_detection/analysis_inputs/historical/evaluation_inputs/) · [共享灵敏度](../../experimental_results/historical/hydraulic_sensitivity/) |

## 七组实验的代码和产物

所有组先按 AB、C 运行，再按原有顺序合并匹配和评分。每组的模型、压力文件和运行前缀列在 [cases.py](../../leak_detection/methods/wdn_ld/rfloma/cases.py)，跨阶段执行位于 [experiment.py](../../leak_detection/methods/wdn_ld/rfloma/experiment.py)。 [消融检测变体](../../leak_detection/methods/wdn_ld/ablation_studies/detectors.py) · [定位与评分流程](../../leak_detection/methods/wdn_ld/localization_evaluation/workflow.py)

| 命令组 | 压力输入 | 相对于基准的实验操作 | 文件前缀 |
| --- | --- | --- | --- |
| `baseline` | `fix_pressure.pickle` | 完整 RFLOMA，Ideal Model，两年事件 | 无 |
| `no-correction` | `pressure.pickle` | 用泵校正前的压力差运行同一检测器 | `no_cor_` |
| `no-removal` | `fix_pressure.pickle` | 检测阶段保留原告警，将告警日的定位输入换为未做事件基线反馈的日均压力。该历史对照测量空间输入变化后的联合命中率。 | `no_re_` |
| `no-fis` | `fix_pressure.pickle` | 用单侧传统 CUSUM 代替状态门控的 SFLI | `no_fis_` |
| `no-state` | `fix_pressure.pickle` | 关闭持续泄漏中的短暂噪声容忍，作为单独补充对照 | `no_state_` |
| `transfer` | `real_fix_pressure.pickle` | Real Model 两年迁移 | `real_` |
| `2019` | `fix_pressure_2019.pickle` | 单年压力与 Real Model 管网，使用 23 个事件及单年漏量真值 | `2019_` |

每个前缀对应三层结果。历史路径使用 `historical/`，新运行在同一位置的 `runs/<run_id>/` 写入。

| 层级 | 文件 | 内容 |
| --- | --- | --- |
| 检测交接 | `<prefix>leak_identification_{AB,C}.pickle` | 逐传感器推理、日压力、告警日压力和告警时间表。 [共享结果](../../experimental_results/historical/detection_to_localization/) |
| 定位 | `<prefix>leak_location_{AB,C}.pickle` | 重心、匹配管段、距离和区域评分。主组保存管段权重。旧 CUSUM 和 `no-state` 有各自的 pickle 布局，报表兼容两种历史日期结构。 [RFLOMA 定位明细](../../leak_localization/analysis_outputs/historical/rfloma/) |
| 联合评分 | `<prefix>leak_detection_ABC.pickle` | AB/C 事件表、TP、FP、总事件数、节水收益、巡检成本和经济得分。`ablation.csv`包含主稿四组，`transform.csv`包含 Ideal/Real。`experiment_summary.csv`由现行报表入口生成。 [RFLOMA 检测评分](../../leak_detection/analysis_outputs/historical/rfloma/) |
| 论文图与对比表 | `detection_table.csv`、`detection_table_real.csv`、消融图、时间线、期刊图件 | 投稿作图使用 `methods/notebooks/paper_figures.ipynb`。从输入开始的实验复现使用 `methods/notebooks/experiment.ipynb`。运行输出进入各阶段的 `analysis_outputs/runs/<run_id>/`。 [归档图表和 CSV](../../leak_detection/analysis_outputs/historical/figures/) · [定位图](../../leak_localization/analysis_outputs/historical/figures/) |

补充材料单年实验的压力来源表述与归档入口仍有差异。复现采用表中可追踪的输入配对。主稿 19 个共同比较事件的外部方法结果由论文表格记录，同时保留其原始口径。

## 如何还原

如需从 INP 重新生成八组年度原始水力观测，先执行 `python -m wdn_ld generate-annual --all --dry-run` 检查输入，再执行 `python -m wdn_ld generate-annual --all`。使用新的 `WDN_RUN_ID`，之后以相同编号执行 `dhfc`。新生成数据是按现行配置仿真的结果，并非已经验证与历史缓存数值一致，也不替代基准观测或泄漏真值。[年度生成说明](../../datasets/l_town/scenario_generation/simulation/README.md)

在仓库根安装 `python -m pip install -e .`。随后可以在其他目录运行。`WDN_RUN_ID`用于关联不同阶段，建议重算和历史结果重建各用一个编号。

~~~powershell
# 从已保存的定位明细重算七组评分与论文指标表
$env:WDN_RUN_ID = "rfloma-rescore"
python -m wdn_ld report --from-localization

# 从年度压力和年度真值重新拼接输入，然后重跑七组实验
$env:WDN_RUN_ID = "rfloma-rerun"
python -m wdn_ld prepare
python -m wdn_ld run all

# 单独执行识别与定位，两步使用同一个运行编号
$env:WDN_RUN_ID = "rfloma-staged"
python -m wdn_ld sfli baseline
python -m wdn_ld localization-evaluation baseline

# 单独运行主稿四组和生成其消融表
$env:WDN_RUN_ID = "rfloma-ablation"
python -m wdn_ld ablation
~~~

`report` 默认读取七组归档评分。`report --run` 从指定运行编号汇总结果。`prepare --export-pressure-csv` 可导出四份压力 CSV。`python -m wdn_ld dhfc` 读取当前泵模型和年度仿真工作簿或缓存，重算年度压力再合并输入。归档泵模型来自 scikit-learn 1.3 系列，项目使用 1.3.2。历史论文复现以归档年度特征和已记录的案例输入为依据。

按论文章节拆分后，七组复跑的 14 份告警交接包、14 份定位明细和 7 份联合评分与拆分前的运行一致。消融和迁移 CSV 与历史版本逐字节一致。DHFC 从原有仿真缓存和泵模型重算的 12 份压力表与归档数值一致。 [复跑汇总](../../leak_detection/analysis_outputs/runs/rfloma-paper-stages-20261210/rfloma/experiment_summary.csv) · [复跑消融表](../../leak_detection/analysis_outputs/runs/rfloma-paper-stages-20261210/rfloma/ablation.csv) · [复跑定位明细](../../leak_localization/analysis_outputs/runs/rfloma-paper-stages-20261210/rfloma/)

## 数据清理边界

- 已删除 `pressure.csv`、`fix_pressure.csv`、`real_pressure.csv`、`real_fix_pressure.csv` 四份冗余导出。用年度 pickle 和现行预处理重建后，四份 CSV 的 SHA-256 与旧文件一致。
- 已删除 ASCE 工作目录内两个与实验结果区 SHA-256 一致的检测表副本。正式保留路径为 `leak_detection/analysis_outputs/historical/figures/`，冻结投稿包内的文件保留。
- 原始观测、年度仿真工况、已拟合泵模型、所有七组实验及定位证据继续支持复现。早期扫参和水力试验中尚未证明可完整还原的独有结果仍在历史位置。
- 共清理六个正式路径，释放的逻辑文件大小为 175,938,283 字节。移动与删除台账含文件数、大小和恢复来源。 [移动台账](../../.migration/rfloma-consolidation-moves.csv) · [清理台账](../../.migration/rfloma-consolidation-cleanup.csv)
