"""Update the hydraulic pressure baseline from SFLI state feedback."""

import numpy as np
import pandas as pd


def apply_baseline_feedback(fix_pressure_2, correction_value, fis_result, sensors, start_dt, end_dt, flag):
    for colname in sensors:
        rng = pd.date_range(start=start_dt, end=end_dt, freq='D')
        for d in rng:
            if d not in fis_result[colname].index:
                placeholder = fis_result[colname].iloc[[-1]].copy()
                placeholder.index = [d]
                placeholder.loc[d, :] = placeholder.loc[placeholder.index[0], :].where(
                    pd.notna(placeholder.loc[placeholder.index[0], :]), np.nan)
                fis_result[colname] = pd.concat([fis_result[colname], placeholder])
            fis_result[colname].at[d, 'model_correction'] = True
        if flag == 'Leak':
            correction_value.loc[end_dt:, colname] += fix_pressure_2.loc[end_dt, colname]
            fix_pressure_2.loc[:, colname] -= (fix_pressure_2.loc[end_dt, colname])
        elif flag == 'End':
            correction_value.loc[end_dt:, colname] += (fix_pressure_2.loc[end_dt, colname])
            fix_pressure_2.loc[:, colname] -= (fix_pressure_2.loc[end_dt, colname])
        else:
            current_vals = fix_pressure_2.loc[end_dt, sensors]
            v_min = current_vals.min()
            if v_min < 0:
                for colname in sensors:
                    fix_pressure_2.loc[:, colname] -= v_min
                    correction_value.loc[end_dt:, colname] += v_min
