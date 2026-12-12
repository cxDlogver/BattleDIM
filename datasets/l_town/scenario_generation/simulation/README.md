# 年度水力数据生成

## 输入和入口

- `annual.py`：统一的配置驱动水力仿真，支持年度及短期、无漏及有漏工况。
- `generate_annual.py`：按年度、管网和泄漏条件组织八组场景。
- `../configuration/dataset_configuration_historical.yalm`：2018 年 14 条泄漏事件。
- `../configuration/dataset_configuration_evaluation.yalm`：2019 年 23 条泄漏事件（包括年初延续事件）。
- 两种管网仍使用 `L-TOWN_v2_Model.inp` 和 `L-TOWN_v2_Real.inp`。Real 模型需要通过本地数据目录取得。

在仓库根目录安装 `python -m pip install -e .`，使用 PowerShell：

```powershell
$env:WDN_RUN_ID = "annual-rebuild"
python -m wdn_ld generate-annual --all --dry-run
python -m wdn_ld generate-annual --all

# 指定年度、模型、工况
python -m wdn_ld.simulation.generate_annual --year 2018 --network Model --condition no-leak
# 或使用原配置生成短期无漏基线（默认13天）
python -m wdn_ld generate-annual --config dataset_configuration.yalm --scenario full_node_incipient/no
```

上述完整生成与子集生成示例需使用不同运行编号，以免同一场景重复输出。自定义模式支持 `--full-nodes`，并兼容旧环境变量 `WDN_BASELINE_CONFIG`、`WDN_BASELINE_SCENARIO`。不指定年度或配置时，不会默认启动耗时仿真。

## 产物与后续交接

年度配置映射由 `wdn_ld.benchmark.ANNUAL_CONFIGS` 统一维护，检测评价的事件列表也来自相同配置。两年特征拼接由 `wdn_ld.data_preprocessing.assemble` 执行。

`datasets/l_town/simulated_scenarios/runs/<run_id>/` 下生成：

| Model | Real |
| --- | --- |
| leak_dataset_2018 | real_dataset_2018 |
| no_leak_dataset_2018 | real_no_dataset_2018 |
| leak_dataset_2019 | real_dataset_2019 |
| no_leak_dataset_2019 | real_no_dataset_2019 |

每组含 `Measurements.xlsx`（压力、需求、流量、水位、泄漏量五张表）、`Leakages/Leak_<pipe>.xlsx`（有漏场景）、实际生效的 `configuration.yalm` 和 `manifest.json`（输入模型与输出文件 SHA-256、时间步、样本数、事件数等）。生成器拒绝覆盖已有运行结果；仿真失败不发布部分目录。完整年度按原配置的 5 分钟时间步预期 105120 个时间点。生成流程不修改原始 INP、历史缓存或 benchmark 真值。

同一运行编号下执行 `python -m wdn_ld dhfc` 时，数据加载器优先读取本次显式生成的场景工作簿并更新运行缓存；未生成的场景沿用已有缓存或历史工作簿。年度水力生成不是 `prepare` 或 `dhfc` 的隐式副作用。DHFC 仍需要已有的水泵模型/校准数据，后续评分仍需要独立 benchmark 真值。本入口按当前配置重新模拟，尚未证明与历史八组缓存数值等同。

## 清理历史实现

删除的 `baseline.py` 已归并到配置驱动的 `annual.py`。三个历史 Notebook 不再维护：`unfiled-experiment.ipynb` 为早期生成器原型；`dataset.ipynb` 为探索性绘图、STL 分解和压力/流量差分析；`dataset_generator.ipynb` 为随机 DMA 泄漏原型，现行对应 `dma_scenarios.py`。旧原型泄漏程度为随机 5%–25%（现行 DMA 脚本为固定 10%），随机时刻、14 天分段和管网状态保存等历史细节仍可在 Git 删除前版本查看；未改变现行 DMA 实验参数。
