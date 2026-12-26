"""Produce alarm-time pressure handoffs for the localization stage."""

import pickle

from wdn_ld.leak_detection.methods.ablation_studies.detectors import run_no_fis, run_no_state
from wdn_ld.leak_detection.methods.benchmark import DMA_AB_sensors, DMA_C_sensors
from wdn_ld.leak_detection.methods.paths import handoff_output, prepared_input
from wdn_ld.leak_detection.methods.rfloma.cases import CASES, ZONES

from .detector import collect_leak_detection_times, run
from .fuzzy_inference import init_fis_params


def identify_zone(zone, pressure, variant):
    sensors = DMA_AB_sensors if zone == "AB" else DMA_C_sensors
    detect = {"no-fis": run_no_fis, "no-state": run_no_state}.get(variant, run)
    states, _, corrected = detect(pressure, init_fis_params(zone), sensors=sensors)
    _, alarms = collect_leak_detection_times(states)

    # The published no-removal control changes only the pressure used for localization.
    spatial_pressure = pressure.resample("D").mean() if variant == "no-removal" else corrected
    alarm_pressure = spatial_pressure.loc[list(alarms["time"]), sensors].astype(float)
    return states, corrected, alarm_pressure, alarms


def identify_case(name, *, pressure=None):
    """Run both zones using the case's prepared pressure or a supplied working copy."""
    case = CASES[name]
    if pressure is None:
        with prepared_input(case.pressure_file).open("rb") as stream:
            pressure = pickle.load(stream)
    handoffs = {zone: identify_zone(zone, pressure, case.variant) for zone in ZONES}
    for zone, handoff in handoffs.items():
        path = handoff_output(case.handoff_file(zone))
        with path.open("wb") as stream:
            pickle.dump(handoff, stream)
        print(f"{name} {zone}: {len(handoff[-1])} alarms -> {path}", flush=True)
