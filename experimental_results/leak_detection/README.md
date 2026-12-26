# 泄漏检测实验数据

`experimental_results/leak_detection/` 存放泵响应模型和 RFLOMA 使用的压力差表。完整的一套结果包括 **2 个模型文件和 12 份压力表**。Git 只跟踪本目录的说明文档。克隆仓库后，需在本地准备输入并生成结果，或放入与实验配置匹配的已有文件。

## 先按用途选文件

| 研究任务 | 文件 | 说明 |
| --- | --- | --- |
| 两年基准检测 | `pressure_diff_ideal_2018_2019_corrected.pickle` | Ideal（Model）管网，已扣除泵响应。 |
| 关闭泵修正的消融对照 | `pressure_diff_ideal_2018_2019_raw.pickle` | 与基准组使用相同年份和测点，保留泵工况变化造成的压力差。 |
| Real 管网迁移实验 | `pressure_diff_real_2018_2019_corrected.pickle` | Real 管网下的两年修正压力差。 |
| 2019 单年评估 | `pressure_diff_ideal_2019_corrected.pickle` | 检测输入来自 Ideal 场景，空间评估使用 Real 管网。 |

各实验的实际选项见 [cases.py](../../leak_detection/methods/rfloma/cases.py)。

## 压力差表的来源与命名

每个 `.pickle` 保存一张 pandas DataFrame。时间索引为 15 分钟采样点，33 列对应压力传感器，单位为米。2018、2019 各有 35,040 行，跨年表按时间顺序合并后有 70,080 行。原始压力差为正，表示有漏场景的压力低于同一时刻的无漏基线。

文件名格式为 `pressure_diff_<network>_<period>_<status>.pickle`：

| 字段 | 取值 | 含义 |
| --- | --- | --- |
| `network` | `ideal`、`real` | `ideal` 对应 `leak_dataset_<年>` / `no_leak_dataset_<年>`（`L-TOWN_v2_Model.inp`）；`real` 对应 `real_dataset_<年>` / `real_no_dataset_<年>`（`L-TOWN_v2_Real.inp`）。 |
| `period` | `2018`、`2019`、`2018_2019` | 单年或按时间顺序拼接的两年。 |
| `status` | `raw`、`corrected` | `raw`：无漏场景压力减去有漏场景压力；`corrected`：从 `raw` 中扣除随机森林预测的泵工况影响。 |

例如，`pressure_diff_real_2018_corrected.pickle` 是 Real 管网 2018 年的修正压力差，与 [源测量缓存](../../datasets/README.md#源数据转换) 中的 `real_dataset_2018.pickle`、`real_no_dataset_2018.pickle` 对应。

## 泵响应模型

| 模型文件 | 校准场景（泄漏发生区域） | 目标区域 | 压力传感器 |
| --- | --- | --- | ---: |
| `pump_response_model_AB.pickle` | `pump_calibration_AB`（C 区泄漏） | AB | 30 |
| `pump_response_model_C.pickle` | `pump_calibration_C`（AB 区泄漏） | C | 3 |

每个文件是以传感器编号为键的随机森林回归模型字典。两个区都使用 `no_leak_dataset_2018` 作为无漏基线，训练配对为跨区校准：AB 模型由 C 区泄漏的校准场景训练，C 模型由 AB 区泄漏的校准场景训练。模型用 `PUMP_1` 流量差的当前值和前 47 个采样值估计各传感器的泵响应。模型训练、加载和压力修正见 [pressure_correction_workflow.py](../../leak_detection/methods/dynamic_hydraulic_feature_correction/pressure_correction_workflow.py) 和 [pump_response_model.py](../../leak_detection/methods/dynamic_hydraulic_feature_correction/pump_response_model.py)。

只加载可信来源的 Pickle。项目指定 scikit-learn 1.3.2，已有模型中若包含以其他版本保存的估计器，加载时可能提示版本差异。

## 生成与读取

先按[复现说明](../../leak_detection/methods/目录结构与复现说明.md)安装依赖，在仓库根目录运行。根据已有数据选择一个入口。

| 已具备的输入 | 命令 | 输出 |
| --- | --- | --- |
| 八组年度工作簿或测量缓存、两区模型和两年漏量真值 | `python -m wdn_ld.leak_detection.methods dhfc` | 重算八份年度表，拼接四份跨年表。某一区缺少模型时，会先使用该区校准缓存和 2018 无漏缓存训练并保存模型。 |
| 八份年度压力差表和两年漏量真值 | `python -m wdn_ld.leak_detection.methods prepare` | 直接拼接四份跨年表，无需再次推理。 |

若需训练模型，先准备 `pump_calibration_AB.pickle`、`pump_calibration_C.pickle` 和 `no_leak_dataset_2018.pickle`。[检测实验 Notebook](../../leak_detection/methods/experiment.ipynb) 的第 1 节会检查并补齐这些测量数据。训练和推理时，[泵响应模型模块](../../leak_detection/methods/dynamic_hydraulic_feature_correction/pump_response_model.py) 兼容工作簿转换保留的 `Timestamp` 列和已有缓存的时间索引，将无漏基线按 15 分钟采样后与目标场景按时间对齐。

压力特征生成与跨年拼接由 [pressure_correction_workflow.py](../../leak_detection/methods/dynamic_hydraulic_feature_correction/pressure_correction_workflow.py) 负责；漏量真值合并由 [leakage_truth.py](../../datasets/data_preprocessing/leakage_truth.py) 负责，生成 `leak_demands.csv`。追加 `--export-pressure-csv` 可在本目录写出四份与跨年表同名的 CSV。以下示例读取两年基准输入。

```python
import pandas as pd
from wdn_ld.leak_detection.methods.paths import prepared_input
from wdn_ld.leak_detection.methods.rfloma.cases import CASES

path = prepared_input(CASES["baseline"].pressure_file)
pressure = pd.read_pickle(path)
print(path, pressure.shape)
print(pressure.loc["2019-01-01", ["n1", "n4"]].head())
```

## 结果与缓存的边界

`WDN_RUN_ROOT` 默认是仓库根目录。相同输出根下，各运行编号共用本目录的模型和压力差表。重新生成会更新同名文件，若要保留多套模型或表格，请指定不同的 `WDN_RUN_ROOT`。

| 路径 | 内容与重建方法 |
| --- | --- |
| `datasets/data_preprocessing/` | 源工作簿的测量缓存，详见[源数据转换](../../datasets/README.md#源数据转换)。 |
| `leak_detection/cache/leak_demands.csv` | 两年合并漏量，运行 `prepare` 或 `dhfc` 生成。 |
| `leak_detection/cache/detection_to_localization/<run_id>/` | 各区的检测状态、日压力、告警日压力和告警时间表。执行 `python -m wdn_ld.leak_detection.methods sfli all` 生成七组实验的交接文件。定位评估必须使用相同的 `WDN_RUN_ID`。 |
| `leak_detection/cache/MultipleLeak.pickle` | 多漏扫参复用的样本汇总缓存，缺失时需有完整的多漏仿真样本才能重建。 |
| `experimental_results/leak_localization/` | 评估告警位置时使用 `sensor_sort.pickle`。其他模板、矩阵与聚类文件见[定位实验数据](../leak_localization/README.md)。 |
| `leak_localization/cache/` | 定位使用的单漏、多漏压力差与漏量缓存，按场景类型分成两对文件。 |
| `leak_detection/analysis_outputs/`、`leak_localization/analysis_outputs/` | 检测评分、定位明细和图件，按实验阶段分别存放。 |
