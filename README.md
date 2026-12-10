# WDN_LD 复杂城市供水管网多源并发泄漏检测与定位

阶段一采用 RFLOMA 从水力观测中识别新发泄漏。阶段二研究泄漏的位置与数量，包括 RFLOMA 原有的定位评估和 SARLL 的多源并发仿真评估。两个阶段以 L-Town 管网和仿真情景为基础，共用部分水力产物。

## 研究流程

| 入口 | 研究内容和产物 |
| --- | --- |
| [datasets/](datasets/) | L-Town 管网模型、2018–2019 基准观测、泄漏真值、无漏及有漏仿真情景和情景生成。保留 LeakDB、LeakG3PD 外部基准。 |
| [leak_detection/](leak_detection/) | RFLOMA 检测方法和分析 Notebook。阶段输入含年度压力及修正特征，阶段输出含在线检测指标、消融、模型迁移及图表。 |
| [leak_localization/](leak_localization/) | 以 SARLL 为主的并发泄漏定位。阶段输入含管段簇、簇级灵敏度和情景压力差，阶段输出含定位明细、λ 扫描与汇总。 |
| [experimental_results/](experimental_results/) | 两阶段共同使用的 2018 无漏基线、灵敏度矩阵、AB/C 水泵模型、多漏缓存，及 RFLOMA 向原定位评估提供的告警与压力特征。 |
| [documentation/](documentation/) | [课题总览与开题](documentation/study_overview/)、[检测研究与 RFLOMA 投稿](documentation/leak_detection/)、[定位研究](documentation/leak_localization/)、[相关工作](documentation/related_work/)和[复现维护](documentation/reproducibility/)。 |

RFLOMA 的识别结果包含检测时刻和对应的传感器压力，原定位评估按这些时刻计算管段概率和泄漏重心。SARLL 使用多漏仿真情景、共享灵敏度矩阵和簇映射独立评估。

## 运行与复现

在仓库根目录使用 Python 3.9 或 3.10 安装可编辑包。Notebook 可使用 `python -m pip install -e ".[notebooks]"`。

~~~powershell
python -m pip install -e .
python -m wdn_ld.simulation.single_leak --pipe p100
python -m wdn_ld.rfloma.experiment --help
python -m wdn_ld.sarll.experiment --help
python -m wdn_ld.sarll.report
~~~

- `python -m wdn_ld.rfloma.experiment 2019` 执行 2019 基准实验。RFLOMA 的识别结果包写到 `experimental_results/runs/<run_id>/detection_to_localization/`，定位明细写到 `leak_localization/analysis_outputs/`，在线检测指标写到 `leak_detection/analysis_outputs/`。
- `python -m wdn_ld.sarll.experiment --lambda 0.05 --min-leaks 1` 对一档 λ 评估 1–5 漏情景。报告默认读取 `leak_localization/analysis_outputs/historical/sarll/`，指定新运行时可传入 `--input leak_localization/analysis_outputs/runs/<run_id>/sarll`。
- 单管仿真默认导出配置传感器的压力。`--type abrupt` 选择突发场景，`--full-nodes` 导出全节点压力。新情景存放在 `datasets/l_town/simulated_scenarios/runs/<run_id>/`。

`WDN_RUN_ID` 默认为 `local`。在 PowerShell 执行 `$env:WDN_RUN_ID = "ltown-2019-reproduction"` 可将同一实验的阶段文件和共享文件归到相同运行编号。`WDN_RUN_ROOT` 可将这套运行目录结构写到另一个位置。`WDN_DATA_ROOT` 可指向同结构的外部 `datasets/`，其中应有 `l_town/network_models`、`l_town/benchmark_observations` 与 `l_town/simulated_scenarios`。相对路径以仓库根解析。

历史基线按只读输入使用。新运行优先读同一运行已经写入的产物，再读历史数据。数据和本地研究材料由 `.gitignore` 管理，新的 Git 克隆需要单独取得数据。

## 维护

[迁移与维护说明](documentation/reproducibility/迁移与维护说明.md)记录详细读写归属、历史结果位置和文件台账。[原目录盘点](documentation/reproducibility/原目录盘点.md)保留迁移前的盘点口径。
