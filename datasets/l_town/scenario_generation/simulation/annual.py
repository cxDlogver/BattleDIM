# -*- coding: utf-8 -*-
"""Configured WNTR hydraulic simulation (annual or short-term).

Based on the Dataset Generator, Copyright (C) 2019, KIOS Research Center
of Excellence. Preserve the historical PDD leakage equations and XLSX schema.
"""

import hashlib
import json
import pickle
import tempfile
from math import sqrt
from pathlib import Path

import numpy as np
import pandas as pd
import wntr
import yaml

from wdn_ld.leak_detection.methods.paths import CONFIG_ROOT, network_path, simulation_run_path


def load_config(filename):
    with (CONFIG_ROOT / filename).open(encoding="utf-8") as stream:
        return yaml.safe_load(stream)


def configured_events(config):
    # Historical YAML files have a null list entry on the comment/header line.
    return [entry for entry in (config.get("leakages") or []) if entry is not None]


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.sha256(stream.read()).hexdigest()


def _event_rows(config, timestamps):
    events = []
    seen = set()
    for entry in configured_events(config):
        pipe, start, end, diameter, kind, peak = (
            part.strip() for part in entry.split(",")
        )
        st, et, pt = (
            timestamps.get_loc(pd.Timestamp(value)) for value in (start, end, peak)
        )
        diameter = float(diameter)
        if (pipe in seen or kind not in ("incipient", "abrupt")
                or not np.isfinite(diameter) or diameter <= 0
                or not st <= pt <= et or (kind == "abrupt" and pt != st)):
            raise ValueError(f"Invalid or duplicate leakage event: {entry}")
        seen.add(pipe)
        events.append((pipe, st, et, diameter, kind, pt))
    return events


def _incipient_pattern(count, start, end, peak, diameter):
    """Inclusive end; diameter increases linearly, discharge scales by area."""
    pattern = np.zeros(count, dtype=float)
    # A leak whose peak equals its start is already at full strength.
    ramp = np.arange(1, peak - start + 2, dtype=float) / (peak - start + 1)
    coefficient = 0.75 * sqrt(2 / 1000) * 990.27 * 3.14159
    pattern[start:peak + 1] = coefficient * (diameter * ramp / 2) ** 2
    pattern[peak + 1:end + 1] = coefficient * (diameter / 2) ** 2
    return pattern


def _sample_pattern(count, start, end, peak, diameter):
    """Preserve the original single/multiple sample ramps and WNTR wraparound."""
    # Historical samples used arange with a floating step. For some diameters
    # this includes an extra peak point. A 287-value day repeats at tick 288.
    step = diameter / (peak - start + 1)
    ramp = np.arange(step, diameter, step)
    coefficient = 0.75 * sqrt(2 / 1000) * 990.27 * 3.14159
    return np.concatenate((
        np.zeros(start),
        coefficient * (ramp / 2) ** 2,
        np.full(end - peak + 1, coefficient * (diameter / 2) ** 2),
        np.zeros(max(0, count - end - 2)),
    ))


def _table(frame, columns, timestamps, scale=1):
    # Preserve the configured network's order (as in the original generator).
    # Reject missing or incomplete data instead of silently truncating a year.
    selected = frame.loc[:, columns].mul(scale).round(2).reset_index(drop=True)
    if len(selected) != len(timestamps) or selected.isna().any().any():
        raise RuntimeError("Incomplete hydraulic measurement table.")
    selected.insert(0, "Timestamp", timestamps)
    return selected


def run(filename, *, scenario=None, network=None, leakage=None, full_nodes=False):
    """Simulate a YAML configuration and publish a complete scenario atomically.

    network is an optional INP filename override; leakage=False clears events.
    Without an override, use the configured model and leakage events.
    Never replace an existing scenario; select a different WDN_RUN_ID instead.
    """
    config = load_config(filename)
    if network is not None:
        config["Network"]["filename"] = network
    if leakage is False:
        config["leakages"] = []
    elif leakage is True and not configured_events(config):
        raise ValueError("A leakage scenario needs at least one event.")

    return run_config(config, filename, scenario or Path(filename).stem, full_nodes=full_nodes)


def run_config(config, filename, scenario, *, full_nodes=False):
    """Publish an effective configuration, preserving each dataset's output schema."""
    sample = config.get("format") == "leak_sample"
    inp = network_path(config["Network"]["filename"])
    output = simulation_run_path(scenario)
    if output.exists():
        raise FileExistsError(f"Scenario already exists: {output}; use a new WDN_RUN_ID.")
    if not inp.is_file():
        raise FileNotFoundError(f"Missing network model: {inp}")

    wn = wntr.network.WaterNetworkModel(str(inp))
    for _, node in wn.junctions():
        node.required_pressure = 25
    step = int(wn.options.time.hydraulic_timestep)
    if step <= 0 or wn.options.time.report_timestep != step or wn.options.time.pattern_timestep != step:
        raise ValueError("Hydraulic, report and pattern timesteps must agree.")
    if wn.options.time.report_start != 0:
        raise ValueError("Report start must be zero.")
    start, end = (pd.Timestamp(config["times"][key]) for key in ("StartTime", "EndTime"))
    if end < start or (end - start).total_seconds() % step:
        raise ValueError("Invalid simulation time range or timestep alignment.")
    timestamps = pd.date_range(start, end, freq=pd.Timedelta(seconds=step))
    wn.options.time.duration = (len(timestamps) - 1) * step
    wn.options.hydraulic.demand_model = "PDD"

    # Select sensors before adding leak nodes, including original junctions only.
    def sensors(field, available):
        requested = set(str(value) for value in config[field])
        missing = requested.difference(available)
        if missing:
            raise ValueError(f"Unknown {field}: {sorted(missing)}")
        return [name for name in available if name in requested]

    pressure = sensors("pressure_sensors", wn.node_name_list)
    if full_nodes:
        pressure = list(wn.junction_name_list)
    demand = sensors("amrs", wn.node_name_list)
    levels = sensors("level_sensors", wn.node_name_list)
    flows = sensors("flow_sensors", wn.link_name_list)

    events = _event_rows(config, timestamps)
    records = []
    for pipe, st, et, diameter, kind, pt in events:
        node_name = f"{pipe}_leaknode"
        wn = wntr.morph.split_pipe(wn, pipe, f"{pipe}_Bleak", node_name)
        node = wn.get_node(node_name)
        area = 3.14159 * (diameter / 2) ** 2
        if kind == "incipient":
            make_pattern = _sample_pattern if sample else _incipient_pattern
            pattern = make_pattern(len(timestamps), st, et, pt, diameter)
            wn.add_pattern(node_name, pattern)
            node.demand_timeseries_list[0].base_value = 1
            node.demand_timeseries_list[0].pattern_name = node_name
            node.required_pressure = 100
            node.minimum_pressure = 0
            key = "demand"
        else:
            node.add_leak(wn, discharge_coeff=0.75, area=area,
                          start_time=st * step, end_time=(et + 1) * step)
            key = "leak_demand"
        records.append((pipe, node_name, key, area, diameter, kind, st, et, pt))

    print(f"Simulating {inp.name}: {start} to {end}, {len(events)} events -> {output}")
    results = wntr.sim.WNTRSimulator(wn).run_sim(convergence_error=True)
    expected = np.arange(len(timestamps)) * step
    if not np.array_equal(results.node["pressure"].index.to_numpy(), expected):
        raise RuntimeError("Simulation did not return the complete expected timeline.")

    tables = {
        "Pressures (m)": _table(results.node["pressure"], pressure, timestamps),
        "Demands (L_h)": _table(results.node["demand"], demand, timestamps, 3600000),
        "Flows (m3_h)": _table(results.link["flowrate"], flows, timestamps, 3600),
        "Levels (m)": _table(results.node["pressure"], levels, timestamps),
    }
    leak_table = pd.DataFrame({"Timestamp": timestamps})
    for pipe, node_name, key, *_ in records:
        leak_table[pipe if sample else node_name] = _table(
            results.node[key], [node_name], timestamps, 3600000
        )[node_name]
    tables["LeakDemands (L_h)"] = leak_table

    # Write in an adjacent temporary directory; incomplete runs are not inputs.
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".annual-", dir=output.parent) as temp:
        staging = Path(temp) / "scenario"
        staging.mkdir()
        if sample:
            leakages_dir = staging
            with (staging / "Measurements.pickle").open("wb") as stream:
                pickle.dump(tables, stream)
        else:
            leakages_dir = staging / "Leakages"
            leakages_dir.mkdir()
        for pipe, node_name, key, area, diameter, kind, st, et, pt in records:
            info = pd.DataFrame({
                "Description": ["Leak Pipe", "Leak Area", "Leak Diameter", "Leak Type",
                                "Leak Start", "Leak End", "Peak Time"],
                "Value": [pipe, str(area), str(diameter), kind, str(timestamps[st]),
                          str(timestamps[et]), str(timestamps[pt])],
            })
            series = _table(results.node[key], [node_name], timestamps, 3600)
            with pd.ExcelWriter(leakages_dir / f"Leak_{pipe}.xlsx", engine="xlsxwriter") as writer:
                info.to_excel(writer, sheet_name="Info", index=False)
                series.rename(columns={node_name: pipe}).to_excel(
                    writer, sheet_name="Demand (m3_h)", index=False)
        with pd.ExcelWriter(staging / "Measurements.xlsx", engine="xlsxwriter") as writer:
            for name, table in tables.items():
                table.to_excel(writer, sheet_name=name, index=False)
        with (staging / "configuration.yalm").open("w", encoding="utf-8") as stream:
            yaml.safe_dump(config, stream, sort_keys=False, allow_unicode=True)
        manifest = {
            "network": inp.name, "network_sha256": _digest(inp),
            "source_configuration": str(filename),
            "start": str(start), "end": str(end), "step_seconds": step,
            "samples": len(timestamps), "leak_events": len(events),
            "full_nodes": full_nodes, "demand_model": "PDD",
            "wntr_version": wntr.__version__,
            "configuration_sha256": _digest(staging / "configuration.yalm"),
            "measurements_sha256": _digest(staging / "Measurements.xlsx"),
        }
        if sample:
            manifest["pickle_sha256"] = _digest(staging / "Measurements.pickle")
        (staging / "manifest.json").write_text(
            json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        if output.exists():
            raise FileExistsError(f"Scenario already exists: {output}")
        staging.rename(output)
    return output


if __name__ == "__main__":
    from wdn_ld.datasets.l_town.scenario_generation.simulation.generate_annual import main
    main()
