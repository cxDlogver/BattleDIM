# 数据集与水力仿真

`datasets/` 是项目的数据资产与水力场景生成目录。它保存 L-Town 的管网模型、基准观测、泄漏真值、仿真配置和场景产物，同时收录 LeakDB、LeakG3PD 两套独立的外部基准。本文说明这些资产的内容、组织方式、**实验目的**、数据格式及生成方法。数据集的说明不仅包括仿真工况，还应明确它为哪一类研究问题提供数据依据。

阅读时应区分三种数据：**管网与场景定义**描述需要模拟的物理系统和泄漏工况；**基准观测与泄漏真值**是已经发布或整理的固定数据；**仿真场景**是依据指定模型、时间范围和泄漏事件重新计算的水力测量数据。仿真结果不等同于基准观测，即使两者使用同一管道编号和时间范围。

## 目录

- [目录与输入](#目录与输入)
- [L-Town 管网模型](#l-town-管网模型)
- [基准观测与泄漏真值](#基准观测与泄漏真值)
- [13 组仿真数据](#13-组仿真数据)
- [场景配置](#场景配置)
- [生成代码](#生成代码)
- [运行与复现](#运行与复现)
- [输出与读取](#输出与读取)
- [data_preprocessing 源数据转换](#源数据转换)
- [泵响应验证](#泵响应验证)
- [外部基准](#外部基准)

## 目录与输入

```text
datasets/
├── README.md
├── data_preprocessing/
│   ├── __init__.py
│   ├── measurements.py
│   └── *.pickle                 # 11 份与源场景同名的测量缓存
├── hydraulic_validation/       # AB 区泵响应验证表
├── history/                    # 本地归档
├── l_town/
│   ├── network_models/
│   │   ├── L-TOWN_v2_Model.inp
│   │   ├── L-TOWN_v2_Real.inp
│   │   ├── L-TOWN_v2_Model_PumpOff.inp
│   │   └── upstream_snapshot/
│   ├── benchmark_observations/
│   │   ├── 2018_real_leak.xlsx
│   │   ├── 2019_SCADA.xlsx
│   │   └── leakage_ground_truth/
│   ├── scenario_generation/
│   │   ├── configuration/
│   │   └── simulation/
│   └── simulated_scenarios/
│       ├── leak_dataset_2018/
│       ├── no_leak_dataset_2018/
│       ├── leak_dataset_2019/
│       ├── no_leak_dataset_2019/
│       ├── real_dataset_2018/
│       ├── real_no_dataset_2018/
│       ├── real_dataset_2019/
│       ├── real_no_dataset_2019/
│       ├── PUMP_DMA_AB/
│       ├── PUMP_DMA_C/
│       ├── strong_weak_leak_masking/
│       ├── single_leak/
│       └── multiple_leak/
└── external_benchmarks/
    ├── leakdb/
    └── leakg3pd/
```

| 目录 | 资产性质 | 说明 |
| --- | --- | --- |
| [data_preprocessing/](data_preprocessing/) | 源数据转换 | 将场景的 `Measurements.xlsx` 转换为同名缓存。详见[文件用途、读取和更新方法](#源数据转换)。 |
| `hydraulic_validation/` | 独立验证输入 | 泵流量差和传感器压力差，用于[验证已训练的 AB 区模型](#泵响应验证)。 |
| [network_models/](l_town/network_models/) | 模型输入 | EPANET INP 文件，描述管道、节点、水箱、水泵、用水模式和控制规则。 |
| [benchmark_observations/](l_town/benchmark_observations/) | 固定数据 | 2018、2019 年基准观测工作簿，以及按管道和时间记录的泄漏流量真值。 |
| [configuration/](l_town/scenario_generation/configuration/) | 生成依据 | YAML 场景参数和 CSV 样本清单，决定使用什么管网、何时泄漏、泄漏多大以及生成哪些样本。 |
| [simulation/](l_town/scenario_generation/simulation/) | 生成程序 | 统一水力仿真核心、年度任务入口、单漏/多漏入口与批量调度。 |
| [simulated_scenarios/](l_town/simulated_scenarios/) | 场景产物 | 八组年度场景、三组专项场景的测量工作簿；单漏、多漏样本按清单本地生成。 |
| [external_benchmarks/](external_benchmarks/) | 独立外部基准 | 上游数据、管网、生成程序及配套说明，和 L-Town 生成器互相独立。 |

L-Town 的生成关系如下。原始模型与场景配置是仿真输入，测量文件是仿真输出；固定基准观测及真值不由该生成流程覆盖。

```mermaid
flowchart TB
    subgraph Inputs["场景生成依据"]
        A["network_models<br/>INP 管网与水力参数"]
        B["configuration<br/>YAML 工况与 CSV 样本"]
    end
    A --> D["simulation<br/>WNTR 水力仿真"]
    B --> D
    D --> E["simulated_scenarios<br/>压力、流量、用水量、水位、漏量"]
    E -->|年度、PUMP 与强弱漏场景| G["data_preprocessing<br/>测量缓存"]
    subgraph Reference["独立的基准数据"]
        F["benchmark_observations<br/>年度观测与逐管漏量真值"]
    end
    E -. "同类物理量可对照" .-> F
    classDef input fill:#E8F0FE,stroke:#4B78B5,color:#172F52
    classDef process fill:#E5F3EF,stroke:#3B8B76,color:#17483B
    classDef asset fill:#FFF1DA,stroke:#B7802D,color:#5D421B
    class A,B input
    class D process
    class E,F asset
```

`datasets/history/` 集中保存本地归档，Git 不跟踪其中的文件。仿真程序将新结果写入当前运行目录。

## L-Town 管网模型

### 标称管网与 Real 管网

L-Town 是用于供水管网泄漏研究的基准系统。INP 文件包含管网拓扑及水力求解所需的参数，例如管长、管径、粗糙度、节点高程、用水需求及其时间模式，以及水箱、水泵和控制规则。同一模型可以通过不同泄漏事件配置产生多个相互独立的场景。

| 模型文件 | 物理含义 | 适用场景 |
| --- | --- | --- |
| [L-TOWN_v2_Model.inp](l_town/network_models/L-TOWN_v2_Model.inp) | 标称（Ideal）管网；`PUMP_1` 随水箱 `T1` 水位自动启停。 | 标称年度有漏/无漏、水泵响应校准、强弱漏、单漏和多漏。 |
| [L-TOWN_v2_Real.inp](l_town/network_models/L-TOWN_v2_Real.inp) | L-Town 的另一套水力参数模型（Real）。仍是 INP 仿真模型，并非 SCADA 实测文件。 | Real 年度有漏/无漏场景。 |
| [L-TOWN_v2_Model_PumpOff.inp](l_town/network_models/L-TOWN_v2_Model_PumpOff.inp) | 与标称模型保持相同拓扑及主要水力参数，水泵初始关闭并移除两条自动启停规则。 | 专门研究关闭水泵条件下的水力响应；不是默认年度或 PUMP 校准场景使用的模型。 |

Real 模型的直属 INP 由 Git LFS 管理，检出后必须取得完整文件。`upstream_snapshot/` 保存上游模型快照，其中的 Real 文件是指针记录，不作为仿真输入。不要将指针文本当成 INP 文件，也不要用 Model 或 PumpOff 替代 Real。

### 监测变量与区域

标准 L-Town 配置设置 33 个压力传感器、82 个 AMR 用水量测点、3 个流量测点（`PUMP_1`、`p227`、`p235`）以及 1 个水箱水位测点（`T1`）。压力测点中，DMA AB 合并区域有 30 个，DMA C 有 3 个（`n1`、`n4`、`n31`）。DMA 是独立计量区域；区域划分与单个传感器编号、管道编号是不同的概念。

测点由场景 YAML 中的 `pressure_sensors`、`amrs`、`flow_sensors`、`level_sensors` 指定。标准场景只导出配置选定的测点；全节点压力场景则可通过 `--full-nodes` 扩展压力输出范围，而不改变泄漏事件定义。

## 基准观测与泄漏真值

[benchmark_observations/](l_town/benchmark_observations/) 保存独立于本项目重新仿真的基准数据。两个年度工作簿各覆盖一个完整非闰年，以 5 分钟为时间间隔，理论上各有 105,120 个时间点。它们记录压力、用水量、流量和水箱水位；2018 年工作簿还包含泄漏需水量表。

| 文件 | 时间范围 | 数据含义 |
| --- | --- | --- |
| [2018_real_leak.xlsx](l_town/benchmark_observations/2018_real_leak.xlsx) | 2018 全年 | 基准有漏观测及相关水力测量，用于了解已知泄漏条件下的监测信号，并提供独立于重新仿真的观测参照。 |
| [2019_SCADA.xlsx](l_town/benchmark_observations/2019_SCADA.xlsx) | 2019 全年 | 基准 SCADA 观测数据，提供另一年度的监测序列，用于跨年度与单年度实验的基准对照。 |
| [2018_leak_demand.csv](l_town/benchmark_observations/leakage_ground_truth/2018_leak_demand.csv) | 2018 全年 | 14 根泄漏管道的随时间变化的漏量真值。 |
| [2019_leak_demand.csv](l_town/benchmark_observations/leakage_ground_truth/2019_leak_demand.csv) | 2019 全年 | 23 根泄漏管道的随时间变化的漏量真值，其中包含 4 根跨年延续泄漏管道。 |

**数据用途：** 基准观测提供独立的水力测量参照；泄漏真值提供实际泄漏管道、发生时段和泄漏量的评价依据，用于判断检测结果是否正确、定位是否命中，以及估计检测延迟和漏水损失。真值不是模型预测结果，也不能用重新仿真的漏量直接替代。

泄漏事件描述的是管道、开始和结束时刻，以及仿真配置中的漏口大小、类型与峰值时间。漏量真值则是逐时点的泄漏流量序列，两者不是同一种数据。2018 年的 14 条事件与 2019 年的 23 条事件中，`p257`、`p427`、`p810`、`p654` 从 2018 年延续到 2019 年，因此跨年连续计数为 33 起事件。年度场景仍按各自年份分别设置 14 条和 23 条事件，不将跨年事件从 2019 年配置中删除。

## 13 组仿真数据

场景目录按照物理工况组织，而不是按照文件格式组织。同一工况内的压力、流量、需水量、水位和泄漏量属于同一次水力求解的结果。各类数据集承担不同的实验任务：年度场景提供检测与对照数据，PUMP 场景提供非泄漏因素修正模型的训练数据，强弱漏场景验证持续泄漏干扰下的识别能力，单漏场景建立空间响应先验，多漏场景检验并发泄漏识别与定位能力。以下采样点数按现行配置和 5 分钟步长计算。

**各类数据集的研究任务总览**



```mermaid
flowchart TB
    A["L-Town 数据资产"] --> B["年度场景<br/>8 组"]
    A --> C["PUMP 校准<br/>2 组"]
    A --> D["强弱漏<br/>1 组"]
    A --> E["单漏<br/>1514 个样本"]
    A --> F["多漏<br/>4005 个样本"]
    A --> G["基准观测与真值"]
    B --> B1["检测主实验、消融<br/>及 Model / Real 迁移对照"]
    C --> C1["训练随机森林<br/>削弱水泵非泄漏干扰"]
    D --> D1["检验强漏遮蔽弱漏<br/>与基线反馈"]
    E --> E1["构建管道-传感器<br/>灵敏度矩阵"]
    F --> F1["检验并发泄漏<br/>位置与数量识别"]
    G --> G1["提供独立观测<br/>和评价真值"]
    classDef purpose fill:#E5F3EF,stroke:#3B8B76,color:#17483B
    class B1,C1,D1,E1,F1,G1 purpose
```

图中箭头表示数据集的研究目的，不是下游算法调用顺序。基准观测与真值不计入 13 组仿真数据。

### 年度场景

八组年度场景由 **年份 × 管网 × 泄漏工况** 三个维度组成。无漏工况保留相同年份和管网的用水模式、正常水泵控制及其他水力条件，但不注入人工泄漏；有漏工况在此基础上按照年度清单加入泄漏。两类工况按时间和测点配对，可描述泄漏条件相对于正常条件的水力差异。

| 年份 | 管网 | 有漏目录（事件数） | 无漏目录 | 每组理论时点 |
| --- | --- | --- | --- | ---: |
| 2018 | Model | [leak_dataset_2018](l_town/simulated_scenarios/leak_dataset_2018/)（14） | [no_leak_dataset_2018](l_town/simulated_scenarios/no_leak_dataset_2018/) | 105,120 |
| 2019 | Model | [leak_dataset_2019](l_town/simulated_scenarios/leak_dataset_2019/)（23） | [no_leak_dataset_2019](l_town/simulated_scenarios/no_leak_dataset_2019/) | 105,120 |
| 2018 | Real | [real_dataset_2018](l_town/simulated_scenarios/real_dataset_2018/)（14） | [real_no_dataset_2018](l_town/simulated_scenarios/real_no_dataset_2018/) | 105,120 |
| 2019 | Real | [real_dataset_2019](l_town/simulated_scenarios/real_dataset_2019/)（23） | [real_no_dataset_2019](l_town/simulated_scenarios/real_no_dataset_2019/) | 105,120 |

**数据用途：** 年度有漏数据提供连续泄漏检测实验的监测序列，无漏数据提供正常水力状态的参考基线。同一模型、同一年度的有漏与无漏数据形成配对，以无漏压力减去有漏压力得到原始压力差，削弱共同用水背景的影响；但水泵启停与流量变化仍可能残留在压力差中，因此还需要独立的 PUMP 校准数据。

Model 的两年场景用于主实验及消融对照，2019 年场景也可作为单年度实验；Real 的两年场景用于研究水力模型参数发生变化时方法的迁移能力。2018 年 Model 无漏数据还承担 PUMP 校准场景与单漏、多漏场景的无漏参考。年度有漏数据不是随机森林的专用校准样本。

**年度工况配对关系**



```mermaid
flowchart LR
    subgraph Same["固定年份及同一管网"]
        A["年度 YAML<br/>相同用水模式和控制规则"]
        A --> B["有漏场景<br/>保留年度事件"]
        A --> C["无漏场景<br/>清空年度事件"]
    end
    B --> D["有漏压力 P_leak"]
    C --> E["正常压力 P_no_leak"]
    D --> F["原始压力差<br/>P_no_leak - P_leak"]
    E --> F
    F --> G["泄漏响应与残余工况影响"]
    classDef base fill:#E8F0FE,stroke:#4B78B5,color:#172F52
    classDef leak fill:#FBE7E3,stroke:#BF6252,color:#682C25
    classDef output fill:#E5F3EF,stroke:#3B8B76,color:#17483B
    class A,C,E base
    class B,D leak
    class F,G output
```

Model 和 Real 分别独立配对，不能跨模型直接计算上述工况差分。

每个年份均从 1 月 1 日 00:00 至 12 月 31 日 23:55。Model 与 Real 使用同一年度事件清单，但水力模型不同，测量值不能互换。八组目录均提供 `Measurements.xlsx`；部分有漏目录还保存逐管泄漏工作簿，完整复现会按配置生成相应文件。不要将某个目录缺少单独的泄漏工作簿解释为无漏工况。

### 水泵响应校准场景

[PUMP_DMA_AB/](l_town/simulated_scenarios/PUMP_DMA_AB/) 与 [PUMP_DMA_C/](l_town/simulated_scenarios/PUMP_DMA_C/) 是用于**训练水泵流量—传感器压力随机森林回归模型的专用校准数据集**，目的是为动态水力特征修正（DHFC）提供训练依据，削弱泄漏检测中的非泄漏因素干扰，尤其是水泵启停和流量变化引起的压力波动。

发生泄漏后，压力变化不仅包含漏点直接造成的水力响应，还可能包含水箱水位变化、水泵启停及流量改变产生的间接影响。普通年度有漏数据同时包含这些成分，不能直接将全部压力差视为水泵影响。因此专门在一个 DMA 区域注入泄漏，使水泵运行工况发生变化，同时观测另一区域的压力响应，尽量降低目标区域自身泄漏的直接干扰。

**数据用途与区域对应：** 两个数据集的名称表示泄漏发生区域，而不是随机森林预测目标区域。按照原始跨区校准设计，两份校准数据分别与 2018 年 Model 无漏基线配对：

| 校准数据集 | 泄漏发生区域 | 训练目标 | 训练模型的作用 |
| --- | --- | --- | --- |
| PUMP_DMA_AB | AB | C 区 3 个压力传感器的随机森林（PUMP_C_model） | 估计 C 区传感器中由水泵运行变化引起的压力分量。 |
| PUMP_DMA_C | C | AB 区 30 个压力传感器的随机森林（PUMP_AB_model） | 估计 AB 区传感器中由水泵运行变化引起的压力分量。 |

**跨区域校准的设计示意**



```mermaid
flowchart TB
    subgraph ABtrial["PUMP_DMA_AB：AB 区注入泄漏"]
        A["AB 区<br/>p232、p461 泄漏"] --> B["PUMP_1 工况变化"]
        B --> C["C 区 3 个压力传感器<br/>观察跨区响应"]
    end
    subgraph Ctrial["PUMP_DMA_C：C 区注入泄漏"]
        D["C 区<br/>p257 泄漏"] --> E["PUMP_1 工况变化"]
        E --> F["AB 区 30 个压力传感器<br/>观察跨区响应"]
    end
    G["2018 Model 无漏基线<br/>正常压力与水泵流量"] --> H["C 区校准差分<br/>流量差 + 压力差"]
    G --> I["AB 区校准差分<br/>流量差 + 压力差"]
    C --> H
    F --> I
    H --> J["PUMP_C_model<br/>3 个随机森林"]
    I --> K["PUMP_AB_model<br/>30 个随机森林"]
    J --> L["估计水泵相关压力分量<br/>降低非泄漏因素干扰"]
    K --> L
    classDef leak fill:#FBE7E3,stroke:#BF6252,color:#682C25
    classDef base fill:#E8F0FE,stroke:#4B78B5,color:#172F52
    classDef output fill:#E5F3EF,stroke:#3B8B76,color:#17483B
    class A,D leak
    class G base
    class J,K,L output
```

上图是实验设计的因果关系示意，并非实际管网拓扑；跨区响应不必然完全由水泵造成。

校准样本的核心物理量为同一时刻无漏基线与校准场景之间的 PUMP_1 流量差和目标传感器压力差。随机森林学习流量差历史序列与压力差之间的非线性关系，为扣除水泵相关压力变化提供模型。两个数据集共同服务于 33 个逐传感器回归模型的训练，而不是训练一个直接判别是否泄漏的分类器。跨区压力响应只是水泵影响的近似观测，不能保证所有跨区域水力影响都来自水泵；校准目的也不是消除全部非泄漏因素。

两组均使用自动启停的 `L-TOWN_v2_Model.inp`，从 2018-01-01 00:00 至 2018-12-31 23:45，5 分钟采样，理论上各有 105,118 个时间点。所有事件均为渐进式泄漏，开始于 2 月 1 日 00:00，峰值为 8 月 31 日 23:45，结束于 11 月 30 日 23:45。

| 场景 | 泄漏管道 | 最大漏口直径 | 事件数 | 生成配置 |
| --- | --- | ---: | ---: | --- |
| PUMP_DMA_AB | p232、p461 | 每处 0.50 m | 2 | [PUMP_DMA_AB.yalm](l_town/scenario_generation/configuration/PUMP_DMA_AB.yalm) |
| PUMP_DMA_C | p257 | 0.02 m | 1 | [PUMP_DMA_C.yalm](l_town/scenario_generation/configuration/PUMP_DMA_C.yalm) |

**PUMP 校准场景的时间安排（两区使用相同事件时间）**



```mermaid
gantt
    title 2018 年 PUMP 校准工况
    dateFormat YYYY-MM-DD
    axisFormat %m月
    section 共同仿真时间
    全年测量窗口 :2018-01-01, 2019-01-01
    section AB 场景 p232 与 p461
    渐进增长 :2018-02-01, 2018-09-01
    最大漏口持续 :2018-09-01, 2018-12-01
    section C 场景 p257
    渐进增长 :2018-02-01, 2018-09-01
    最大漏口持续 :2018-09-01, 2018-12-01
```

时间线按日显示阶段边界，实际精确到 5 分钟；峰值、结束和仿真终点分别以上方配置中的 23:45 为准。

AB 场景的 0.50 m 是专用配置的扰动参数，不代表一般泄漏的典型尺寸，不应擅自替换为年度配置中的漏口直径。两组数据均包含完整测点的水力响应；它们不是随机 DMA 泄漏样本，也不是关闭水泵的场景。

### 强漏遮蔽弱漏场景

[strong_weak_leak_masking/](l_town/simulated_scenarios/strong_weak_leak_masking/) 描述强弱程度不同的两起渐进泄漏在时间上的重叠。

**数据用途：** 用于验证已有强泄漏持续存在时，新发生的弱泄漏是否会被其压力变化掩盖，以及动态压力基线修正和已识别泄漏影响移除能否突出弱泄漏信号。它是检验连续泄漏识别与压力基线反馈机制的受控双漏对照数据，并非水泵随机森林的训练数据，也不是用于统计大量随机并发泄漏表现的多漏样本集。

配置使用 Model 管网，仿真从 2018-01-01 00:00 至 2018-04-30 23:55，共 34,560 个理论时点。两处泄漏均持续到仿真结束。

| 管道 | 最大漏口直径 | 开始时间 | 峰值时间 |
| --- | ---: | --- | --- |
| p461（强漏） | 0.020 m | 2018-01-15 00:00 | 2018-01-31 23:55 |
| p427（弱漏） | 0.009 m | 2018-01-20 00:00 | 2018-03-31 23:55 |

**强弱漏的重叠关系**



```mermaid
gantt
    title 强漏遮蔽弱漏的受控场景
    dateFormat YYYY-MM-DD
    axisFormat %m-%d
    section p461 强漏 0.020 m
    渐进增长 :2018-01-15, 2018-02-01
    最大漏口持续 :2018-02-01, 2018-05-01
    section p427 弱漏 0.009 m
    渐进增长 :2018-01-20, 2018-04-01
    最大漏口持续 :2018-04-01, 2018-05-01
```

| 时段（按日概括） | 水力工况 | 观察重点 |
| --- | --- | --- |
| 1 月 1 日至 14 日 | 无漏 | 正常背景 |
| 1 月 15 日至 19 日 | 仅强漏增长 | 强漏的独立压力变化 |
| 1 月 20 日至 31 日 | 强弱漏均增长 | 新发弱漏是否被较强扰动掩盖 |
| 2 月至 3 月 | 强漏达到最大漏口，弱漏继续增长 | 已有强漏背景下弱漏的识别 |
| 4 月 | 两处漏口均达到最大尺寸 | 多漏持续影响 |

图中阶段边界按日期绘制，精确的峰值和结束时刻以配置表为准。漏口尺寸达到最大值并不意味着实际漏量恒定，流量仍随水力压力变化。

相较于全年有漏场景，该场景只有两个可控事件，可以明确区分无漏、强漏单独增长、强弱漏共同增长以及共同持续等时段。生成依据为 [strong_weak_leak_masking.yalm](l_town/scenario_generation/configuration/strong_weak_leak_masking.yalm)。

### 单管道泄漏样本

[single_leak/](l_town/simulated_scenarios/single_leak/) 将每根管道的泄漏作为独立场景。每个样本仅设置一个直径为 0.02 m 的漏口，其他管道不注入泄漏。这样可以比较不同位置、不同泄漏类型对应的水力响应，而不引入其他人工泄漏事件的干扰。

**数据用途：** 用于建立泄漏管道与压力传感器之间的空间响应关系。单漏样本与无漏基线配对后，能够单独获得某根管道泄漏引起的压力变化，从而构建管道—传感器灵敏度矩阵及响应模板。该矩阵为泄漏定位提供物理先验，也可作为管道响应相似性分析、分组和并发泄漏反演的基础。单漏数据集的核心是建立各管道独立的响应特征，而不是验证多漏情况下的定位准确率。

**单漏数据为什么能建立空间响应先验？**



```mermaid
flowchart LR
    A["无漏基线"] --> D["各管道独立压力差"]
    B["管道 p1 单漏"] --> D
    C["管道 p2 单漏"] --> D
    X["其他管道单漏"] --> D
    D --> E["管道-传感器灵敏度矩阵<br/>行：33 个压力传感器<br/>列：各泄漏管道"]
    E --> F["单管泄漏空间响应模板"]
    classDef output fill:#E5F3EF,stroke:#3B8B76,color:#17483B
    class E,F output
```

矩阵的结构如下（符号仅表示各位置的响应量，不是实际测量数值）：

| 传感器 / 泄漏管道 | p1 | p2 | … | p905* |
| --- | --- | --- | --- | --- |
| n1 | S(n1,p1) | S(n1,p2) | … | S(n1,p905*) |
| n4 | S(n4,p1) | S(n4,p2) | … | S(n4,p905*) |
| … | … | … | … | … |
| 第 33 个传感器 | S(33,p1) | S(33,p2) | … | S(33,p905*) |

`p905*` 仅表示第 905 个管道样本的列占位，实际列名与顺序以单漏清单和灵敏度数据为准。

| 类型 | 样本数 | 场景目录示例 |
| --- | ---: | --- |
| 渐进式（incipient） | 905 | `p100_incipient/` |
| 突发式（abrupt） | 609 | `p100_abrupt/` |
| 合计 | 1,514 | — |

每个样本使用 Model 管网，从 2018-01-01 00:00 至 2018-01-13 23:45，5 分钟采样，共 3,742 个理论时点。漏口从仿真开始设置，渐进式峰值为 2018-01-12 23:45，突发式峰值为开始时刻。两种类型并非所有管道均成对存在，复现的权威范围是 [single_leak_cases.csv](l_town/scenario_generation/configuration/single_leak_cases.csv)，不是自行枚举 905 根管道与两种类型的笛卡尔积。

Git 中仅保留 [单漏目录说明](l_town/simulated_scenarios/single_leak/README.md)；具体测量文件根据 CSV 清单或明确指定的管道在本地生成。

### 多管道泄漏样本

[multiple_leak/](l_town/simulated_scenarios/multiple_leak/) 包含 1 至 5 根管道同时发生泄漏的场景，其中 1 根管道的样本是同类组合的单管对照。与单漏样本相比，多漏样本不仅描述漏点位置，还描述多处泄漏共同作用时的水力响应以及不同泄漏数量和时间方案的变化。

**数据用途：** 用于验证并发泄漏定位方法（包括 SARLL）在多个漏点同时影响传感器时，能否识别泄漏数量并确定泄漏位置。样本清单提供已知的真实管道组合，逐管漏量提供各漏点的水力真值，可用于比较不同并发规模、泄漏类型和场景时长下的定位与数量识别效果。与单漏数据建立空间响应先验不同，多漏数据是检验该先验在复杂叠加场景下有效性的受控实验数据。

**单漏与多漏数据的实验关系**



```mermaid
flowchart LR
    A["单漏样本<br/>一根管道一个独立场景"] --> B["空间响应先验<br/>灵敏度与响应模板"]
    C["多漏样本<br/>已知 1 至 5 根管道组合"] --> D["并发工况测量<br/>共同水力响应"]
    B --> E["并发定位能力检验"]
    D --> E
    C --> F["真实管道组合<br/>数量与位置"]
    F --> E
    E --> G["比较数量识别与定位表现"]
    classDef output fill:#E5F3EF,stroke:#3B8B76,color:#17483B
    class B,E,G output
```

多漏场景通过水力求解获得，不是直接把若干单漏压力曲线相加；图中仅说明两类数据的实验分工。

[multiple_leak_cases.csv](l_town/scenario_generation/configuration/multiple_leak_cases.csv) 共列出 4,005 个样本：

| 泄漏管道数 | 14d 渐进式 | 14d 突发式 | 1d 渐进式 | 合计 |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 200 | 200 | 429 | 829 |
| 2 | 200 | 200 | 358 | 758 |
| 3 | 200 | 200 | 422 | 822 |
| 4 | 200 | 200 | 391 | 791 |
| 5 | 200 | 200 | 405 | 805 |
| 合计 | 1,000 | 1,000 | 2,005 | 4,005 |

**样本规模的分布**

| 泄漏管道数 | 总样本数 | 相对分布（每格约 50 个样本） |
| ---: | ---: | --- |
| 1 | 829 | ■■■■■■■■■■■■■■■■■ |
| 2 | 758 | ■■■■■■■■■■■■■■■ |
| 3 | 822 | ■■■■■■■■■■■■■■■■ |
| 4 | 791 | ■■■■■■■■■■■■■■■■ |
| 5 | 805 | ■■■■■■■■■■■■■■■■ |

不同泄漏数量的样本规模总体接近；具体类型、时间方案的数量以上一张精确统计表为准。

两种时间方案都使用 Model 管网和 5 分钟步长：

| 方案 | 仿真时间 | 漏口直径 | 理论时点 |
| --- | --- | ---: | ---: |
| `14d` | 2018-01-01 00:00 至 2018-01-14 23:45 | 0.02 m | 4,030 |
| `1d` | 2018-01-01 00:00 至 2018-01-01 23:55 | 0.01 m | 288 |

14d 渐进式样本按 CSV 内的管道顺序，将相邻管道的峰值和结束时间依次推迟 5 分钟；突发式样本的峰值等于开始时间。1d 样本峰值与结束时间均为 23:50，生成器沿用对应的离散模式，最后一个采样点重复模式起点。管道顺序是配置的一部分，不能为了方便而排序。

样本编号在泄漏管道数和类型各自的目录下解释。例如 `3/0/` 是三管渐进式样本 0，`3_abrupt/0/` 是三管突发式样本 0。相同编号不必然意味着所有物理参数完全相同。Git 中仅保留 [多漏目录说明](l_town/simulated_scenarios/multiple_leak/README.md)，测量文件在本地生成。

## 场景配置

[configuration/](l_town/scenario_generation/configuration/) 保存全部现行场景定义。配置采用 YAML 语法，实际文件扩展名为 `.yalm`。场景参数和样本清单与生成程序分离，生成器读取它们后构造有效的仿真输入。

### 配置文件索引

| 文件 | 定义内容 |
| --- | --- |
| [dataset_configuration_historical.yalm](l_town/scenario_generation/configuration/dataset_configuration_historical.yalm) | 2018 年全年、14 条年度泄漏事件、标准测点。 |
| [dataset_configuration_evaluation.yalm](l_town/scenario_generation/configuration/dataset_configuration_evaluation.yalm) | 2019 年全年、23 条年度泄漏事件、标准测点。 |
| [PUMP_DMA_AB.yalm](l_town/scenario_generation/configuration/PUMP_DMA_AB.yalm) | AB 区 p232、p461 两处专项渐进泄漏。 |
| [PUMP_DMA_C.yalm](l_town/scenario_generation/configuration/PUMP_DMA_C.yalm) | C 区 p257 专项渐进泄漏。 |
| [strong_weak_leak_masking.yalm](l_town/scenario_generation/configuration/strong_weak_leak_masking.yalm) | p461 强漏、p427 弱漏的重叠场景。 |
| [dataset_configuration.yalm](l_town/scenario_generation/configuration/dataset_configuration.yalm) | Model 管网 2018 年前 13 天无漏基线（3,744 个理论时点）。 |
| [dataset_configuration2.yalm](l_town/scenario_generation/configuration/dataset_configuration2.yalm) | p232、p461 专项渐进泄漏配置；与 PUMP_DMA_AB 的生效事件相同，正式 PUMP 生成使用专用配置。 |
| [dataset_configuration_upstream.yalm](l_town/scenario_generation/configuration/dataset_configuration_upstream.yalm) | p613、p461 双漏对照，模拟至 2018-02-28 23:55。 |
| [single_leak_configuration.yalm](l_town/scenario_generation/configuration/single_leak_configuration.yalm) | 单漏样本的共同管网、时间范围和测点。 |
| [single_leak_cases.csv](l_town/scenario_generation/configuration/single_leak_cases.csv) | 单漏清单，字段为 `pipe,type`。 |
| [multiple_leak_configuration.yalm](l_town/scenario_generation/configuration/multiple_leak_configuration.yalm) | 多漏默认时间参数、测点及 1d、14d 方案；清单模式的样本选择由 CSV 决定。 |
| [multiple_leak_cases.csv](l_town/scenario_generation/configuration/multiple_leak_cases.csv) | 多漏清单，字段为 `id,type,profile,pipes`，管道以空格分隔并保留顺序。 |

两份年度 YAML 中的默认管网均为 Real；年度生成入口根据 `--network` 显式选择 Model 或 Real，因此不需要修改 YAML 来生成八组年度数据。

### YAML 的字段与泄漏记录

下面是 PUMP_DMA_C 配置中的主要字段（仅摘录，完整的测点列表见源文件）：

```yaml
Network:
  filename: L-TOWN_v2_Model.inp
times:
  StartTime: 2018-01-01 00:00
  EndTime: 2018-12-31 23:45
leakages:
- p257, 2018-02-01 00:00, 2018-11-30 23:45, 0.02, incipient, 2018-08-31 23:45
```

| 字段 | 含义 |
| --- | --- |
| `Network.filename` | 要加载的 INP 文件名。 |
| `times.StartTime`、`times.EndTime` | 整个仿真的起止时间，包含两个端点。 |
| `leakages` | 泄漏事件列表；无漏工况使用空列表。 |
| `pressure_sensors` | 输出压力的节点 ID。 |
| `amrs` | 输出用水量的节点 ID。 |
| `flow_sensors` | 输出流量的管道或水泵 ID。 |
| `level_sensors` | 输出水位的节点 ID。 |
| `profiles` | 多漏样本的命名时间方案，可覆盖共同的时间与直径参数。 |

单条泄漏记录的字段顺序为：

```text
管道ID, 开始时间, 结束时间, 最大漏口直径(m), 类型, 峰值时间
```

最大漏口直径是漏口尺寸而不是管道直径。渐进式泄漏（`incipient`）从开始时刻逐渐增长，在峰值时间达到最大漏口尺寸；突发式泄漏（`abrupt`）直接设置固定漏口面积，其峰值时间必须与开始时间相同。时间应与仿真步长对齐，开始、峰值、结束必须顺序合法且落在仿真时间范围内。现行统一生成器不接受同一场景内重复的泄漏管道。

## 生成代码

[simulation/](l_town/scenario_generation/simulation/) 对应 Python 包 `wdn_ld.datasets.l_town.scenario_generation.simulation`，由三个场景入口、一份批量调度代码和统一水力仿真核心组成。

```text
simulation/
├── __init__.py
├── annual.py
├── generate_annual.py
├── batch_simulation.py
├── single_leak.py
└── multiple_leak.py
```

| 文件 | 主要接口 | 负责的工作 |
| --- | --- | --- |
| [annual.py](l_town/scenario_generation/simulation/annual.py) | `run()`、`run_config()` | 加载配置和管网、生成泄漏节点、执行 PDD 水力求解、校验并写出测量数据。既支持年度场景，也支持短期与单漏、多漏样本。 |
| [generate_annual.py](l_town/scenario_generation/simulation/generate_annual.py) | `annual_plan()`、`generate_annual()`、`main()` | 按年份、模型、工况组织八组年度任务；接受自定义配置生成专项场景。 |
| [batch_simulation.py](l_town/scenario_generation/simulation/batch_simulation.py) | `Case`、`historical_cases()`、`run_cases()` | 从 CSV 构造单漏/多漏任务，解析时间方案、检查管道及样本输出、串行或并行调用核心生成器。 |
| [single_leak.py](l_town/scenario_generation/simulation/single_leak.py) | `main()` | 从清单复现全部单漏样本，或指定一根/多根管道及泄漏类型。 |
| [multiple_leak.py](l_town/scenario_generation/simulation/multiple_leak.py) | `main()`、`random_cases()` | 按既定样本编号复现多漏组合，或按种子生成新的组合。 |
| `__init__.py` | — | Python 包标识。 |

**代码调用关系**



```mermaid
flowchart TB
    A["generate_annual.py<br/>年度与自定义专项"]
    B["single_leak.py<br/>单漏样本选择"]
    C["multiple_leak.py<br/>多漏样本选择"]
    D["batch_simulation.py<br/>Case 配置与任务调度"]
    E["annual.py<br/>run / run_config"]
    F["INP + 生效 YAML"]
    A --> E
    B --> D
    C --> D
    D --> E
    F --> E
    E --> G["泄漏注入与 PDD 仿真"]
    G --> H["测量表、逐管漏量<br/>生效配置与校验清单"]
    classDef process fill:#E5F3EF,stroke:#3B8B76,color:#17483B
    class D,E,G process
```

### 统一水力计算

`annual.py` 的名称保留年度场景含义，但它实际是通用的水力仿真引擎。所有 L-Town 现行场景都经由 `run_config()` 计算，不为每种数据集重复维护独立的求解器。

1. 加载指定的 EPANET 模型并设置压力驱动需水量（PDD）模式，校验水力、模式及报告步长是否一致。根据起止时刻构造完整时间轴；将仿真时长设为相邻采样间隔之和。
2. 解析每条泄漏事件，通过 `wntr.morph.split_pipe()` 在指定管道上插入泄漏节点。突发式通过 WNTR `add_leak()` 设置漏口面积、排放系数及启停时间；渐进式根据漏口增长过程构造需水量模式，结合 PDD 压力关系模拟泄漏。
3. 使用 `WNTRSimulator` 求解水力状态，检查返回时间轴与预期一致，再提取配置中的压力、用水量、流量和水位测点，以及各泄漏节点的泄漏流量。对流量、需水量作单位转换，按两位小数输出。
4. 将测量工作簿、逐管漏量曲线、生效配置及校验清单写入临时目录，完整写入后发布场景目录；不覆盖同名已有结果。

**两类泄漏的注入方式**



```mermaid
flowchart TB
    A["指定管道与漏口参数"] --> B["split_pipe<br/>插入泄漏节点"]
    B --> C["incipient<br/>渐进式"]
    B --> D["abrupt<br/>突发式"]
    C --> E["按增长与峰值时间<br/>构造需水量模式"]
    D --> F["add_leak<br/>设置固定漏口面积与启停"]
    E --> G["PDD 水力求解"]
    F --> G
    G --> H["同一时间轴的测量与漏量"]
```

对于年度与专项场景，渐进式模式由 `_incipient_pattern()` 生成，显式处理峰值及结束边界。单漏、多漏使用 `format: leak_sample`，保留原样本的离散序列构造方式（`_sample_pattern()`），包括浮点步进与模式循环的边界行为，因此不能简单用年度渐进式模式代替。

## 运行与复现

### 环境准备

在 WDN_LD 仓库根目录执行以下 PowerShell 命令。L-Town 生成器使用 Python 3.9 或 3.10，依赖由 [pyproject.toml](../pyproject.toml) 统一声明，其中 WNTR 固定为 1.2.0。

```powershell
git lfs install --local
git lfs pull
python -m pip install -e .
$env:WDN_RUN_ID = "ltown-replay"
```

Real 模型和各场景 `Leakages/Leak_*.xlsx` 由 Git LFS 管理；基准观测、已有 `Measurements.xlsx`、外部基准压缩包和样本清单为普通 Git 文件。成功克隆仓库不代表 LFS 对象已经下载，运行 Real 场景前确认 INP 是完整模型文件。单漏和多漏目录没有完整的样本工作簿，需要本地生成。

| 环境变量 | 默认值 | 含义 |
| --- | --- | --- |
| `WDN_DATA_ROOT` | 仓库的 `datasets/` | 输入根目录；使用外部数据目录时，该目录应直接包含 `l_town/`，配置仍从仓库读取。 |
| `WDN_RUN_ROOT` | 仓库根目录 | 生成产物根目录，必须位于输入数据和受保护的历史结果目录之外。 |
| `WDN_RUN_ID` | `local` | 运行编号，用于区分独立生成任务。 |

例如将输出保存至空间充足的磁盘：

```powershell
$env:WDN_RUN_ROOT = "D:\WDN_Results"
$env:WDN_RUN_ID = "ltown-replay"
```

下文所有命令以同一运行根目录为基础。年度、PUMP、强弱漏等单独场景拒绝覆盖同名输出，重复执行时应使用不同编号或选择未生成的场景。单漏、多漏批量入口允许在同一编号下校验并跳过完整样本，配置冲突或不完整结果会报错。所有入口都支持 `--dry-run`，用于查看任务而不执行水力求解；年度入口的预览只检查路径是否存在，不能代替完整 INP 格式检查。

### 年度数据生成

`generate-annual` 是八组年度场景的统一入口。它根据年份选择配置、根据模型参数覆盖 INP 名称、根据工况保留或清空泄漏列表。

```powershell
# 预览全部八组年度场景
python -m wdn_ld.leak_detection.methods generate-annual --all --dry-run

# 生成全部八组
python -m wdn_ld.leak_detection.methods generate-annual --all
```

也可以选择部分场景，下面三条是独立的选择示例，避免在同一个编号下重复生成：

```powershell
python -m wdn_ld.leak_detection.methods generate-annual --year 2018 --network Model --condition no-leak
python -m wdn_ld.leak_detection.methods generate-annual --year 2019 --network Real --condition both
python -m wdn_ld.leak_detection.methods generate-annual --network Model --condition leak
```

`--year` 支持 2018、2019；`--network` 支持 Model、Real；`--condition` 支持 leak、no-leak、both。未指定的维度默认包含所有选项。`--all` 不与这些选择参数混用。

### 专项场景与短期基线

使用统一核心的自定义配置模式，可直接运行有明确泄漏记录的专项 YAML 文件。默认输出场景名与配置文件的主文件名相同，也可使用 `--scenario` 指定新名称。

```powershell
python -m wdn_ld.datasets.l_town.scenario_generation.simulation.annual --config PUMP_DMA_AB.yalm
python -m wdn_ld.datasets.l_town.scenario_generation.simulation.annual --config PUMP_DMA_C.yalm
python -m wdn_ld.datasets.l_town.scenario_generation.simulation.annual --config strong_weak_leak_masking.yalm
```

上述命令分别生成 `PUMP_DMA_AB/`、`PUMP_DMA_C/`、`strong_weak_leak_masking/`。生成前可分别添加 `--dry-run` 检查配置、管网及输出位置。

其他自定义场景示例：

```powershell
# 13 天无漏基线，标准测点
python -m wdn_ld.leak_detection.methods generate-annual --config dataset_configuration.yalm --scenario baseline_13d

# 13 天无漏基线，全部用水节点压力
python -m wdn_ld.leak_detection.methods generate-annual --config dataset_configuration.yalm --scenario baseline_13d_full --full-nodes

# p613 和 p461 的双漏对照
python -m wdn_ld.leak_detection.methods generate-annual --config dataset_configuration_upstream.yalm --scenario upstream_two_leaks
```

### 单漏样本复现

单漏入口支持从清单选择全部记录（`--all`），也支持显式指定管道（`--pipe`，可重复）。两种选择方式互斥。`--type both` 在指定管道时生成两种类型，在清单模式下则保留清单中已有的两类记录。

```powershell
# 预览已有清单中的全部 1,514 个样本
python -m wdn_ld.leak_detection.methods simulate --all --dry-run

# 先生成 p100 的两种泄漏样本
python -m wdn_ld.leak_detection.methods simulate --pipe p100 --type both

# 复现清单中的全部样本，使用 2 个并行进程
python -m wdn_ld.leak_detection.methods simulate --all --workers 2
```

指定管道生成的样本与清单样本使用相同的基础配置；若该样本与清单记录完全匹配，后续全量命令会校验并复用已生成结果。添加 `--full-nodes` 可导出全部用水节点压力，输出改为 `full_node_<type>/<pipe>_<type>/`。

### 多漏样本复现

```powershell
# 预览全部 4,005 个样本
python -m wdn_ld.datasets.l_town.scenario_generation.simulation.multiple_leak --all --dry-run

# 三管样本 0：渐进式和突发式
python -m wdn_ld.datasets.l_town.scenario_generation.simulation.multiple_leak --all --count 3 --id 0 --type both

# 三管渐进式样本 200
python -m wdn_ld.datasets.l_town.scenario_generation.simulation.multiple_leak --all --count 3 --id 200 --type incipient

# 全量复现
python -m wdn_ld.datasets.l_town.scenario_generation.simulation.multiple_leak --all --workers 2
```

`--count` 选择 1 至 5 根泄漏管道，`--id` 选择清单中的编号（可重复），`--type` 选择泄漏类型。按 CSV 复现不依赖已有测量文件、随机数或灵敏度矩阵，时间方案和管道顺序直接取自清单。

单漏和多漏全量数据体积较大，原有样本规模估计分别约 9.1 GiB 与 14.4 GiB；新产物同时含 Excel、Pickle 和校验文件，实际空间需求可能更高。建议先预览并试运行少量样本，再根据内存和磁盘空间设置 `--workers`（默认 1）。

### 随机抽样

多漏入口还支持从清单以外生成可重复的新管道组合。此模式需要[定位实验数据](../experimental_results/leak_localization/README.md)中的 `Sensitivity_Matrix.pickle`。程序按每根管道最大响应的传感器划分候选组，从 DMA AB 的不同组中各选一根管道，使用指定随机种子确定组合并排除重复。它与直接复现 CSV 清单是两种独立的生成方式。

```powershell
$env:WDN_RUN_ID = "random-42"
python -m wdn_ld.datasets.l_town.scenario_generation.simulation.multiple_leak --seed 42 --count 3 --samples 10 --type both --dry-run
```

该示例选择 10 组三管组合，每组生成两种泄漏类型。确认额外输入存在后，去掉 `--dry-run` 执行。随机模式使用多漏基础时间参数，而不是清单中的 1d 或 14d profile；`--seed` 不与 `--all` 或 `--id` 混用。

## 输出与读取

### 生成目录

所有新仿真产物统一写入：

```text
<WDN_RUN_ROOT>/datasets/l_town/simulated_scenarios/runs/<WDN_RUN_ID>/
```

`WDN_RUN_ROOT` 默认为仓库根目录。已有场景工作簿位于 `simulated_scenarios/<scenario>/`，而新场景使用运行编号下的隔离目录。生成不会替换已有基准数据或已有场景目录。

年度和专项场景的生成结构：

```text
runs/<run_id>/PUMP_DMA_C/
├── Measurements.xlsx
├── configuration.yalm
├── manifest.json
└── Leakages/
    └── Leak_p257.xlsx
```

单漏和多漏样本的生成结构：

```text
runs/<run_id>/
├── single_leak/
│   └── p100_incipient/
│       ├── Measurements.xlsx
│       ├── Measurements.pickle
│       ├── configuration.yalm
│       ├── manifest.json
│       └── Leak_p100.xlsx
└── multiple_leak/
    ├── 3/0/
    └── 3_abrupt/0/
```

单漏、多漏将各管道泄漏工作簿直接放在对应样本目录下，每个样本仍然是独立的完整水力场景。

### Measurements.xlsx 数据结构

标准水力测量工作簿使用五张工作表，每张表均以 `Timestamp` 为第一列，其余列为相应测点、管道或泄漏节点。每行表示同一时刻的测量记录。

| 工作表名称 | 物理量 | 单位 | 列的含义 |
| --- | --- | --- | --- |
| `Pressures (m)` | 节点压力水头 | m | 压力传感器节点；全节点模式可包含全部原始用水节点。 |
| `Demands (L_h)` | 节点用水量 | L/h | AMR 测点。 |
| `Flows (m3_h)` | 管道或水泵流量 | m³/h | 流量传感器对应的管道或水泵。 |
| `Levels (m)` | 水箱水位 | m | 水箱测点。 |
| `LeakDemands (L_h)` | 泄漏流量 | L/h | 注入的泄漏节点或样本中的泄漏管道；无漏场景只有时间列。 |

例如标准压力表的结构如下，数值仅用于示意：

| Timestamp | n1 | n4 | n31 | … |
| --- | ---: | ---: | ---: | --- |
| 2018-01-01 00:00 | 35.20 | 34.80 | 36.10 | … |
| 2018-01-01 00:05 | 35.18 | 34.77 | 36.05 | … |

相同工作表名称并不保证不同工况的测点顺序或数据完全相同，比较场景时应以时间戳和列名对齐。新生成的普通场景漏量列使用泄漏节点名，如 `p257_leaknode`；单漏、多漏样本按管道编号保存漏量列。

### 泄漏详情、配置与校验文件

| 文件 | 内容 |
| --- | --- |
| `Leak_<pipe>.xlsx` | `Info` 表记录管道编号、最大漏口面积和直径、类型、起止及峰值时间；`Demand (m3_h)` 表记录该管道每个时点的泄漏流量，单位 m³/h。 |
| `configuration.yalm` | 生成时真正生效的模型、时间范围、泄漏事件与测点配置。年度 Model/Real 覆盖和清空泄漏列表等操作均体现在这里。 |
| `manifest.json` | 记录 INP 文件名与 SHA-256、配置来源、时间范围、采样步长、时点数、事件数、测点模式、求解模式、WNTR 版本和输出文件校验值。 |
| `Measurements.pickle` | 单漏、多漏样本额外提供的 Python 序列化测量表字典，与 Excel 中的五张表对应。只应加载可信来源的 Pickle。 |

已有归档工作簿不一定包含新生成器的配置和校验清单。新产物以实际生效配置为依据；清单中的哈希用于确认文件身份与完整性，不能单独证明与既有数据数值一致。

### 数据读取和复现检查

下面的示例直接从 Excel 读取测量表。要复用已有的 Pickle 缓存，请参阅[源数据转换](#源数据转换)。

```python
from pathlib import Path
import pandas as pd

scene = Path("datasets/l_town/simulated_scenarios/PUMP_DMA_C")
tables = pd.read_excel(scene / "Measurements.xlsx", sheet_name=None)
pressure = tables["Pressures (m)"].set_index("Timestamp")
flow = tables["Flows (m3_h)"].set_index("Timestamp")
pressure.index = pd.to_datetime(pressure.index)
flow.index = pd.to_datetime(flow.index)
print(pressure.shape, flow["PUMP_1"].head())
```

[simulation_input()](../leak_detection/methods/paths.py) 按顺序查找当前运行的场景、`<WDN_DATA_ROOT>/l_town/simulated_scenarios/` 下的场景和 `<WDN_DATA_ROOT>/history/l_town/simulated_scenarios/` 下的本地归档。默认数据根为仓库内的 `datasets/`。

读取新生成的数据时，将 `scene` 指向对应运行编号下的场景目录即可。完整复现应核实时间范围、采样点数、事件数、传感器列和物理量单位；对于同一配置生成的产物，还应核对实际 INP 与配置的哈希。若需要与已有工作簿比较，应按时间戳和列名对齐后进行数值比较，而不是仅比较 Excel 文件大小或哈希。

仓库根目录可运行配置与代码测试：

```powershell
python -m unittest discover -s tests -v
```

## 源数据转换

### data_preprocessing 的职责

[data_preprocessing/](data_preprocessing/) 将同名场景的 `Measurements.xlsx` 转成一份 `<场景名>.pickle`，供检测、定位和水力验证重复读取，省去每次解析大型 Excel 工作簿的开销。源工作簿保留在 [simulated_scenarios/](l_town/simulated_scenarios/) 下。

以 C 区水泵响应校准场景为例，输入与缓存的对应关系如下。

```text
datasets/l_town/simulated_scenarios/PUMP_DMA_C/Measurements.xlsx
    ↓ read_dataset()
datasets/data_preprocessing/PUMP_DMA_C.pickle
```

[`__init__.py`](data_preprocessing/__init__.py) 声明 Python 包 `wdn_ld.datasets.data_preprocessing`。[measurements.py](data_preprocessing/measurements.py) 中的 `read_dataset(dir, filename)` 负责读取和转换。`dir` 是场景的父目录，`filename` 是场景目录名，例如 `PUMP_DMA_C`，无需添加扩展名。

### 11 份缓存及其用途

年度场景中的 `<年>` 分别取 `2018` 和 `2019`。下表中的每个文件都保留一个场景的测量数据。

| 来源 | 缓存文件 | 数量 | 下游用途 |
| --- | --- | ---: | --- |
| Model 年度场景 | `leak_dataset_<年>.pickle`、`no_leak_dataset_<年>.pickle` | 4 | 同年有漏与无漏工况配对计算压力差。2018 年无漏缓存还用作泵响应校准和定位的基线。 |
| Real 年度场景 | `real_dataset_<年>.pickle`、`real_no_dataset_<年>.pickle` | 4 | 在 Real 管网下计算同年工况差异，供模型迁移实验使用。 |
| 水泵响应校准 | `PUMP_DMA_AB.pickle`、`PUMP_DMA_C.pickle` | 2 | 分别与 2018 年无漏基线配对，提供 AB、C 两区泵流量和压力的测量数据。 |
| 强漏遮蔽弱漏 | `strong_weak_leak_masking.pickle` | 1 | 验证强漏 `p461` 对弱漏 `p427` 识别的影响。 |

单漏和多漏的 `Measurements.pickle` 由仿真器直接写入各样本目录。`benchmark_observations/` 下的观测工作簿和真值 CSV 也不在这 11 份缓存中。压力差、修正压力差和训练好的泵模型由[泄漏检测流程](../leak_detection/methods/目录结构与复现说明.md)生成，默认保存在 `experimental_results/leak_detection/`。

### 读取测量表

按[运行与复现](#运行与复现)安装项目后，在仓库根目录运行以下 Python 示例。`read_dataset()` 返回以[工作表原名](#measurementsxlsx-数据结构)为键、以 pandas DataFrame 为值的字典。只加载可信来源的 Pickle 文件。

```python
import pandas as pd
from wdn_ld.datasets.data_preprocessing.measurements import read_dataset
from wdn_ld.leak_detection.methods.paths import prepared_input, simulation_input

name = "PUMP_DMA_C"
scene = simulation_input(name)
tables = read_dataset(scene.parent, name)
print(prepared_input(f"{name}.pickle"))

def by_time(table):
    frame = table.set_index("Timestamp") if "Timestamp" in table.columns else table.copy()
    frame.index = pd.to_datetime(frame.index)
    return frame

pressure = by_time(tables["Pressures (m)"])
pump_flow = by_time(tables["Flows (m3_h)"])["PUMP_1"]
print(pressure.shape, pump_flow.head())
```

新转换的工作簿保留 `Timestamp` 列，部分已有缓存已将它设为索引。示例兼容两种布局，只在内存中整理时间索引。跨场景计算压力差或训练模型前，还需核对时间范围、采样间隔和测点名称。

### 缓存复用与更新

在 [检测实验 Notebook](../leak_detection/methods/experiment.ipynb) 中运行第 1、2 节，即可检查并查看这 11 组数据。第 1.1 节列出每个场景的工作簿、Pickle 和处理计划。第 1.2 节按场景检查五张测量表的时间轴、测点和漏量列，复用有效缓存。缓存缺失或无效时，从工作簿重新转换。缺少工作簿时，先调用 [annual.run](l_town/scenario_generation/simulation/annual.py) 按配置补做仿真，再校验和写入缓存。完整流程见 [measurement_overview.py](../leak_detection/methods/rfloma/measurement_overview.py)。

第 2 节展示原始读数、场景均值、年度压力对照、水泵校准与强弱漏量。图片和 CSV 位于 `leak_detection/analysis_outputs/runs/<运行编号>/measurement_overview/`。这些图表使用修正前的测量数据，查看它们无需训练模型。

直接调用 `read_dataset()` 时，默认按以下规则读取数据。传入 `refresh=True` 可强制重新转换，传入 `validate` 回调可在新缓存写入前校验工作表。

- **读取已有场景**时，优先复用缓存。找不到缓存才读取 Excel 的全部工作表并保存。直接替换原目录中的 Excel 不会触发修改时间检查。
- **读取本次运行生成的场景**时，若传入的工作簿位于 `<WDN_RUN_ROOT>/datasets/l_town/simulated_scenarios/runs/<WDN_RUN_ID>/<场景名>/`，会重新转换并更新同名缓存。
- **指定输出根目录**时，缓存写入 `<WDN_RUN_ROOT>/datasets/data_preprocessing/`。读取时优先查找该目录，再查找仓库内的同名缓存。相同输出根下的各个 `WDN_RUN_ID` 共用缓存。需要隔离不同版本时，请使用不同的 `WDN_RUN_ROOT`。

若要逐个读取这 11 个场景并补齐缺少的缓存，可遍历 [paths.py](../leak_detection/methods/paths.py) 中的 `PREPROCESSING_INPUTS`。以下代码按上述规则复用或更新缓存，不运行水力仿真或模型训练。`python -m wdn_ld.leak_detection.methods prepare` 用于拼接已有年度压力差和漏量真值，不会批量转换工作簿。

```python
from pathlib import Path
from wdn_ld.datasets.data_preprocessing.measurements import read_dataset
from wdn_ld.leak_detection.methods.paths import PREPROCESSING_INPUTS, prepared_input, simulation_input

for filename in sorted(PREPROCESSING_INPUTS):
    name = Path(filename).stem
    scene = simulation_input(name)
    read_dataset(scene.parent, name)
    print(prepared_input(filename))
```

单漏和多漏批量仿真的压力差与漏量由定位代码汇总到 `leak_localization/cache/`。管段响应模板、灵敏度矩阵和聚类表位于 `experimental_results/leak_localization/`，详见[定位实验数据](../experimental_results/leak_localization/README.md)。

## 泵响应验证

`datasets/hydraulic_validation/` 保存两份配套的本地 CSV。两表首列都是时间，覆盖 2018 年 1 月 1 日至 1 月 18 日零时，每 5 分钟一个采样点，共 4,903 行。

| 文件 | 数据列 | 作用 |
| --- | --- | --- |
| `pumps_diff_Q.csv` | `PUMP_1` | 提供泵流量差，供模型预测泵引起的压力变化。 |
| `sensors_diff_P.csv` | AB 区 30 个压力传感器 | 提供待修正的压力差，与模型预测值按时间和测点对应。 |

[验证脚本](../leak_detection/methods/dynamic_hydraulic_feature_correction/validation.py)读取已训练的 [`PUMP_AB_model.pickle`](../experimental_results/leak_detection/README.md#泵响应模型)，逐测点扣除预测的泵响应。在仓库根目录运行下面的命令即可检查修正结果的形状。

```powershell
python -c "from wdn_ld.leak_detection.methods.dynamic_hydraulic_feature_correction.validation import validate_ab_pump_response; print(validate_ab_pump_response().shape)"
```

两份表只用于这项验证。训练模型使用 `PUMP_DMA_AB`、`PUMP_DMA_C` 及 2018 无漏基线的测量缓存。验证表不随 Git 分发，使用外部数据根时放在 `<WDN_DATA_ROOT>/hydraulic_validation/`。历史试验保存在本地 `datasets/history/`。

## 外部基准

### LeakDB

[external_benchmarks/leakdb/](external_benchmarks/leakdb/) 是 Leakage Diagnosis Benchmark，保存多管网、多工况下的人工泄漏基准与配套工具。该目录收录 CCWI-WDSA 2018 的 Hanoi 示例、生成程序、MATLAB 基准算法和评分函数，不意味着所有上游网络的完整数据均在本仓库内。其用途是提供独立的泄漏诊断基准场景、参考算法和评价标准，为不同管网与不同泄漏检测方法的对照研究提供依据。

```text
leakdb/
├── README.md
├── BENCHMARK/
├── LICENSE.md/
└── CCWI-WDSA2018/
    ├── Benchmarks/
    │   ├── Hanoi_CMH.zip
    │   └── Hanoi_CMH/Hanoi_CMH.inp
    ├── Dataset_Generator/
    ├── Dataset_Generator_Py3/
    ├── Detection Algorithms/
    ├── Detection Algorithm Results/
    ├── Scoring Function/
    ├── Paper/
    └── main.m
```

| 文件或目录 | 内容 |
| --- | --- |
| `Benchmarks/Hanoi_CMH.zip` | Hanoi 水力泄漏基准样例压缩包；相邻 INP 为对应管网。 |
| `Dataset_Generator/`、`Dataset_Generator_Py3/` | 上游场景生成器及 Python 3 版本；`leakDataset.py` 组织泄漏和水力仿真，`demandGenerator.py` 生成需水模式。 |
| `networks/`、`weekPat_*.mat`、`yearOffset_*.mat`、`wn.pickle` | 生成器配套的管网、周期性用水模式、年度偏移参数及序列化管网对象。 |
| `Detection Algorithms/`、`Detection Algorithm Results/` | MNF、NULL、RAND 三类示例算法及 Hanoi 场景 1–10 的标签结果。 |
| `Scoring Function/`、`main.m` | 上游 MATLAB 评分程序及示例入口。 |
| `Paper/`、`LICENSE.md/` | 上游论文与许可文件。 |

**复现方法：**按照 [LeakDB 原始说明](external_benchmarks/leakdb/README.md)，在 MATLAB 中将工作目录设为 `CCWI-WDSA2018/` 并执行 `main.m` 可进入 Hanoi 示例。Python 生成程序应在各自的生成器目录内执行，先核对源码的 `INP`、场景数量、仿真时长和输出路径；Python 3 目录的说明指定 WNTR 0.2.1，应单独建立兼容环境，不能直接套用 L-Town 的 WNTR 1.2.0。

```powershell
cd datasets/external_benchmarks/leakdb/CCWI-WDSA2018/Dataset_Generator_Py3
# 已安装兼容依赖并检查生成参数后
python leakDataset.py
```

完整上游数据的获取方式以该目录 README 为准。

### LeakG3PD

[external_benchmarks/leakg3pd/](external_benchmarks/leakg3pd/) 是 LeakDB 的扩展版本。其生成方法强调压力与泄漏流量的物理一致性、在管段内部插入泄漏节点、更加多样的用水模式以及不同规模管网的模拟。此处保存生成器与多种管网模型，并非完整上游测量数据集。它提供构造不同拓扑、规模和用水模式下泄漏场景的能力，用于独立的跨管网基准比较与泛化研究，而非 L-Town 年度数据的替代来源。

```text
leakg3pd/
├── README.md
├── LICENSE.md
├── inspectcomplementScenarios050325.py
└── LeakG3PD_Dataset_Generator_Py3/
    ├── leakG3PDDatasetGenerator.py
    ├── demandGenerator.py
    ├── demandGenerator2.py
    ├── networks/
    ├── weekPat_*.mat
    ├── yearOffset_*.mat
    └── wn.pickle
```

| 文件或目录 | 内容 |
| --- | --- |
| `leakG3PDDatasetGenerator.py` | 主生成器，按选定管网和场景参数生成水力数据及泄漏信息。 |
| `demandGenerator.py`、`demandGenerator2.py` | 用水需求模式生成及扩展。 |
| `networks/` | Net1、Hanoi、EPANET Net 3、Balerma、CalibrationNetworks、DMAs、LongTermImprovement、MarchiRural、NJ1、PA1、Water Sensor Network 2、多个 ky 系列及 modena 等管网；部分附有 `.LN` 文件。 |
| `weekPat_*.mat`、`yearOffset_*.mat`、`wn.pickle` | 生成器依赖的需求模式和管网资产。 |
| `inspectcomplementScenarios050325.py` | 上游场景检查与补充工具。 |

**复现方法：**参考 [LeakG3PD 原始说明](external_benchmarks/leakg3pd/README.md) 选择所需管网和数据。生成脚本中的 `INP` 默认选择 Net1，仿真时长默认设置为一年；运行前需要检查相对路径、场景规模、输入模型及兼容依赖。

```powershell
cd datasets/external_benchmarks/leakg3pd/LeakG3PD_Dataset_Generator_Py3
# 在独立的兼容 Python 环境中核对参数后
python leakG3PDDatasetGenerator.py
```

LeakDB 和 LeakG3PD 的上游脚本采用各自的目录和依赖约定，部分路径使用 Windows 分隔符，不能将它们当作 `wdn_ld.datasets.l_town.scenario_generation.simulation` 的入口。其完整环境及全部场景生成未在本项目统一环境中验证；原始 README 与许可文件是获取数据及复现的参考。
