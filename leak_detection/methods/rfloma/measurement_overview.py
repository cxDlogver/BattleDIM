"""Inventory, recover and summarize the eleven measurement scenarios used by RFLOMA."""
import pickle
from zipfile import is_zipfile

import numpy as np
import pandas as pd

from wdn_ld.leak_detection.methods import paths
from wdn_ld.datasets.l_town.metadata import DMA_AB_sensors, DMA_C_sensors
from wdn_ld.datasets.data_preprocessing.measurements import read_dataset, time_indexed
from wdn_ld.datasets.l_town.scenario_generation.simulation import annual
from wdn_ld.datasets.l_town.scenario_generation.simulation.generate_annual import annual_plan


SHEETS = ("Pressures (m)", "Demands (L_h)", "Flows (m3_h)", "Levels (m)", "LeakDemands (L_h)")


def scenario_plan():
    """Use the same INP overrides and no-leak flags as generate-annual."""
    plan = {name: (config, network, leakage)
            for config, name, network, leakage in annual_plan()}
    for name in ("pump_calibration_C", "pump_calibration_AB", paths.MASKING_SCENARIO):
        plan[name] = (f"{name}.yalm", None, None)
    if {f"{name}.pickle" for name in plan} != set(paths.PREPROCESSING_INPUTS):
        raise ValueError("The simulation plan and preprocessing cache names disagree.")
    return plan


def _files(name):
    workbook = paths.simulation_input(name) / "Measurements.xlsx"
    cache = paths.prepared_input(f"{name}.pickle")
    return workbook, cache


def inventory(plan):
    rows = []
    for name in plan:
        workbook, cache = _files(name)
        source = workbook.is_file() and is_zipfile(workbook)
        present = cache.is_file() and cache.stat().st_size > 0
        action = "核验缓存" if present else "转换工作簿"
        if not source:
            action = "仿真并转换"
        rows.append({"场景": name, "工作簿": source, "Pickle": present, "计划": action,
                     "源文件": workbook, "缓存文件": cache})
    return pd.DataFrame(rows).set_index("场景")


def _checked_tables(raw, config, leakage):
    """Check complete source coverage before replacing a cache."""
    times = config["times"]
    expected = pd.date_range(times["StartTime"], times["EndTime"], freq="5min")
    if not isinstance(raw, dict):
        raise ValueError("预期为按工作表名称组织的字典")
    tables = {}
    for sheet in SHEETS:
        frame = time_indexed(raw[sheet])
        if not frame.index.equals(expected):
            raise ValueError(f"{sheet} 的起止时间或 5 分钟采样点与配置不一致")
        if not frame.columns.is_unique or not np.isfinite(frame.to_numpy(dtype=float)).all():
            raise ValueError(f"{sheet} 包含重复列、缺失值或非有限数")
        tables[sheet] = frame
    pressure, demands, flows, levels, leaks = tables.values()
    if set(pressure) != set(DMA_AB_sensors + DMA_C_sensors) or "PUMP_1" not in flows:
        raise ValueError("缺少所需的压力传感器或 PUMP_1 流量")
    if demands.empty or "T1" not in levels:
        raise ValueError("缺少节点用水量或 T1 水位")
    events = [] if leakage is False else annual.configured_events(config)
    pipes = {event.split(",")[0].strip() for event in events}
    if {str(col).removesuffix("_leaknode") for col in leaks} != pipes:
        raise ValueError("漏量列与配置中的管段不匹配")
    return tables


def load_scenario(name, spec):
    """Reuse an intact pair, rebuild a missing workbook, or convert only the cache."""
    filename, network, leakage = spec
    config = annual.load_config(filename)
    workbook, cache = _files(name)
    if not workbook.is_file() or not is_zipfile(workbook):
        print(f"{name} 缺少有效工作簿，启动水力仿真…", flush=True)
        folder = annual.run(filename, scenario=name, network=network, leakage=leakage)
        workbook = folder / "Measurements.xlsx"
        action = "仿真并转换"
    elif cache.is_file() and cache.stat().st_size > 0:
        try:
            raw = pd.read_pickle(cache)
            tables = _checked_tables(raw, config, leakage)
        except (OSError, EOFError, ValueError, TypeError, KeyError, AttributeError, ImportError,
                IndexError, pickle.UnpicklingError) as exc:
            print(f"{name} 缓存不可用，改从工作簿重建。原因为 {exc}", flush=True)
            action = "修复缓存"
        else:
            return tables, "复用", workbook, cache
    else:
        action = "转换工作簿"

    # A legacy pressure_reset workbook still maps to the canonical masking cache.
    raw = read_dataset(workbook.parent.parent, workbook.parent.name, refresh=True,
                       validate=lambda data: _checked_tables(data, config, leakage))
    tables = {key: time_indexed(raw[key]) for key in SHEETS}
    return tables, action, workbook, paths.prepared_output(f"{name}.pickle")


def summarize(plan):
    """Reduce one scenario at a time. Keep only daily profiles and selected raw rows."""
    rows, profiles, samples = [], {}, []
    for name, spec in plan.items():
        try:
            tables, action, workbook, cache = load_scenario(name, spec)
        except Exception as exc:
            raise RuntimeError(f"{name} 未能就绪。请检查配置 {spec[0]} 和场景路径。{exc}") from exc
        pressure, demands, flows, levels, leaks = (tables[key] for key in SHEETS)
        series = pd.DataFrame({
            "压力均值_m": pressure.mean(axis=1),
            "AB区压力_m": pressure[DMA_AB_sensors].mean(axis=1),
            "C区压力_m": pressure[DMA_C_sensors].mean(axis=1),
            "泵流量_m3h": flows["PUMP_1"],
            "测点用水量_m3h": demands.sum(axis=1) / 1000,
            "水位_m": levels["T1"],
            "总漏量_m3h": leaks.sum(axis=1) / 1000,
        })
        rows.append({"场景": name, "处理": action, "开始": pressure.index[0], "结束": pressure.index[-1],
                     "采样数": len(pressure), "测压点": pressure.shape[1], "漏量列": leaks.shape[1],
                     **series.mean().to_dict(), "源文件": workbook, "缓存文件": cache})
        if name == paths.MASKING_SCENARIO:
            for col in leaks:
                series[str(col).removesuffix("_leaknode")] = leaks[col] / 1000
        profiles[name] = series.resample("D").mean()
        if name == "leak_dataset_2018":
            samples = series.iloc[:5].copy()
            samples["n54_m"] = pressure["n54"].iloc[:5]
        del tables, pressure, demands, flows, levels, leaks, series
    return pd.DataFrame(rows).set_index("场景"), profiles, samples
