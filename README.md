# WDN_LD 供水管网泄漏检测与定位

基于 BattLeDIM / L-Town，复现 RFLOMA 在线泄漏检测与定位实验，开展 SARLL 多源并发泄漏分析。本地工作区已纳入原「研二上」的实验数据、结果、论文和开题资料。

## 目录入口

| 路径 | 内容 |
| --- | --- |
| [wdn_ld/](wdn_ld/) | 仿真生成、RFLOMA 在线检测与定位、SARLL 聚类和并发泄漏实验 |
| [configs/battledim/](configs/battledim/) | L-Town 模型参数与仿真配置，保留上游基线配置 |
| [notebooks/](notebooks/) | RFLOMA、SARLL 和早期实验的分析笔记本 |
| [data/battledim/](data/battledim/) | networks 管网、raw 基准输入、simulated 情景库、processed 修正和灵敏度数据 |
| [data/benchmarks/](data/benchmarks/) | LeakDB、LeakG3PD 的第三方基准材料、生成器与许可证 |
| [RFLOMA 历史结果](results/historical/rfloma/) | 在线检测、消融与模型迁移结果 |
| [SARLL 历史结果](results/historical/sarll/) | 九档 λ 明细、900 行汇总与报告 |
| [writing/](writing/) | [开题与答辩](writing/proposal/)、[ASCE 投稿准备稿](writing/manuscripts/rfloma/asce/)、[历次稿件](writing/manuscripts/rfloma/versions/)、[方法笔记](writing/methods/)与[课程材料](writing/coursework/) |
| [references/](references/) · [templates/](templates/) | 文献 PDF、阅读笔记、文献库附件、LaTeX 与开题模板 |
| [archive/](archive/) · [docs/](docs/) | 早期实验、稿件旧包、上游快照和迁移记录 |

## 运行

在仓库根目录使用 Python 3.9 或 3.10。迁移验收使用 Python 3.9.13、WNTR 1.2.0 和 scikit-learn 1.0.2。

~~~powershell
python -m pip install -e .
python -m wdn_ld.simulation.single_leak --pipe p100
python -m wdn_ld.rfloma.experiment --help
python -m wdn_ld.sarll.experiment --help
python -m wdn_ld.sarll.report
~~~

单管仿真默认使用配置中的压力传感器。`--full-nodes` 可导出全部 junction 压力，`--type abrupt` 选择突发场景。图表 Notebook 依赖可通过 `python -m pip install -e ".[notebooks]"` 安装。

新实验默认写入 `results/runs/local/`。独立复现实验可在同一个 PowerShell 终端设置 `$env:WDN_RUN_ROOT = "results/runs/2026-12-10-example"`。`WDN_DATA_ROOT` 可指向另一处具有 `battledim/networks`、`battledim/processed` 和 `battledim/simulated` 结构的数据根。相对路径以仓库根解析。

RFLOMA 可用 `python -m wdn_ld.rfloma.experiment 2019` 运行年度检测。SARLL 可用 `python -m wdn_ld.sarll.experiment --lambda 0.05 --min-leaks 1` 运行一档 λ 的 1–5 漏仿真数据评估。`sarll.report` 默认读取历史结果，`--input results/runs/<run_id>/sarll` 可汇总指定的新运行。

## 维护

- 原始数据、历史仿真与审核结果均按只读输入使用。大批量数据通过 NTFS 同盘迁移，已在核验仓库文件后移除原数据路径。编辑历史输入前先另存副本，新结果写入独立运行目录。
- `.gitignore` 将重数据、历史运行和本地文档留在当前工作区。新的 Git 克隆需要另行获取数据。加入 Git 前核对文件体积、数据许可和材料隐私。
- 新增实验记录应随运行目录保存，记录模型版本、输入情景、参数、代码版本、单位和输出图表。稿件提交包保留主稿、补充材料与图件的同版快照。

原路径、迁入方式、清理台账及重复项保留位置见 [迁移与维护说明](docs/迁移与维护说明.md)。原始盘点见 [原目录盘点](docs/原目录盘点.md)。
