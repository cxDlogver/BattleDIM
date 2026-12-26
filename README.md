# WDN_LD 复杂城市供水管网多源并发泄漏检测与定位

阶段一采用 RFLOMA 从水力观测中识别新发泄漏。阶段二研究泄漏的位置与数量，包括 RFLOMA 原有的定位评估和 SARLL 的多源并发仿真评估。两个阶段以 L-Town 管网和仿真情景为基础，共用部分水力产物。

## 研究流程

| 入口 | 研究内容和产物 |
| --- | --- |
| [datasets/](datasets/README.md) | L-Town 管网模型、2018–2019 基准观测、泄漏真值、无漏及有漏仿真情景和情景生成，以及[源数据转换](datasets/README.md#源数据转换)。保留 LeakDB、LeakG3PD 外部基准。 |
| [leak_detection/](leak_detection/) | RFLOMA 检测方法、分析 Notebook、在线检测指标、消融和模型迁移。[RFLOMA 复现与数据清单](documentation/reproducibility/RFLOMA复现与数据清单.md) · [方法与论文（本地）](leak_detection/documentation/RFLOMA方法与实验梳理.md) |
| [leak_localization/](leak_localization/) | 以 SARLL 为主的并发泄漏定位。阶段输入含管段簇、簇级灵敏度和情景压力差，阶段输出含定位明细、λ 扫描与汇总。 |
| [experimental_results/](experimental_results/) | [检测实验数据](experimental_results/leak_detection/README.md)包括压力差、修正压力差和 AB/C 泵模型。[定位实验数据](experimental_results/leak_localization/README.md)包括 RFLOMA 管段模板、灵敏度矩阵和 SARLL 聚类结果。 |
| [documentation/](documentation/) | [课题总览与开题](documentation/study_overview/)、[定位研究](documentation/leak_localization/)、[相关工作](documentation/related_work/)和[复现维护](documentation/reproducibility/)。 |

RFLOMA 的识别结果包含检测时刻和对应的传感器压力，原定位评估按这些时刻计算管段概率和泄漏重心。SARLL 使用多漏仿真情景、共享灵敏度矩阵和簇映射独立评估。

两个阶段的实验入口直接放在各自的 `methods/` 下。早期脚本、Notebook 和原型按阶段归档在 `leak_detection/history/` 和 `leak_localization/history/`。

| 阶段 | 代码与说明 | Notebook |
| --- | --- | --- |
| 泄漏检测 | [命令行入口](leak_detection/methods/__main__.py) · [RFLOMA 实验手册](leak_detection/methods/目录结构与复现说明.md) | [检测与评分](leak_detection/methods/experiment.ipynb) · [论文图表](leak_detection/methods/paper_figures.ipynb) |
| 泄漏定位 | [SARLL 实验](leak_localization/methods/sarll/experiment.py) · [定位数据说明](experimental_results/leak_localization/README.md) | [管段聚类](leak_localization/methods/clustering.ipynb) · [并发泄漏定位](leak_localization/methods/experiment.ipynb) |

RFLOMA 当前论文源稿和冻结投稿包在 `leak_detection/documentation/manuscript/asce_jwrpm/`，早期论文和草稿在 `leak_detection/history/documentation/`。

## 管网模型命名

`datasets/l_town/network_models/` 中的 `L-TOWN_v2_Model.inp` 保留原标称模型的水箱水位自动启停规则；`L-TOWN_v2_Model_PumpOff.inp` 保留相同拓扑及水力参数，但 PUMP_1 初始关闭且移除自动启停规则。原标称模型文件名保持不变；仅关闭水泵对照模型由 `L-TOWN_v2_Model_2.inp` 重命名，模型内容未改动。`L-TOWN_v2_Real.inp` 的名称保持不变。本地旧数据根中的关闭水泵对照模型需同步使用新文件名。

## 运行与复现

公共 L-Town 元数据位于 [datasets/l_town/metadata.py](datasets/l_town/metadata.py)，年度泄漏事件在首次访问时从原有两份 YAML 配置按需加载；泵响应模型与压力特征工作流位于 [dynamic_hydraulic_feature_correction](leak_detection/methods/dynamic_hydraulic_feature_correction/)；两年压力拼接由该工作流负责，漏量真值合并位于 [datasets/data_preprocessing/leakage_truth.py](datasets/data_preprocessing/leakage_truth.py)。传感器顺序和跨年事件口径保持不变。

[pyproject.toml](pyproject.toml) 将仓库根目录映射为 Python 包 `wdn_ld`，各阶段目录作为其子包（如 `wdn_ld.leak_detection.methods`、`wdn_ld.datasets.*`、`wdn_ld.leak_localization.methods.sarll`），命令行和 Notebook 使用同一套导入路径。在仓库根目录使用 Python 3.9 或 3.10 安装可编辑包。运行 Notebook 时使用 `python -m pip install -e ".[notebooks]"`，再选择该环境的内核。

~~~powershell
python -m pip install -e .
python -m wdn_ld.leak_detection.methods --help
python -m wdn_ld.leak_detection.methods run all
~~~

- `python -m wdn_ld.leak_detection.methods prepare` 拼接年度压力特征与真值。`python -m wdn_ld.leak_detection.methods dhfc` 从年度仿真和泵模型重算压力特征并拼接输入。
- `python -m wdn_ld.leak_detection.methods sfli baseline` 生成 AB/C 识别包。`python -m wdn_ld.leak_detection.methods localization-evaluation baseline` 读取同一运行编号的告警压力，输出定位明细和检测评分。用 `2019`、`transfer` 或 `all` 切换实验。
- `python -m wdn_ld.leak_detection.methods ablation` 运行主稿四组消融。`python -m wdn_ld.leak_detection.methods report --from-localization` 可从历史定位明细重建评分。`report --run` 汇总当前运行的评分。
- `python -m wdn_ld.leak_detection.methods generate-annual --all` 从两份年度泄漏配置和 Model/Real INP 生成八组年度水力数据。可用 `--dry-run` 查看计划；使用独立的 `WDN_RUN_ID`，不覆盖历史数据。详见[年度数据生成](datasets/README.md#年度数据生成)。
- `python -m wdn_ld.datasets.l_town.scenario_generation.simulation.annual --config pump_calibration_C.yalm` 生成 AB 区泄漏场景。将配置换为 `pump_calibration_AB.yalm` 即可生成 C 区泄漏场景。详见[水泵响应校准场景](datasets/README.md#水泵响应校准场景)。
- `python -m wdn_ld.datasets.l_town.scenario_generation.simulation.annual --config strong_weak_leak_masking.yalm` 复现 p461 强漏遮蔽 p427 弱漏的[双漏场景](datasets/README.md#强漏遮蔽弱漏)。
- `python -m wdn_ld.leak_detection.methods simulate --all --dry-run` 和 `python -m wdn_ld.leak_detection.methods simulate-multiple --all --dry-run` 分别预览 1,514 个单漏和 4,005 个多漏样本。详见[单漏和多漏批量复现](datasets/README.md#单漏和多漏批量复现)。
- `python -m wdn_ld.leak_detection.methods simulate --pipe p100 --type abrupt` 生成突发单管场景。`--full-nodes` 导出全节点压力。新情景存放在 `datasets/l_town/simulated_scenarios/runs/<run_id>/`。
- `python -m wdn_ld.leak_detection.methods sarll --lambda 0.05 --min-leaks 1` 对一档 λ 评估 1–5 漏情景。`python -m wdn_ld.leak_detection.methods sarll-report` 汇总历史结果，传入 `--input leak_localization/analysis_outputs/runs/<run_id>/sarll` 可指定新运行。

[源测量缓存](datasets/README.md#源数据转换)与场景同名，直接保存在 `datasets/data_preprocessing/`。压力差表和泵模型直接保存在 `experimental_results/leak_detection/`。相同输出根下各运行编号共用这些文件，分开保存时请设置不同的 `WDN_RUN_ROOT`。

`WDN_RUN_ID` 默认为 `local`。在 PowerShell 执行 `$env:WDN_RUN_ID = "ltown-2019-reproduction"` 可将同一实验的阶段文件和共享文件归到相同运行编号。`WDN_RUN_ROOT` 可将这套运行目录结构写到另一个位置。`WDN_DATA_ROOT` 可指向同结构的外部 `datasets/`，其中应有 `l_town/network_models`、`l_town/benchmark_observations` 与 `l_town/simulated_scenarios`。相对路径以仓库根解析。

检测缓存位于 `leak_detection/cache/`。`prepare` 和 `dhfc` 合并两年的漏量真值，`sfli` 将两区告警写入 `detection_to_localization/<run_id>/`。RFLOMA 定位评估读取同一运行编号的告警和 `experimental_results/leak_localization/sensor_sort.pickle`。

定位缓存位于 `leak_localization/cache/`。单漏压力差和漏量用于计算灵敏度，多漏压力差和漏量用于 SARLL 并发定位。详见[定位文件及重建方法](experimental_results/leak_localization/README.md)。

Git 忽略两阶段的缓存、实验数据，以及 `datasets/history/`、`leak_detection/history/`、`leak_localization/history/` 三个本地归档目录。安装和运行现行代码无需这些归档。复现早期实验时，需另行准备对应文件。

## 维护

[迁移与维护说明](documentation/reproducibility/迁移与维护说明.md)记录详细读写归属、历史结果位置和文件台账。[原目录盘点](documentation/reproducibility/原目录盘点.md)保留迁移前的盘点口径。
