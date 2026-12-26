"""L-Town dataset metadata: sensor zones and annual leakage events.

The annual scenario configurations are the source of event dates. Sensor
definitions are available without reading any YAML file; leakage events are
loaded lazily on first access. Preserve historical sensor order because
downstream matrices and estimators use it.
"""
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

import yaml

# 年份到年度场景配置文件的映射，仿真入口与实验模块读取同一份 YAML。
ANNUAL_CONFIGS = {
    2018: "dataset_configuration_historical.yalm",
    2019: "dataset_configuration_evaluation.yalm",
}

# L-Town 配置目录固定在数据集目录内，不反向依赖泄漏检测模块的路径工具。
CONFIG_ROOT = Path(__file__).resolve().parent / "scenario_generation" / "configuration"

# DMA AB（低区合区）的 30 个压力测压点。顺序是下游约定：
# 灵敏度矩阵、聚类和压力均值都按此顺序索引，不要随意重排。
DMA_AB_sensors = ['n54', 'n105', 'n114', 'n163', 'n188', 'n288', 'n296', 'n332', 'n342', 'n410', 'n415', 'n429',
                  'n458', 'n469', 'n495', 'n506', 'n516', 'n519', 'n549', 'n613', 'n636', 'n644', 'n679', 'n722',
                  'n726', 'n740', 'n752', 'n769', 'n229', 'n215']

# DMA C（高区）的 3 个压力测压点。
DMA_C_sensors = ['n1', 'n4', 'n31']


def load_annual_config(year):
    """Load the same annual configuration used by the simulation entrypoint."""
    # 直接读取仿真入口使用的年度 YAML，不另存事件副本，避免两处定义不一致。
    with (CONFIG_ROOT / ANNUAL_CONFIGS[year]).open(encoding="utf-8") as stream:
        return yaml.safe_load(stream)


def annual_events(config):
    """Extract [pipe, start, end] while retaining the YAML event order."""
    events = []
    for entry in config.get("leakages") or []:
        if entry is None:
            continue
        # YAML 每条事件为 "linkID, startTime, endTime, leakDiameter, leakType, peakTime"，
        # 这里只保留评分与识别需要的管段和起止时间，顺序与配置保持一致。
        pipe, start, end, diameter, kind, peak = (
            field.strip() for field in entry.split(",")
        )
        events.append([pipe, start, end])
    return events


def merge_events(first, second, *, step_minutes=5):
    """Merge adjacent periods of the same pipe across the year boundary.

    Preserve the original event order, keep separated recurring leaks apart,
    and copy the rows so annual truth remains unchanged.
    """
    # 复制第一年的行，合并时只修改副本，保留年度原始事件清单不变。
    merged = [list(event) for event in first]
    prior = {event[0]: event for event in merged}
    for event in second:
        pipe, start, end = event
        previous = prior.get(pipe)
        # 同管段且前一段结束时刻加 5 分钟正好落在下一段开始时刻时，视为跨年连续泄漏并延长结束时间。
        if (previous is not None
                and datetime.fromisoformat(previous[2]) + timedelta(minutes=step_minutes)
                == datetime.fromisoformat(start)):
            previous[2] = end
        else:
            # 时间不相接（如重复出现但中间有间隔）则作为新事件追加到末尾。
            merged.append(list(event))
    return merged


def _validate_sensors(config):
    # 核对年度 YAML 中的压力测点与代码里的 AB、C 两区清单在数量和集合上一致。
    configured = list(map(str, config["pressure_sensors"]))
    sensors = DMA_AB_sensors + DMA_C_sensors
    if len(configured) != len(sensors) or set(configured) != set(sensors):
        raise ValueError("Annual configuration and benchmark sensor definitions disagree.")


@lru_cache(maxsize=None)
def _year_events(year):
    config = load_annual_config(year)
    _validate_sensors(config)
    return annual_events(config)


@lru_cache(maxsize=None)
def _merged_events():
    return merge_events(_year_events(2018), _year_events(2019))


_LAZY_EVENTS = {
    "leak_2018_data": lambda: list(_year_events(2018)),
    "leak_2019_data": lambda: list(_year_events(2019)),
    "leak_data": lambda: list(_merged_events()),
}


def __getattr__(name):
    # 仅在访问泄漏事件属性时才读取并校验年度配置，单独使用传感器清单不触碰 YAML。
    if name in _LAZY_EVENTS:
        return _LAZY_EVENTS[name]()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(list(globals()) + list(_LAZY_EVENTS))
