"""Detector variants needed to reproduce the published RFLOMA comparisons."""

import numpy as np
import pandas as pd

from wdn_ld.leak_detection.methods.sequential_fuzzy_leakage_identification.detector import run


def run_no_state(pressure, params, sensors):
    """Disable short Noise intervals within a continuing Leak state."""
    return run(pressure, params, sensors=sensors, tolerate_noise=False)


def run_no_fis(pressure, params, sensors):
    """Use the historical one-sided CUSUM with a reset after any sensor triggers."""
    daily = pressure.resample("D").mean()
    states = {sensor: pd.DataFrame() for sensor in daily.columns}
    baseline = daily.iloc[0].copy()
    cumulative = {sensor: 0.0 for sensor in sensors}
    threshold = params["leak_thresh"]

    for day, values in daily.iterrows():
        alarm = False
        for sensor in sensors:
            state = states[sensor]
            if state.empty:
                for field in ("leak_cum", "leak_base", "detection_flag"):
                    state[field] = np.nan
            value = values[sensor]
            cumulative[sensor] = max(0, cumulative[sensor] + value - baseline[sensor])
            if value < baseline[sensor]:
                baseline[sensor] = value
            state.at[day, "leak_cum"] = cumulative[sensor]
            state.at[day, "leak_base"] = baseline[sensor]
            if cumulative[sensor] >= threshold:
                state.at[day, "detection_flag"] = True
                alarm = True
        if alarm:
            for sensor in sensors:
                baseline[sensor] = values[sensor]
                cumulative[sensor] = 0

    return states, daily, daily.copy()
