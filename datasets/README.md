# 数据集与水力仿真复现

`datasets/` 提供 L-Town 泄漏检测与定位实验的输入、仿真代码和场景数据。RFLOMA 用年度有漏与无漏工况的压力差检测泄漏，用基准漏量评价结果。单漏响应可用于构建灵敏度矩阵，SARLL 结合该矩阵和多漏样本评估泄漏位置与数量。

[目录与输入](#目录与输入) · [13 组仿真数据](#13-组仿真数据) · [生成代码](#生成代码) · [运行与复现](#运行与复现) · [输出与读取](#输出与读取)

## 目录与输入

```text
datasets/
├── external_benchmarks/          外部基准与配套工具
│   ├── leakdb/
│   └── leakg3pd/
└── l_town/
    ├── network_models/           管网拓扑、用水模式和水泵控制规则
    ├── benchmark_observations/   基准观测与评价依据
    │   └── leakage_ground_truth/ 年度逐管泄漏流量
    ├── scenario_generation/      仿真方法与参数
    │   ├── configuration/        场景配置和样本清单
    │   └── simulation/           命令入口与水力计算
    └── simulated_scenarios/      各场景的测量数据
        └── runs/<run_id>/        运行时创建，存放新生成的场景
```

各处的 `history/` 仅用于归档。下文的 L-Town 数据路径均相对于 `datasets/l_town/`。配置文件使用 YAML 语法，项目中的实际扩展名为 `.yalm`。

### 管网模型

| `network_models/` 中的文件 | 用途 |
| --- | --- |
| [L-TOWN_v2_Model.inp](l_town/network_models/L-TOWN_v2_Model.inp) | 标称管网。水泵 `PUMP_1` 随水箱 `T1` 水位自动启停。用于年度主实验、泵响应校准和单漏、多漏仿真。 |
| `L-TOWN_v2_Real.inp` | L-Town 的 Real 管网模型，用于生成迁移实验的有漏与无漏场景。Real 仍是仿真模型。 |
| [L-TOWN_v2_Model_PumpOff.inp](l_town/network_models/L-TOWN_v2_Model_PumpOff.inp) | 关闭水泵的对照模型，保留标称管网的拓扑与水力参数，移除水泵自动启停规则。 |

`upstream_snapshot/L-TOWN_v2_Real.inp` 是 Git LFS 指针。运行 Real 场景需要在 `network_models/` 直属目录放置完整的 INP 文件。

### 基准观测与泄漏真值

`benchmark_observations/` 中两个工作簿各覆盖一年，每 5 分钟记录一次，共 105,120 个时点。两者均含 33 个压力测点、82 个用水量测点、3 个流量测点和 1 个水箱水位测点。

| 文件 | 含义与用途 |
| --- | --- |
| `2018_real_leak.xlsx` | 2018 年基准观测，另含泄漏需水量表，可用于核对漏量曲线。 |
| `2019_SCADA.xlsx` | 2019 年 SCADA 基准观测，用于对照压力、用水量、流量和水位。 |
| `leakage_ground_truth/2018_leak_demand.csv` | 2018 年 14 根管道的逐时点漏量。 |
| `leakage_ground_truth/2019_leak_demand.csv` | 2019 年 23 根管道的逐时点漏量，供 2019 单年评分和两年合并评分使用。 |

[benchmark.py](../leak_detection/methods/wdn_ld/benchmark.py) 从年度配置读取泄漏管道和起止时间，将 4 起跨年延续的泄漏合并，得到 33 起连续事件。[assemble.py](../leak_detection/methods/wdn_ld/data_preprocessing/assemble.py) 按时间拼接两份 CSV，将当年缺少的管道列补零，生成评价用的 `leak_demands.csv`。重新仿真只生成场景数据，评分仍使用独立的基准真值。

### 外部基准

`external_benchmarks/leakdb/` 提供多管网泄漏样例、生成器、检测算法和 MATLAB 评分工具。`external_benchmarks/leakg3pd/` 提供 Python 生成器、管网和用水模式。两者各有独立的 `README.md`，可用于跨管网对照，运行下述 L-Town 命令无需加载它们。

## 13 组仿真数据

`simulated_scenarios/` 下有 8 组年度数据和 5 组专项数据。目录名也是生成命令使用的场景名。以下数量和采样长度按配置与样本清单统计，时间步均为 5 分钟。

### 年度场景

同一年、同一管网的有漏与无漏数据配对使用。无漏工况提供基线，二者按时间对齐后可计算压降与水泵流量差。每组按 5 分钟时间步生成 105,120 个时点。

| 年份 | 管网 | 有漏场景 | 无漏基线 | 实验用途 |
| --- | --- | --- | --- | --- |
| 2018 | Model | `leak_dataset_2018` | `no_leak_dataset_2018` | 主实验。无漏基线还用于泵响应校准和定位分析。 |
| 2019 | Model | `leak_dataset_2019` | `no_leak_dataset_2019` | 2019 单年实验及两年连续检测。 |
| 2018 | Real | `real_dataset_2018` | `real_no_dataset_2018` | 迁移实验的 2018 年压力特征。 |
| 2019 | Real | `real_dataset_2019` | `real_no_dataset_2019` | 迁移实验的 2019 年压力特征。 |

### 专项场景

| 场景 | 数据内容 | 实验用途 |
| --- | --- | --- |
| `PUMP_DMA_AB` | AB 区的 `p232`、`p461` 各注入一个直径 0.50 m 的渐进漏口。 | 与 2018 无漏基线配对，为水泵流量与压力响应的随机森林回归提供校准数据。 |
| `PUMP_DMA_C` | C 区的 `p257` 注入一个直径 0.02 m 的渐进漏口。 | 提供 C 区泄漏工况下的泵流量差和传感器压差。 |
| `strong_weak_leak_masking` | 强漏 `p461` 和弱漏 `p427` 的泄漏时段重叠。 | 观察压力校正前后，弱漏信号能否从强漏影响中识别出来。 |
| [`single_leak`](l_town/simulated_scenarios/single_leak/README.md) | 每个样本仅一根管道泄漏。905 个渐进式、609 个突发式，共 1,514 个样本。 | 比较不同管道泄漏时各传感器的响应，构建管道与传感器的灵敏度矩阵。 |
| [`multiple_leak`](l_town/simulated_scenarios/multiple_leak/README.md) | 每个样本有 1 至 5 根泄漏管道。3,005 个渐进式、1,000 个突发式，共 4,005 个样本。 | 在相同评价流程下比较单漏与并发泄漏的定位误差和数量识别效果。 |

## 生成代码

[simulation/](l_town/scenario_generation/simulation/) 对应 Python 包 `wdn_ld.simulation`。所有场景共用 `annual.py` 的水力计算，入口脚本负责确定本次运行的管网、泄漏事件与样本范围。

| 文件 | 职责 |
| --- | --- |
| [annual.py](l_town/scenario_generation/simulation/annual.py) | 读取 INP 和配置，校验时间步，注入泄漏，调用 WNTR 执行压力驱动需水量仿真，写出结果。 |
| [generate_annual.py](l_town/scenario_generation/simulation/generate_annual.py) | 按年份、管网及有漏或无漏条件组合年度任务，也解析 `--config` 指定的自定义场景。 |
| [single_leak.py](l_town/scenario_generation/simulation/single_leak.py) | 从单漏清单或 `--pipe` 参数选取管道，可导出全部用水节点的压力。 |
| [multiple_leak.py](l_town/scenario_generation/simulation/multiple_leak.py) | 按清单选择并发样本，或根据灵敏度矩阵和随机种子生成新组合。 |
| [batch_simulation.py](l_town/scenario_generation/simulation/batch_simulation.py) | 将清单行转换为仿真参数，校验已有输出，调度单漏和多漏任务。 |
| `__init__.py` | 标识 Python 包。 |

[configuration/](l_town/scenario_generation/configuration/) 中的配置文件指定管网、时间范围、传感器与泄漏参数。手动指定事件时，`leakages` 每条记录依次填写管道、开始时间、结束时间、漏口直径（米）、类型和峰值时间。`incipient` 表示渐进式，`abrupt` 表示突发式，突发式的峰值时间等于开始时间。

## 运行与复现

下列 PowerShell 命令均在仓库根目录运行。使用 Python 3.9 或 3.10，[pyproject.toml](../pyproject.toml) 指定了 WNTR 及其他依赖。首次运行可先预览一个只依赖标称模型的场景。

```powershell
python -m pip install -e .
$env:WDN_RUN_ID = "ltown-replay"
python -m wdn_ld generate-annual --year 2018 --network Model --condition no-leak --dry-run
```

为下方任一仿真命令添加 `--dry-run` 即可预览任务和输出位置。运行前检查预览中是否提示缺少模型或目标目录已存在。年度、PUMP 和双漏场景拒绝覆盖同名结果，重跑时更换 `WDN_RUN_ID`。需要在后续步骤共用数据时保持同一运行编号。

| 环境变量 | 作用 |
| --- | --- |
| `WDN_DATA_ROOT` | 输入数据根目录，默认为仓库的 `datasets/`。外部目录应直接包含 `l_town/`，生成配置仍从仓库读取。 |
| `WDN_RUN_ROOT` | 运行产物根目录，默认为仓库根。可指向空间充足的其他磁盘，须位于输入数据目录之外。 |
| `WDN_RUN_ID` | 区分不同实验，默认值为 `local`。 |

Real 管网和各场景下的 ~Leakages/Leak_*.xlsx~ 由 Git LFS 管理。基准工作簿、~Measurements.xlsx~ 和外部基准压缩包随普通 Git 文件提供。在已克隆的仓库根目录执行以下命令获取 LFS 文件。单漏和多漏目录只提供说明，按对应清单在本地生成样本。

```powershell
git lfs install --local
git lfs pull
```

### 年度数据生成

[2018 年配置](l_town/scenario_generation/configuration/dataset_configuration_historical.yalm) 和 [2019 年配置](l_town/scenario_generation/configuration/dataset_configuration_evaluation.yalm) 分别定义 14 和 23 条事件。年度入口根据 `--network` 选择管网，生成无漏工况时清空事件列表。

```powershell
python -m wdn_ld generate-annual --all --dry-run
python -m wdn_ld generate-annual --all
```

也可单独选择场景。第一条命令生成 2018 年标称管网的有漏、无漏两组数据。第二条命令使用 [dataset_configuration.yalm](l_town/scenario_generation/configuration/dataset_configuration.yalm) 生成 13 天无漏对照，`--full-nodes` 将压力输出扩展至全部用水节点。

```powershell
python -m wdn_ld generate-annual --year 2018 --network Model --condition both
python -m wdn_ld generate-annual --config dataset_configuration.yalm --scenario baseline_13d --full-nodes
```

### 水泵响应校准场景

[PUMP_DMA_AB.yalm](l_town/scenario_generation/configuration/PUMP_DMA_AB.yalm) 和 [PUMP_DMA_C.yalm](l_town/scenario_generation/configuration/PUMP_DMA_C.yalm) 均使用自动启停的标称模型。文件名中的区域表示泄漏注入位置。仿真覆盖 2018-01-01 00:00 至 2018-12-31 23:45，每组 105,118 个时点。

```powershell
python -m wdn_ld.simulation.annual --config PUMP_DMA_AB.yalm
python -m wdn_ld.simulation.annual --config PUMP_DMA_C.yalm
```

[dataset_configuration2.yalm](l_town/scenario_generation/configuration/dataset_configuration2.yalm) 也配置了 `p232` 和 `p461`。复现校准数据时使用上面的专用配置，以便输出目录名与检测模块读取的名称一致。

### 强漏遮蔽弱漏

[strong_weak_leak_masking.yalm](l_town/scenario_generation/configuration/strong_weak_leak_masking.yalm) 从 2018-01-01 00:00 模拟至 2018-04-30 23:55，共 34,560 个时点。两处泄漏均持续到仿真结束。

| 管道 | 漏口直径 | 开始时间 | 峰值时间 |
| --- | --- | --- | --- |
| `p461` 强漏 | 0.020 m | 2018-01-15 00:00 | 2018-01-31 23:55 |
| `p427` 弱漏 | 0.009 m | 2018-01-20 00:00 | 2018-03-31 23:55 |

```powershell
python -m wdn_ld.simulation.annual --config strong_weak_leak_masking.yalm
```

[dataset_configuration_upstream.yalm](l_town/scenario_generation/configuration/dataset_configuration_upstream.yalm) 描述另一组双漏对照，涉及 `p613` 和 `p461`，仿真至 2 月底。

### 单漏和多漏批量复现

| 场景 | 生成参数 | 管道与样本编号 | 每个样本的时点数 |
| --- | --- | --- | ---: |
| 单漏 | [single_leak_configuration.yalm](l_town/scenario_generation/configuration/single_leak_configuration.yalm) | [single_leak_cases.csv](l_town/scenario_generation/configuration/single_leak_cases.csv) | 3,742 |
| 多漏 | [multiple_leak_configuration.yalm](l_town/scenario_generation/configuration/multiple_leak_configuration.yalm) | [multiple_leak_cases.csv](l_town/scenario_generation/configuration/multiple_leak_cases.csv) | 288 或 4,030 |

先按管道或样本编号生成少量数据。`--type both` 同时生成渐进式和突发式。多漏的 `--count` 表示同时泄漏的管道数，`--id` 在每种管道数量和泄漏类型下分别编号。

```powershell
python -m wdn_ld simulate --pipe p100 --type both
python -m wdn_ld.simulation.multiple_leak --all --count 3 --id 0 --type both
python -m wdn_ld.simulation.multiple_leak --all --count 3 --id 200 --type incipient
```

完整复现按 CSV 中的管道顺序执行，无需已有测量文件或灵敏度矩阵。两套样本的测量与泄漏文件合计约 23.5 GiB，还需预留临时空间。`--workers` 控制并行进程数，默认 1。同一运行编号下再次执行会校验并跳过已完成的样本。若已有结果不完整或配置冲突，请换用新的运行编号。

```powershell
python -m wdn_ld simulate --all --dry-run
python -m wdn_ld.simulation.multiple_leak --all --dry-run
python -m wdn_ld simulate --all --workers 2
python -m wdn_ld.simulation.multiple_leak --all --workers 2
```

多漏清单中的 `profile` 对应配置里的 `profiles`。`14d` 使用 0.02 m 漏口，渐进式样本中相邻管道的峰值和结束时间按清单顺序依次推迟 5 分钟。`1d` 使用 0.01 m 漏口，最后一个时点重复曲线起点。调整管道顺序或时间范围会改变仿真结果。

#### 随机抽样

如需生成清单以外的组合，使用独立运行编号和 `--seed`。此模式需要 `Sensitivity_Matrix.pickle`，按每根管道响应最大的传感器分组，从 DMA AB 的不同组中各选一根管道。下面的预览包含 10 组三管组合，每组各有两种泄漏类型。去掉 `--dry-run` 即可生成。

```powershell
$env:WDN_RUN_ID = "random-42"
python -m wdn_ld.simulation.multiple_leak --seed 42 --count 3 --samples 10 --type both --dry-run
$env:WDN_RUN_ID = "ltown-replay"
```

## 输出与读取

新场景写入 `<WDN_RUN_ROOT>/datasets/l_town/simulated_scenarios/runs/<WDN_RUN_ID>/`。例如，按清单生成的三管渐进式样本 0 位于 `multiple_leak/3/0/`，突发式样本 0 位于 `multiple_leak/3_abrupt/0/`。

| 生成文件 | 内容 |
| --- | --- |
| `Measurements.xlsx` | 五张表按 `Timestamp` 对齐。`Pressures (m)` 为压力，`Demands (L_h)` 为用水量，`Flows (m3_h)` 为流量，`Levels (m)` 为水位，`LeakDemands (L_h)` 为漏量。 |
| `Leak_<pipe>.xlsx` | `Info` 表给出泄漏管道、漏口面积与直径、类型、起止时间和峰值时间，`Demand (m3_h)` 表给出流量曲线。年度、PUMP 和双漏场景放在 `Leakages/` 下，单漏和多漏样本放在样本目录下。 |
| `configuration.yalm`、`manifest.json` | 实际生效的配置，以及管网、仿真时段、时间步、事件数、时点数、WNTR 版本和文件校验值。 |
| `Measurements.pickle` | 单漏、多漏样本同时写出的五张测量表，供定位代码直接读取。 |

### 下游实验如何使用数据

[paths.py](../leak_detection/methods/wdn_ld/paths.py) 负责查找场景和缓存。沿用生成时的 `WDN_RUN_ROOT` 与 `WDN_RUN_ID`，可让下游代码读取同一实验的结果。

- **年度检测**　`python -m wdn_ld dhfc` 读取有漏、无漏工况，计算压力特征并拼接年度真值。显式生成的年度工作簿优先于已有年度缓存。若已具备年度压力特征，只需执行 `python -m wdn_ld prepare` 完成拼接。两条命令均需年度真值 CSV。
- **水泵校准**　[校准流程](../leak_detection/methods/wdn_ld/dynamic_hydraulic_feature_correction/workflow.py) 优先读取 `PUMP_AB_model.pickle` 和 `PUMP_C_model.pickle`。缺少对应模型时，[随机森林训练](../leak_detection/methods/wdn_ld/dynamic_hydraulic_feature_correction/pump_response.py) 需要以时间戳为索引的 `no_leak_dataset_2018.pickle` 和对应的 `PUMP_DMA_AB.pickle` 或 `PUMP_DMA_C.pickle`。仿真命令只生成 PUMP 工作簿与配套文件，不会自动训练模型。
- **双漏绘图**　[论文绘图 Notebook](../leak_detection/methods/notebooks/paper_figures.ipynb) 读取 `strong_weak_leak_masking.pickle`。生成双漏工作簿后，在同一运行环境调用 [read_dataset](../leak_detection/methods/wdn_ld/data_preprocessing/measurements.py) 写入检测模块的运行缓存。

```python
from wdn_ld.data_preprocessing.measurements import read_dataset
from wdn_ld.paths import simulation_run_path

scene = simulation_run_path("strong_weak_leak_masking")
if not (scene / "Measurements.xlsx").is_file():
    raise FileNotFoundError(scene / "Measurements.xlsx")
read_dataset(scene.parent, scene.name)
```

### 检查复现结果

对照 `manifest.json` 中的 `samples` 与 `leak_events` 核实采样长度和事件数，再按时间戳与传感器列对齐测量值。验证代码和配置可在仓库根目录执行以下命令，无需全量重建场景。

```powershell
python -m unittest discover -s tests -v
```
