# 多管道并发泄漏样本

`multiple_leak` 用于评估不同泄漏数量下的管道定位与数量识别效果。清单同时包含单管对照和 2 至 5 根管道并发泄漏的样本。

本目录在 Git 中只保留本说明。[样本清单](../../scenario_generation/configuration/multiple_leak_cases.csv)记录编号、类型、时间方案和管道顺序。[多漏配置](../../scenario_generation/configuration/multiple_leak_configuration.yalm)中的 `profiles` 定义各方案参数。

| 时间方案 | 类型 | 样本数 | 漏口直径 | 每个样本的时点数 |
| --- | --- | ---: | ---: | ---: |
| `1d` | 渐进式 | 2,005 | 0.01 m | 288 |
| `14d` | 渐进式 | 1,000 | 0.02 m | 4,030 |
| `14d` | 突发式 | 1,000 | 0.02 m | 4,030 |

所有样本每 5 分钟采样一次。`14d` 渐进式样本中，峰值和结束时间按清单里的管道顺序依次推迟 5 分钟，因此复现时应保留原列顺序。

## 本地复现

在仓库根目录使用 Python 3.9 或 3.10。以下 PowerShell 命令预览完整清单，再生成编号为 0 的三管渐进式和突发式样本。按清单复现无需灵敏度缓存。

```powershell
python -m pip install -e .
$env:WDN_RUN_ID = "multi-replay"
python -m wdn_ld.datasets.l_town.scenario_generation.simulation.multiple_leak --all --dry-run
python -m wdn_ld.datasets.l_town.scenario_generation.simulation.multiple_leak --all --count 3 --id 0 --type both
```

`--count` 表示泄漏管道数，`--id` 在每种管道数量和泄漏类型下分别编号。按清单生成全部 4,005 个样本时，测量和泄漏文件约占 14.4 GiB。再次使用同一运行编号会跳过校验通过的样本。

```powershell
python -m wdn_ld.datasets.l_town.scenario_generation.simulation.multiple_leak --all --workers 2
```

默认输出在 `datasets/l_town/simulated_scenarios/runs/multi-replay/multiple_leak/`。上述两个样本分别写入 `3/0/` 和 `3_abrupt/0/`。每个目录含 `Measurements.xlsx`、`Measurements.pickle`、各管道的 `Leak_<管道>.xlsx`、生效配置 `configuration.yalm` 和校验清单 `manifest.json`。生成新组合的方法见[随机抽样](../../../README.md#随机抽样)。

SARLL 汇总这些样本与 2018 无漏基线，在 `leak_localization/cache/` 下保存 `multiple_leak_pressures.pickle` 和 `multiple_leak_demands.pickle`，分别用于读取多漏压力差和漏量真值。数据依赖及重建方法见[定位实验数据](../../../../experimental_results/leak_localization/README.md)。
