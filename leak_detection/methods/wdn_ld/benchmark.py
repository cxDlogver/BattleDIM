"""Shared L-Town benchmark metadata and continuous leakage event periods.

The annual scenario configurations are the source of event dates. Preserve
historical sensor order because downstream matrices and estimators use it.
"""
from datetime import datetime, timedelta

import yaml

from wdn_ld.paths import CONFIG_ROOT

ANNUAL_CONFIGS = {
    2018: "dataset_configuration_historical.yalm",
    2019: "dataset_configuration_evaluation.yalm",
}

DMA_AB_sensors = ['n54', 'n105', 'n114', 'n163', 'n188', 'n288', 'n296', 'n332', 'n342', 'n410', 'n415', 'n429',
                  'n458', 'n469', 'n495', 'n506', 'n516', 'n519', 'n549', 'n613', 'n636', 'n644', 'n679', 'n722',
                  'n726', 'n740', 'n752', 'n769', 'n229', 'n215']

DMA_C_sensors = ['n1', 'n4', 'n31']


def load_annual_config(year):
    """Load the same annual configuration used by the simulation entrypoint."""
    with (CONFIG_ROOT / ANNUAL_CONFIGS[year]).open(encoding="utf-8") as stream:
        return yaml.safe_load(stream)


def annual_events(config):
    """Extract [pipe, start, end] while retaining the YAML event order."""
    events = []
    for entry in config.get("leakages") or []:
        if entry is None:
            continue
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
    merged = [list(event) for event in first]
    prior = {event[0]: event for event in merged}
    for event in second:
        pipe, start, end = event
        previous = prior.get(pipe)
        if (previous is not None
                and datetime.fromisoformat(previous[2]) + timedelta(minutes=step_minutes)
                == datetime.fromisoformat(start)):
            previous[2] = end
        else:
            merged.append(list(event))
    return merged


def _validate_sensors(config):
    configured = list(map(str, config["pressure_sensors"]))
    sensors = DMA_AB_sensors + DMA_C_sensors
    if len(configured) != len(sensors) or set(configured) != set(sensors):
        raise ValueError("Annual configuration and benchmark sensor definitions disagree.")


_historical = load_annual_config(2018)
_evaluation = load_annual_config(2019)
_validate_sensors(_historical)
_validate_sensors(_evaluation)

leak_2018_data = annual_events(_historical)
leak_2019_data = annual_events(_evaluation)
leak_data = merge_events(leak_2018_data, leak_2019_data)
