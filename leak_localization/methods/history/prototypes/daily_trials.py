"""
多泄漏仿真 + 聚类稀疏定位 + 性能统计 的整体框架

整体流程：
1) 生成一天时间的渐进泄漏数据（泄漏数 1~5，泄漏管道随机）
2) 读取/保存水力数据，调用聚类 + 稀疏反演算法进行检测
3) 循环进行“生成 + 检测 + 统计”，每轮更新 tpr/fpr/success 等指标
"""

import numpy as np
import os
import pandas as pd
import pickle
import wntr
import yaml
from wdn_ld.data_preprocessing.benchmark import DMA_AB_sensors, DMA_C_sensors
from wdn_ld.localization_evaluation.geometry import get_coordinate
from wdn_ld.localization_evaluation.scoring import (
    calculate_economic_value,
    generate_detection_correction,
)
from wdn_ld.localization_evaluation.sparse_inversion import (
    compute_leakage_center,
    leak_probability_cluster,
)
from wdn_ld.paths import (
    LOCALIZATION,
    NETWORKS,
    SARLL_CONFIG,
    input_directory,
    output_directory,
    prepared_input,
)


# ====== 你自己已有的工具 / 类，根据实际路径改 import ======
from wdn_ld.sarll.algorithm import TwoStageLeakLocator
import shutil
from math import sqrt
import time


conf_path = SARLL_CONFIG
# 导入管网配置
with open(conf_path, "r") as f:
    wn_config = yaml.safe_load(f)
inp_file = f"{NETWORKS}/L-TOWN_v2_Model_PumpAuto.inp"
wn = wntr.network.WaterNetworkModel(inp_file)

pipe_cluster_df = pd.read_csv(prepared_input("pipe_clusters.csv"), index_col=0)
cluster_sens_df = pd.read_csv(prepared_input("cluster_sensitivity_vectors.csv"), index_col=0)
with open(prepared_input("Sensitivity_Matrix.pickle"),'rb') as f:
    sensor_sort = pickle.load(f)
no_leak_dataset_file = prepared_input("no_leak_dataset_2018.pickle")
with open(no_leak_dataset_file, "rb") as f:
    no_leak_dataset = pickle.load(f)
no_leak_pressure = no_leak_dataset['Pressures (m)']
pipe_coords = get_coordinate(wn)

# ============================================================
# 0. 初始化：管网 / 坐标 / 敏感度 / 聚类结果 / 两阶段反演器
# ============================================================
class Leak_Generatior:
    def __init__(self):

        self.start_time = pd.Timestamp(wn_config['times']['StartTime']) # 模拟开始时间
        self.end_time = pd.Timestamp(wn_config['times']['EndTime']) # 模拟结束时间
        self.leak_start_time = pd.Timestamp(wn_config['times']['LeakStartTime']) # 泄漏开始时间
        self.leak_end_time = pd.Timestamp(wn_config['times']['LeakEndTime']) # 泄漏结束时间
        self.leak_peak_time = pd.Timestamp(wn_config['times']['LeakPeakTime']) # 泄漏峰值时间
        self.leak_type = ['incipient']
        self.leak_diameter_range = [0.01]
        self.base_minute_step = 5 # 基础时间步长，单位：分钟
        self.Mode_Simulation = "PDD" # 模拟模式
        self.inp_file = inp_file
        self.pressure_sensors = wn_config['pressure_sensors']
        self.amrs = wn_config['amrs']
        self.flow_sensors = wn_config['flow_sensors']
        self.level_sensors = wn_config['level_sensors']

    def init_wn(self):

        """ 初始化管网 """
        wn = wntr.network.WaterNetworkModel(self.inp_file)
        for name, node in wn.junctions():
            node.required_pressure = 25
        wn.options.time.hydraulic_timestep = self.base_minute_step * 60
        wn.options.time.pattern_timestep = self.base_minute_step * 60
        wn.options.time.report_timestep = self.base_minute_step * 60
        wn.options.time.quality_timestep = self.base_minute_step * 60
        wn.options.time.duration = (self.end_time - self.start_time).total_seconds()
        wn.options.hydraulic.demand_model = self.Mode_Simulation

        self.time_step = round(wn.options.time.hydraulic_timestep)
        self.time_stamp = pd.date_range(self.start_time, self.end_time, freq=f"{self.base_minute_step}min")
        self.TIMESTEPS = int(wn.options.time.duration / wn.options.time.hydraulic_timestep)
        return wn

    def create_folder(self, _path_):
        """ 创建文件夹 """
        try:
            if os.path.exists(_path_):
                shutil.rmtree(_path_)
            os.makedirs(_path_)
        except Exception as error:
            pass

    def generate_leak(self, pipe_names, type, leak_num, id):
        leak_node = {}
        leak_diameter = {}
        leak_area = {}
        leak_type = {}
        leak_starts = {}
        leak_ends = {}
        leak_peak_time = {}
        leak_param = {}

        """ 生成泄漏 """

        wn = self.init_wn()
        ST = self.time_stamp.get_loc(self.leak_start_time) # 泄漏开始时间点
        ET = self.time_stamp.get_loc(self.leak_end_time) # 泄漏结束时间点
        PT = self.time_stamp.get_loc(self.leak_peak_time) # 泄漏峰值时间点
        print(f"generate {pipe_names} leak diameter")
        for pipe_name in pipe_names:
            node_leak = f"{pipe_name}_leaknode"
            wn = wntr.morph.split_pipe(wn, pipe_name, f'{pipe_name}_bleak', node_leak)

            leak_node[pipe_name] = wn.get_node(node_leak)
            leak_diameter[pipe_name] = np.random.choice(self.leak_diameter_range) # 泄漏直径
            leak_type[pipe_name] = type
            leak_area[pipe_name] = 3.14159 * (leak_diameter[pipe_name] / 2) ** 2

            # 如果是 incipient 泄漏
            if type == "incipient":
                ET = ET
                PT = PT
                required_pressure = 100

                # incipient 泄漏逐步增加
                leak_param[pipe_name] = 'demand'
                leak_node[pipe_name].required_pressure = required_pressure
                increment_leak_diameter = leak_diameter[pipe_name] / (PT - ST)
                increment_leak_diameter = np.arange(increment_leak_diameter, leak_diameter[pipe_name], increment_leak_diameter)
                increment_leak_area = 0.75 * sqrt(2 / 1000) * 990.27 * 3.14159 * (increment_leak_diameter / 2) ** 2
                leak_magnitude = 0.75 * sqrt(2 / 1000) * 990.27 * leak_area[pipe_name]
                pattern_array = [0] * (ST) + increment_leak_area.tolist() + [leak_magnitude] * (ET - PT + 1) + [0] * (
                self.TIMESTEPS - ET)

                # basedemand
                leak_node[pipe_name].demand_timeseries_list[0]._base = 1
                pattern_name = f'{str(leak_node[pipe_name])}'
                wn.add_pattern(pattern_name, pattern_array)
                leak_node[pipe_name].demand_timeseries_list[0].pattern_name = pattern_name
                leak_node[pipe_name].required_pressure = required_pressure
                leak_node[pipe_name].minimum_pressure = 0

                # save times of leak
                leak_starts[pipe_name] = self.time_stamp[ST]
                leak_starts[pipe_name] = leak_starts[pipe_name]._date_repr + ' ' + leak_starts[pipe_name]._time_repr
                leak_ends[pipe_name] = self.time_stamp[ET - 1]
                leak_ends[pipe_name] = leak_ends[pipe_name]._date_repr + ' ' + leak_ends[pipe_name]._time_repr
                leak_peak_time[pipe_name] = self.time_stamp[PT - 1]._date_repr + ' ' + self.time_stamp[PT - 1]._time_repr

            # 如果是 abrupt
            else:
                leak_param[pipe_name] = 'leak_demand'
                PT = ST

                leak_node[pipe_name]._leak_end_control_name = str(pipe_name) + 'end'
                leak_node[pipe_name]._leak_start_control_name = str(pipe_name) + 'start'

                leak_node[pipe_name].add_leak(wn, discharge_coeff=0.75,
                                           area=leak_area[pipe_name],
                                           start_time=ST * self.time_step,
                                           end_time=(ET + 1) * self.time_step)

                leak_starts[pipe_name] = self.time_stamp[ST]
                leak_starts[pipe_name] = leak_starts[pipe_name]._date_repr + ' ' + leak_starts[pipe_name]._time_repr
                leak_ends[pipe_name] = self.time_stamp[ET]
                leak_ends[pipe_name] = leak_ends[pipe_name]._date_repr + ' ' + leak_ends[pipe_name]._time_repr
                leak_peak_time[pipe_name] = self.time_stamp[PT]._date_repr + ' ' + self.time_stamp[PT]._time_repr

        sim = wntr.sim.WNTRSimulator(wn)
        results = sim.run_sim()
        if results.node["pressure"].empty:
            print("Negative pressures.")
            return -1

        leakage_folder = f"{RESULTS_FOLDER}/{leak_num}/{id}/"
        self.create_folder(leakage_folder)  # 生成泄漏文件夹
            # Create leak XLS files
        decimal_size = 2
        if results:
            # Create CSV files
            for leak_i in leak_node.keys():
                if 'leaknode' in str(leak_node[leak_i]):
                    NODEID = str(leak_node[leak_i]).split('_')[0]
                totals_info = {'Description': ['Leak Pipe', 'Leak Area', 'Leak Diameter', 'Leak Type', 'Leak Start',
                                               'Leak End', 'Peak Time'],
                               'Value': [NODEID, str(leak_area[leak_i]), str(leak_diameter[leak_i]),
                                         leak_type[leak_i],
                                         str(leak_starts[leak_i]), str(leak_ends[leak_i]), str(leak_peak_time[leak_i])]}

                leaks = results.node[leak_param[leak_i]][str(leak_node[leak_i])].values
                # Convert m^3/s (wntr default units) to m^3/h
                # https://wntr.readthedocs.io/en/latest/units.html#epanet-unit-conventions
                leaks = [elem * 3600 for elem in leaks]
                leaks = [round(elem, decimal_size) for elem in leaks]
                leaks = leaks[:len(self.time_stamp)]

                total_Leaks = {'Timestamp': self.time_stamp}
                total_Leaks[NODEID] = leaks
                df1 = pd.DataFrame(totals_info)
                df2 = pd.DataFrame(total_Leaks)
                file_path = f'{leakage_folder}\\Leak_{NODEID}.xlsx'

                # 使用 with 语句来确保自动关闭
                with pd.ExcelWriter(file_path, engine='xlsxwriter') as writer:
                    df1.to_excel(writer, sheet_name='Info', index=False)
                    df2.to_excel(writer, sheet_name='Demand (m3_h)', index=False)
                    # 不需要手动调用 save 或 close，with 块结束时会自动保存并关闭

            # Create xlsx file with Measurements
            total_pressures = {'Timestamp': self.time_stamp}
            total_demands = {'Timestamp': self.time_stamp}
            total_flows = {'Timestamp': self.time_stamp}
            total_levels = {'Timestamp': self.time_stamp}
            total_leak_demand = {'Timestamp': self.time_stamp}
            for j in range(0, wn.num_nodes):
                node_id = wn.node_name_list[j]
                if node_id in self.pressure_sensors:
                    pres = results.node['pressure'][node_id]
                    pres = pres[:len(self.time_stamp)]
                    pres = [round(elem, decimal_size) for elem in pres]
                    total_pressures[node_id] = pres

                if node_id in self.amrs:
                    dem = results.node['demand'][node_id]
                    dem = dem[:len(self.time_stamp)]
                    dem = [elem * 3600 * 1000 for elem in dem]  # CMH / L/s
                    dem = [round(elem, decimal_size) for elem in dem]  # CMH / L/s
                    total_demands[node_id] = dem

                if node_id in self.level_sensors:
                    level_pres = results.node['pressure'][node_id]
                    level_pres = level_pres[:len(self.time_stamp)]
                    level_pres = [round(elem, decimal_size) for elem in level_pres]
                    total_levels[node_id] = level_pres

            for leak_i in leak_node.keys():
                if 'leaknode' in str(leak_node[leak_i]):
                    if 'incipient' in leak_type[leak_i]:
                        node_id = str(leak_node[leak_i])
                        leak_demand = results.node['demand'][node_id]
                        leak_demand = leak_demand[:len(self.time_stamp)]
                        leak_demand = [elem * 3600 * 1000 for elem in leak_demand]  # CMH / L/s
                        leak_demand = [round(elem, decimal_size) for elem in leak_demand]  # CMH / L/s
                        total_leak_demand[node_id.split("_")[0]] = leak_demand
                    else:
                        node_id = str(leak_node[leak_i])
                        leak_demand = results.node['leak_demand'][node_id]
                        leak_demand = leak_demand[:len(self.time_stamp)]
                        leak_demand = [elem * 3600 * 1000 for elem in leak_demand]  # CMH / L/s
                        leak_demand = [round(elem, decimal_size) for elem in leak_demand]  # CMH / L/s
                        total_leak_demand[node_id.split("_")[0]] = leak_demand

            for j in range(0, wn.num_links):
                link_id = wn.link_name_list[j]

                if link_id not in self.flow_sensors:
                    continue
                flows = results.link['flowrate'][link_id]
                flows = [elem * 3600 for elem in flows]
                flows = [round(elem, decimal_size) for elem in flows]
                flows = flows[:len(self.time_stamp)]
                total_flows[link_id] = flows

            # Create a Pandas dataframe from the data.
            df1 = pd.DataFrame(total_pressures)
            df2 = pd.DataFrame(total_demands)
            df3 = pd.DataFrame(total_flows)
            df4 = pd.DataFrame(total_levels)
            df5 = pd.DataFrame(total_leak_demand)

            # 保存一份pickle
            with open(f'{leakage_folder}Measurements.pickle', 'wb') as f:
                pickle.dump({
                    'Pressures (m)': df1,
                    'Demands (L_h)': df2,
                    'Flows (m3_h)': df3,
                    'Levels (m)': df4,
                    'LeakDemands (L_h)': df5
                }, f)

            # Create a Pandas Excel writer using XlsxWriter as the engine.
            writer = pd.ExcelWriter(f'{leakage_folder}Measurements.xlsx', engine='xlsxwriter')

            # Convert the dataframe to an XlsxWriter Excel object.
            # Pressures (m), Demands (m^3/h), Flows (m^3/h), Levels (m)
            df1.to_excel(writer, sheet_name='Pressures (m)', index=False)
            df2.to_excel(writer, sheet_name='Demands (L_h)', index=False)
            df3.to_excel(writer, sheet_name='Flows (m3_h)', index=False)
            df4.to_excel(writer, sheet_name='Levels (m)', index=False)
            df5.to_excel(writer, sheet_name='LeakDemands (L_h)', index=False)

            # Close the Pandas Excel writer and output the Excel file.
            writer.close()
        else:
            print('Results empty.')
            return -1


# 全局一个生成器实例 & 各泄漏数下的当前编号记录
leak_generator = Leak_Generatior()
idxs = [0, 0, 0, 0, 0]   # 对应 leak_num = 1..5
RESULTS_FOLDER = input_directory(LOCALIZATION, "daily_trials")
# RESULTS_FOLDER = f"./results2"
RESULT_PATH = output_directory(LOCALIZATION, "sarll_daily")
os.makedirs(RESULT_PATH, exist_ok=True)
current_leak_num = 1

# ============================================================
# 1. 场景生成：一天渐进泄漏（1~max_leak_num，随机位置）
# ============================================================
def generate_one_day_scenarios(max_leak_num=5, leak_type="incipient"):
    """
    随机选取 leak_num ∈ [1, max_leak_num] 个管段，
    在它们上生成一个“一天渐进泄漏”场景。
    返回 (leak_num, idx) 以及场景路径。
    """
    pipes = pipe_cluster_df.index.tolist()
    leak_num = np.random.randint(1, max_leak_num + 1)
    pipe_name = np.random.choice(pipes, leak_num, replace=False)

    idxs[leak_num - 1] += 1
    idx = idxs[leak_num - 1]
    scenario_folder = os.path.join(RESULTS_FOLDER,
                                   str(leak_num),
                                   str(idx))
    if not os.path.exists(scenario_folder):
        leak_generator.generate_leak(pipe_name, leak_type, leak_num, idx)
    print(f"[GEN] leak_num = {leak_num}, idx = {idx}")

    return leak_num, idx, scenario_folder


# ============================================================
# 2. 单场景检测：稀疏反演 + 泄漏中心 + 经济价值
# ============================================================

def run_detection_for_scenario(
    locator: TwoStageLeakLocator,
    max_leak: int = 5,
    leak_type: str = "incipient",
):
    """
    对单个随机生成的场景做检测：
      - 先通过 generate_one_day_scenarios 生成一个场景
      - 然后读取 Measurements.pickle，做压力差 & 稀疏定位
      - 输出 detection_correction / economic_value 等
    """
    leak_start_time = "2018-01-01 00:00"
    leak_end_time = "2018-01-15 00:00"

    leak_num, idx, scenario_folder = generate_one_day_scenarios(
        max_leak_num=max_leak,
        leak_type=leak_type,
    )
    filename = os.path.join(scenario_folder, "Measurements.pickle")

    # --- 1) 读取水力数据 & 统一时间尺度 ---
    with open(filename, 'rb') as f:
        leak_dataset = pickle.load(f)
        for item in leak_dataset:
            leak_dataset[item].set_index("Timestamp", inplace=True)
            leak_dataset[item].index = pd.to_datetime(leak_dataset[item].index)

        pressure = (no_leak_pressure - leak_dataset['Pressures (m)']).dropna()
        demand = leak_dataset['LeakDemands (L_h)']

    pressure_detection = pressure.resample("D").mean()
    times = pressure_detection.index[0:1]     # 一天内所有日尺度点（一般是 1 个）

    # --- 2) 泄漏需求 & 真实泄漏管道 ---
    leak_demands = demand
    leak_pipes = list(leak_demands.columns)
    leak_data = [[pid, leak_start_time, leak_end_time] for pid in leak_pipes]
    print("true cluster:", pipe_cluster_df.loc[leak_pipes, "cluster"])

    # --- 3) 对每个时间 t 做两阶段反演（locator 内部自行选择 K） ---
    # best_k_series = pd.Series(index=times, dtype=int)
    # best_weights_df = pd.DataFrame(index=pipe_coords.index, columns=times, dtype=float)
    # best_combination_series = pd.Series(index=times, dtype=object)
    #
    # for t in times:
    #     v = pressure_detection.loc[t]   # v: Series, index = 传感器 ID
    #     best_k, best_combo, best_residual, best_weights = locator.run(v)
    #     best_k_series[t] = best_k
    #     best_combination_series[t] = best_combo
    #     best_weights_df[t] = best_weights.reindex(pipe_coords.index).fillna(0.0)
    # print("best_combination_series:", best_combination_series)

    leak_range = range(1, max_leak + 1)
    residual_df = pd.DataFrame(index=times, columns=leak_range, dtype=float)
    weights_df = pd.DataFrame(
        index=pipe_coords.index,
        columns=pd.MultiIndex.from_product([times, leak_range]),
        dtype=float
    )
    combination_df = pd.DataFrame(index=times, columns=leak_range, dtype=object)

    threshold = 0.05  # 相对残差下降阈值
    best_k_series = pd.Series(index=times, dtype=int)
    best_weights_df = pd.DataFrame(index=pipe_coords.index, columns=times, dtype=float)
    best_combination_series = pd.Series(index=times, dtype=object)

    # ------------- 4) 对每个时间 t、每个假设泄漏数 k 做稀疏反演 -------------
    max_p = 10
    for t in times:
        v = pressure_detection.mean(axis=0)
        pipe_max_sensor = sensor_sort.idxmax(axis=0)  # Series(index=pipe, value=最敏感传感器)
        p_eff = min(max_p, len(v))
        top_p_sensors = list(v.nlargest(p_eff).index)
        # ---- 2.3 根据你给的规则选簇：
        selected_clusters = []
        cluster_map = {}
        targer_cluster = pipe_cluster_df.loc[leak_pipes, "cluster"].tolist()
        for c, group in pipe_cluster_df.groupby("cluster"):
            # 该簇下的管道列表
            pipes_c = [pipe for pipe in group.index if pipe in sensor_sort.columns]
            if not pipes_c:
                continue
            # 判断簇中是否存在“最敏感传感器 ∈ top_p_sensors”的管道
            hit = False
            for pipe in pipes_c:
                sensor_max = pipe_max_sensor.get(pipe, None)
                if sensor_max in top_p_sensors:
                    hit = True
                    break

            if hit:
                cluster_map[c] = pipes_c
                if c not in targer_cluster:
                    selected_clusters.append(c)
        # clusters 由 标签簇 和 干扰簇混合 进行训练
        selected_num = min(max_p-len(leak_pipes), len(selected_clusters))
        clusters = targer_cluster + list(np.random.choice(selected_clusters, selected_num, replace=False))
        print("choose clusters:", clusters)

        prev_residual = None
        chosen_k = None

        for k in leak_range:  # 一般是 range(1, max_leak + 1)
            combo, residual, weights = leak_probability_cluster(
                sensor_values=v,
                p=max_p,
                sensors=DMA_AB_sensors + DMA_C_sensors,
                lambda_=0.09,
                leak_count=k,
                algorithm='lasso',  # 可选: "lasso" / "sbl" / "group_lasso"
                clusters=clusters,
                cluster_map=cluster_map,
            )

            # --- 统一 residual 类型为 float ---
            if isinstance(residual, (list, tuple, np.ndarray)):
                residual_val = float(residual[0])
            else:
                residual_val = float(residual)

            # 保存当前 k 的结果（方便之后分析/画图）
            residual_df.at[t, k] = residual_val
            weights_df.loc[:, (t, k)] = (
                weights.reindex(pipe_coords.index)
                .fillna(0.0)
                .astype(float)
            )
            combination_df.at[t, k] = combo

            # --- 从 k=2 开始做“相对下降率”判断 ---
            if prev_residual is not None:
                if prev_residual != 0:
                    rel_drop = (prev_residual - residual_val) / prev_residual
                else:
                    rel_drop = 0.0

                # 如果下降幅度已经小于阈值，则认为前一个 k-1 是最优，提前停止
                if rel_drop < threshold:
                    chosen_k = k - 1
                    break

            prev_residual = residual_val

        # === 回合结束后，如果没触发提前停止，说明一直在提升 ===
        if chosen_k is None:
            # 没有 break，best 就是最后一次计算的 k（即当前循环结束时的 k）
            chosen_k = k

        # 记录这个时间点的“最优 k”和对应权重、组合
        best_k_series[t] = chosen_k
        best_weights_df.loc[:, t] = weights_df.loc[:, (t, chosen_k)]
        best_combination_series[t] = combination_df.at[t, chosen_k]

    print(residual_df.iloc[0].tolist())

    # --- 4) 真实泄漏信息 leak_info ---
    leak_events = pd.DataFrame(leak_data, columns=["linkID", "startTime", "endTime"])
    leak_info = leak_events.join(pipe_coords, on="linkID")
    leak_info["startTime"] = pd.to_datetime(leak_info["startTime"]).dt.normalize()
    leak_info["endTime"] = pd.to_datetime(leak_info["endTime"]).dt.normalize()

    # --- 5) 泄漏中心 & 修正度 & 经济价值 ---
    leakage_center = compute_leakage_center(
        max_leak=max_leak,
        times=times,
        pipe_coords=pipe_coords,
        pipe_cluster_df=pipe_cluster_df,
        best_k_series=best_k_series,
        best_weights_df=best_weights_df,
        leak_info=leak_info,
    )

    detection_correction, _ = generate_detection_correction(
        leakage_center=leakage_center,
        leak_info=leak_info,
    )

    economic_value = calculate_economic_value(
        detection_correction=detection_correction,
        leak_info=leak_info,
        leakage_center=leakage_center,
        leak_demands=leak_demands,
    )

    result = {
        "leak_data": leak_data,
        "leakage_center": leakage_center,
        "detection_correction": detection_correction,
        "economic_value": economic_value,
        "best_k_series": best_k_series,
        "best_weights_df": best_weights_df,
        "best_combination_series": best_combination_series,
    }

    with open(output_directory(LOCALIZATION, "sarll_daily", "scenarios", str(leak_num), str(idx)) / "result.pkl", "wb") as f:
        pickle.dump(result, f)
    return result, leak_num, idx


# ============================================================
# 3. 整体实验框架：循环生成 + 检测 + 统计 tpr / fpr / success
# ============================================================

def run_experiments(
    n_rounds: int = 10,
    max_leak_num: int = 5,
    leak_type: str = "incipient",
):
    """
    整体框架：
      for round in 1..n_rounds:
        1) 随机生成一个多泄漏场景（1~max_leak_num）
        2) 做两阶段稀疏反演检测
        3) 累积计算 tpr / fpr / success 等指标（按真实 leak_num 分组）
        4) 每一轮输出当前样本指标 + 全局指标，并把中间结果保存到 pkl
    """

    # --- 初始化两阶段稀疏反演器 ---
    locator = TwoStageLeakLocator(
        cluster_sens_df=cluster_sens_df,
        pipe_cluster_df=pipe_cluster_df,
        sensor_sort=sensor_sort,
        algo_stage1="lasso",
        algo_stage2="lasso",  # 或 "SBL"
        lambda1_start=0.1,
        lambda1_step=0.0005,
        lambda2=0.00002,
        threshold=0.1,  # 10% 阈值
        max_K=1,
        verbose=False,
    )

    leak_stat_records: dict[int, dict[str, dict]] = {}
    leak_stat_df_dict: dict[int, pd.DataFrame] = {}

    for round_id in range(n_rounds):
        print(f"\n========== ROUND {round_id + 1}/{n_rounds} ==========")
        res, leak_num, idx = run_detection_for_scenario(
            locator=locator,
            max_leak=max_leak_num,
            leak_type=leak_type,
        )

        ev = res["economic_value"]
        dc = res["detection_correction"]

        # 当前样本的检测结果
        rec = {
            "round": round_id,
            "type": leak_type,
            "S": ev["S"],
            "tp": ev["tp"],
            "fp": ev["fp"],
            "total": ev["total"],
            "num": dc.shape[0],
            "tpr": ev["tp"] / ev["total"] if ev["total"] > 0 else 0.0,
            "fpr": 0 if ev["fp"] == 0 else ev["fp"] / dc.shape[0],
            "success": 1 if ev["tp"] == ev["total"] else 0,
        }
        key = idx

        if leak_num not in leak_stat_records:
            leak_stat_records[leak_num] = {}
        leak_stat_records[leak_num][key] = rec

        # ---------- (1) 打印当前样本指标 ----------
        print("[SAMPLE] leak_num =", leak_num,
              "| round =", round_id,
              "| tp:", rec["tp"],
              "fp:", rec["fp"],
              "total:", rec["total"],
              "num:", rec["num"],
              "tpr:", rec["tpr"],
              "fpr:", rec["fpr"],
              "success:", rec["success"])

        # ---------- (2) 只对“当前这个 leak_num”做全局统计 ----------
        rec_dict_curr = leak_stat_records[leak_num]  # 只取这个 leak_num 的所有样本
        stat_df_curr = pd.DataFrame(rec_dict_curr).T  # 行=样本，列=指标

        summary_curr = pd.Series({
            "type": "summary",
            "S": stat_df_curr["S"].mean(),
            "tp": stat_df_curr["tp"].sum(),
            "fp": stat_df_curr["fp"].sum(),
            "total": stat_df_curr["total"].sum(),
            "num": stat_df_curr["num"].sum(),
            "tpr": stat_df_curr["tpr"].mean(),
            "fpr": 0 if stat_df_curr["fp"].sum() == 0
            else stat_df_curr["fp"].sum() / stat_df_curr["num"].sum(),
            "success": stat_df_curr["success"].sum() / len(stat_df_curr.index),
        })
        summary_name = f"summary_{leak_num}"
        stat_df_curr.loc[summary_name] = summary_curr

        # 更新这个 leak_num 对应的 DataFrame
        leak_stat_df_dict[leak_num] = stat_df_curr

        # ---------- 打印当前 leak_num 的全局 summary ----------
        print("[GLOBAL] 当前累计结果（到本轮为止）：")
        print(f"  Leak_num = {leak_num} | "
              f"tp={summary_curr['tp']}, fp={summary_curr['fp']}, "
              f"total={summary_curr['total']}, num={summary_curr['num']}, "
              f"tpr={summary_curr['tpr']:.3f}, fpr={summary_curr['fpr']:.3f}, "
              f"success={summary_curr['success']:.3f}")
        # ---------- (3.1) 每一轮实时保存 CSV（每个 leak_num 单独一个 csv） ----------
        csv_file = os.path.join(RESULT_PATH, f"summary_Num_{leak_num}_Lam.csv")
        leak_stat_df_dict[leak_num].to_csv(csv_file)
        print(f"[CSV] 已更新保存 CSV 到: {csv_file}")
        # ---------- (3) 每一轮都保存最新结果（所有 leak_num 的 dict） ----------
        out_file = os.path.join(RESULT_PATH, "multiple_leaks_summary.pkl")
        with open(out_file, "wb") as f:
            pickle.dump(leak_stat_df_dict, f)
        print(f"[SAVE] 已更新保存最新统计结果到: {out_file}")

# ============================================================
# 入口
# ============================================================

if __name__ == "__main__":
    summary = run_experiments(
        n_rounds=3000,
        max_leak_num=5,
        leak_type="incipient",  # 渐进泄漏
    )