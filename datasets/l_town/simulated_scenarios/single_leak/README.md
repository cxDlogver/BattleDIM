# 单管道泄漏样本

`single_leak` 用于比较不同管道泄漏时各传感器的压力响应。将每个样本与无漏基线按时间对齐，可计算压降并构建管道与传感器的灵敏度矩阵。

本目录在 Git 中只保留本说明。管道与泄漏类型由[样本清单](../../scenario_generation/configuration/single_leak_cases.csv)确定，管网、测点和时间范围见[单漏配置](../../scenario_generation/configuration/single_leak_configuration.yalm)。

| 类型 | 样本数 | 目录示例 |
| --- | ---: | --- |
| 渐进式 `incipient` | 905 | `p100_incipient/` |
| 突发式 `abrupt` | 609 | `p100_abrupt/` |

每个样本只在一根管道上设置一个直径 0.02 m 的漏口。仿真从 2018-01-01 00:00 至 2018-01-13 23:45，每 5 分钟采样，共 3,742 个时点。

## 本地复现

在仓库根目录使用 Python 3.9 或 3.10。以下 PowerShell 命令先预览完整清单，再生成 `p100` 的两种样本。

```powershell
python -m pip install -e .
$env:WDN_RUN_ID = "single-replay"
python -m wdn_ld.leak_detection.methods simulate --all --dry-run
python -m wdn_ld.leak_detection.methods simulate --pipe p100 --type both
```

按清单生成全部 1,514 个样本时，测量和泄漏文件约占 9.1 GiB。可用 `--workers` 设置并行进程数，同一运行编号下会跳过校验通过的样本。

```powershell
python -m wdn_ld.leak_detection.methods simulate --all --workers 2
```

默认输出在 `datasets/l_town/simulated_scenarios/runs/single-replay/single_leak/<管道>_<类型>/`。每个样本含 `Measurements.xlsx`、`Measurements.pickle`、`Leak_<管道>.xlsx`、生效配置 `configuration.yalm` 和校验清单 `manifest.json`。更改输出磁盘及读取方式见[数据集指南](../../../README.md#输出与读取)。

灵敏度计算读取这些样本与 2018 无漏基线，在 `leak_localization/cache/` 下保存 `pipe_leak_pressures.pickle` 和 `pipe_leak_demands.pickle`，再生成传感器与管段的灵敏度矩阵。数据依赖及重建方法见[定位实验数据](../../../../experimental_results/leak_localization/README.md)。
