# WDN_LD 复杂城市供水管网多源并发泄漏检测与定位

阶段一采用 RFLOMA 从水力观测中识别新发泄漏。阶段二研究泄漏的位置与数量，包括 RFLOMA 原有的定位评估和 SARLL 的多源并发仿真评估。两个阶段以 L-Town 管网和仿真情景为基础，共用部分水力产物。

## 研究流程

| 入口 | 研究内容和产物 |
| --- | --- |
| [datasets/](datasets/) | L-Town 管网模型、2018–2019 基准观测、泄漏真值、无漏及有漏仿真情景和情景生成。保留 LeakDB、LeakG3PD 外部基准。 |
| [leak_detection/](leak_detection/) | RFLOMA 检测方法、分析 Notebook、年度压力特征、在线检测指标、消融和模型迁移。[RFLOMA 复现与数据清单](documentation/reproducibility/RFLOMA复现与数据清单.md) · [方法与论文（本地）](leak_detection/documentation/RFLOMA方法与实验梳理.md) |
| [leak_localization/](leak_localization/) | 以 SARLL 为主的并发泄漏定位。阶段输入含管段簇、簇级灵敏度和情景压力差，阶段输出含定位明细、λ 扫描与汇总。 |
| [experimental_results/](experimental_results/) | 两阶段共同使用的 2018 无漏基线、灵敏度矩阵、AB/C 水泵模型、多漏缓存，及 RFLOMA 向原定位评估提供的告警与压力特征。 |
| [documentation/](documentation/) | [课题总览与开题](documentation/study_overview/)、[定位研究](documentation/leak_localization/)、[相关工作](documentation/related_work/)和[复现维护](documentation/reproducibility/)。 |

RFLOMA 的识别结果包含检测时刻和对应的传感器压力，原定位评估按这些时刻计算管段概率和泄漏重心。SARLL 使用多漏仿真情景、共享灵敏度矩阵和簇映射独立评估。

各阶段的代码和活跃 Notebook 统一放在 `methods/` 中，早期脚本、Notebook 与原型放在同阶段的 `methods/history/`。RFLOMA 当前论文源稿和冻结投稿包在 `leak_detection/documentation/manuscript/asce_jwrpm/`，早期论文和草稿在 `leak_detection/documentation/history/`。

## 管网模型命名

`datasets/l_town/network_models/` 中的 `L-TOWN_v2_Model.inp` 保留原标称模型的水箱水位自动启停规则；`L-TOWN_v2_Model_PumpOff.inp` 保留相同拓扑及水力参数，但 PUMP_1 初始关闭且移除自动启停规则。原标称模型文件名保持不变；仅关闭水泵对照模型由 `L-TOWN_v2_Model_2.inp` 重命名，模型内容未改动。`L-TOWN_v2_Real.inp` 的名称保持不变。本地旧数据根中的关闭水泵对照模型需同步使用新文件名。

## 运行与复现

公共基准定义位于 `leak_detection/methods/wdn_ld/benchmark.py`，年度泄漏事件从原有两份 YAML 配置提取；两年压力与漏量真值的拼接位于 `data_preprocessing/assemble.py`。传感器顺序和跨年事件口径保持不变。

在仓库根目录使用 Python 3.9 或 3.10 安装可编辑包。Notebook 可使用 `python -m pip install -e ".[notebooks]"`。

~~~powershell
python -m pip install -e .
python -m wdn_ld --help
python -m wdn_ld run all
~~~

- `python -m wdn_ld prepare` 拼接归档年度压力特征与真值。`python -m wdn_ld dhfc` 从年度仿真和泵模型重算压力特征并拼接输入。
- `python -m wdn_ld sfli baseline` 生成 AB/C 识别包。`python -m wdn_ld localization-evaluation baseline` 读取同一运行编号的告警压力，输出定位明细和检测评分。用 `2019`、`transfer` 或 `all` 切换实验。
- `python -m wdn_ld ablation` 运行主稿四组消融。`python -m wdn_ld report --from-localization` 可从历史定位明细重建评分。`report --run` 汇总当前运行的评分。
- `python -m wdn_ld generate-annual --all` 从两份年度泄漏配置和 Model/Real INP 生成八组年度水力数据。可用 `--dry-run` 查看计划；使用独立的 `WDN_RUN_ID`，不覆盖历史数据。详见[年度数据生成](datasets/l_town/scenario_generation/simulation/README.md)。
- `python -m wdn_ld simulate --pipe p100 --type abrupt` 生成突发单管场景。`--full-nodes` 导出全节点压力。新情景存放在 `datasets/l_town/simulated_scenarios/runs/<run_id>/`。
- `python -m wdn_ld sarll --lambda 0.05 --min-leaks 1` 对一档 λ 评估 1–5 漏情景。`python -m wdn_ld sarll-report` 汇总历史结果，传入 `--input leak_localization/analysis_outputs/runs/<run_id>/sarll` 可指定新运行。

`WDN_RUN_ID` 默认为 `local`。在 PowerShell 执行 `$env:WDN_RUN_ID = "ltown-2019-reproduction"` 可将同一实验的阶段文件和共享文件归到相同运行编号。`WDN_RUN_ROOT` 可将这套运行目录结构写到另一个位置。`WDN_DATA_ROOT` 可指向同结构的外部 `datasets/`，其中应有 `l_town/network_models`、`l_town/benchmark_observations` 与 `l_town/simulated_scenarios`。相对路径以仓库根解析。

历史基线按只读输入使用。新运行优先读同一运行已经写入的产物，再读历史数据。数据和本地研究材料由 `.gitignore` 管理，新的 Git 克隆需要单独取得数据。

## 维护

[迁移与维护说明](documentation/reproducibility/迁移与维护说明.md)记录详细读写归属、历史结果位置和文件台账。[原目录盘点](documentation/reproducibility/原目录盘点.md)保留迁移前的盘点口径。
