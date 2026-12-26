"""Concurrent leakage diagnostics used by the RFLOMA parameter study."""

import numpy as np
import pandas as pd
import wntr
from wdn_ld.leak_detection.methods.localization_evaluation.geometry import get_coordinate
from wdn_ld.leak_detection.methods.localization_evaluation.scoring import (
    calculate_economic_value,
    generate_detection_correction,
)
from wdn_ld.leak_detection.methods.localization_evaluation.sparse_inversion import (
    compute_leakage_center,
    defuzzify_leak_probability_cluster,
)
from wdn_ld.leak_detection.methods.paths import NETWORKS, prepared_input
from wdn_ld.leak_detection.methods.sequential_fuzzy_leakage_identification.detector import (
    collect_leak_detection_times,
    run,
)


class ConcurrentLeakDiagnostic:
    def __init__(self, year, select_sensors, fix_pressure, fis_params, leak_data, leak_demands=None):
        self.year = year
        self.select_sensors = select_sensors
        self.fix_pressure = fix_pressure
        self.fis_params = fis_params
        self.leak_demands = leak_demands

        self.wn = wntr.network.WaterNetworkModel(f"{NETWORKS}/L-TOWN_v2_Model.inp")
        self.pipe_coords = get_coordinate(self.wn)
        self.pipe_cluster_df = pd.read_csv(prepared_input("pipe_clusters.csv"), index_col=0)
        self.leak_data = leak_data
        self.leak_events = pd.DataFrame(leak_data, columns=["linkID", "startTime", "endTime"])
        # 合并坐标
        self.leak_info = self.leak_events.join(self.pipe_coords, on="linkID")
        # 转换时间格式
        self.leak_info["startTime"] = pd.to_datetime(self.leak_info["startTime"]).dt.normalize()
        self.leak_info["endTime"] = pd.to_datetime(self.leak_info["endTime"]).dt.normalize()

    def detection(self):
        # === 1) 检测 ===
        print(f"（1）利用FIS进行泄漏识别")
        fis_result, day_result_step, self.pressure_result = run(self.fix_pressure, self.fis_params, sensors=self.select_sensors)
        self.leak_flag_times, self.detection_flag_times = collect_leak_detection_times(fis_result)
        pressure_detection = self.pressure_result.loc[list(self.detection_flag_times['time']), self.select_sensors].astype(float)

        max_leak = self.fis_params['max_leak']
        times = pressure_detection.index
        leak_range = list(range(1, max_leak + 1))

        # === 2) 计算所有 k 的结果（始终计算 1..5） ===
        print(f"（2）开始计算每个时间点的泄漏数量")
        self.residual_df = pd.DataFrame(index=times, columns=leak_range, dtype=float)
        self.weights_df = pd.DataFrame(index=self.pipe_coords.index, columns=pd.MultiIndex.from_product([times, leak_range]))
        self.combination_df = pd.DataFrame(index=times, columns=leak_range, dtype=object)

        for t in times:
            v = pressure_detection.loc[t, :]  # series of sensors
            for k in leak_range:
                combo, residual, weights = defuzzify_leak_probability_cluster(
                    sensor_values=v,
                    p=10,
                    sensors=self.select_sensors,
                    lambda_=self.fis_params['lasso_lambda'],
                    leak_count=k
                )
                if isinstance(residual, (list, tuple, np.ndarray)):
                    residual_val = float(residual[0])
                else:
                    residual_val = float(residual)
                self.residual_df.at[t, k] = residual_val
                self.weights_df.loc[:, (t, k)] = weights.reindex(self.pipe_coords.index).fillna(0).astype(float)
                self.combination_df.at[t, k] = combo

        # === 3) 根据 20% 阈值选每个时间的最优 k ===
        print(f"（3）根据阈值选择每个时间点的最优泄漏数量")
        threshold = self.fis_params['lasso_threshold']
        self.best_k_series = pd.Series(index=times, dtype=int)
        self.best_weights_df = pd.DataFrame(index=self.pipe_coords.index, columns=times, dtype=float)
        self.best_combination_series = pd.Series(index=times, dtype=object)

        for t in times:
            res_row = self.residual_df.loc[t].fillna(np.inf)
            chosen_k = max_leak
            for k in range(2, max_leak + 1):
                prev, curr = res_row[k - 1], res_row[k]
                if not np.isfinite(prev) or not np.isfinite(curr):
                    continue
                rel_drop = (prev - curr) / prev if prev != 0 else 0.0
                if rel_drop < threshold:
                    chosen_k = k - 1
                    break
            self.best_k_series[t] = chosen_k
            self.best_weights_df.loc[:, t] = self.weights_df.loc[:, (t, chosen_k)]
            self.best_combination_series[t] = self.combination_df.at[t, chosen_k]

        # === 4) 计算每个时间的泄漏重心 ===
        print(f"（4）计算每个时间点的泄漏重心")
        self.leakage_center = compute_leakage_center(max_leak=max_leak,
                                                     times=times,
                                                     pipe_coords=self.pipe_coords,
                                                     best_k_series=self.best_k_series,
                                                     best_weights_df=self.best_weights_df,
                                                     leak_info=self.leak_info,
                                                     pipe_cluster_df=self.pipe_cluster_df)

        # === 5) 计算每个时间的检测结果 ===
        print(f"（5）计算每个时间点的检测结果")
        self.detection_correction, _ = generate_detection_correction(leakage_center=self.leakage_center,
                                                                  leak_info=self.leak_info,)

        # === 6) 计算经济指标 ===
        print(f"（6）计算经济指标")
        self.result = calculate_economic_value(detection_correction=self.detection_correction,
                                               leak_info=self.leak_info,
                                               leakage_center=self.leakage_center,
                                               leak_demands=self.leak_demands,
                                               )
