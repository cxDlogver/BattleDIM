import pandas as pd
import numpy as np
import wntr
import pickle
import os
import sys
import yaml
import shutil
import time

from wdn_ld.paths import CONFIG_ROOT, network_path, simulation_output
from math import sqrt
import math

def load_config(config_file):
    try:
        with open(config_file, 'r') as f:
            wn_config = yaml.safe_load(f)
    except FileNotFoundError:
        print(f"Error: Config file {config_file} not found.")
    except yaml.YAMLError as e:
        print(f"Error: Failed to parse config file {config_file}.\n{e}")
        sys.exit()
    return wn_config

# 管网基础数据
wn_config = load_config(CONFIG_ROOT / "dataset_configuration.yalm")
start_time_entire = pd.Timestamp(wn_config['times']['StartTime']) # 模拟开始时间
end_time_entire = pd.Timestamp(wn_config['times']['EndTime']) # 模拟结束时间
inp_file = str(network_path(wn_config['Network']['filename'])) # 管网inp文件
print(f'Run input file: "{inp_file}"')

def get_sensors(wn_config, field):
    sensors = []
    [sensors.append(str(sens)) for sens in wn_config[field]]
    return sensors

flow_sensors = get_sensors(wn_config, 'flow_sensors') # 流量传感器
pressure_sensors = get_sensors(wn_config, 'pressure_sensors') # 压力传感器
level_sensors = get_sensors(wn_config, 'level_sensors') # 水位传感器
amrs = get_sensors(wn_config, 'amrs') # 需求量传感器

wn = wntr.network.WaterNetworkModel(inp_file)
for name, node in wn.junctions():
    node.required_pressure = 25
# demand-driven (DD) or pressure dependent demand (PDD)
Mode_Simulation = 'PDD'  # 'PDD'#'PDD'

base_minute_step = 15

def create_folder(folder_path):
    if not os.path.exists(folder_path):
        os.makedirs(folder_path)



# 数据模型
mode = 3
# 泄漏模式
leak_type_choice = ['abrupt', 'incipient']
# 泄漏时长
duration = [20, 180] # 5到10天
# 泄漏概率
leak_prob = 0.05
# DMA C 节点
junction_C = [i for i in wn_config['amrs']]
# DMA AB 节点 = 所有节点 - DMA C 节点
junction_AB = [i for i in wn.junction_name_list if i not in wn_config['amrs']]
# DMA C 管道
pipe_C = []
# DMA AB 管道
pipe_AB = []
for pipe in wn.pipe_name_list:
    if wn.get_link(pipe).start_node.name in junction_C or wn.get_link(pipe).end_node.name in junction_C:
        pipe_C.append(pipe)
    else:
        pipe_AB.append(pipe)
#%%
# Save/Write input file with new settings


for mode in [3]:
    print("mode:", mode)

    start_time = start_time_entire
    end_time = end_time_entire
    results_folder = str(simulation_output(f"DMA_{mode}_Leakage_{base_minute_step}_{leak_prob}"))
    create_folder(results_folder)
    leakages_folder = f'{results_folder}/Leakages_{start_time_entire.strftime("%y-%m-%d")}'
    create_folder(leakages_folder)
    # wn.write_inpfile(f'{leakages_folder}\\{inp}_with_leaknodes.inp')

    # Save the water network model to a file before using it in a simulation
    with open(f'{leakages_folder}/wn_{start_time_entire.strftime("%y-%m-%d")}.pickle', 'wb') as f:
        pickle.dump(wn, f)

# for start_time in pd.date_range(start_time_entire, end_time_entire, freq='14D'):
#     end_time = min(start_time + pd.Timedelta(days=14) - pd.Timedelta(minutes=base_minute_step), end_time_entire)


    print(f"开始时间：{start_time}")
    print(f"结束时间：{end_time}")

    if start_time != start_time_entire:
        with open(
                f'{results_folder}/Leakages_{(start_time - pd.Timedelta(days=14)).strftime("%y-%m-%d")}/wn_{(start_time - pd.Timedelta(days=14)).strftime("%y-%m-%d")}.pickle',
                'rb') as f:
            wn = pickle.load(f)
        # Save/Write input file with new settings
        leakages_folder = f'{results_folder}/Leakages_{start_time.strftime("%y-%m-%d")}'
        create_folder(leakages_folder)

    wn.options.time.hydraulic_timestep = base_minute_step * 60
    wn.options.time.pattern_timestep = base_minute_step * 60
    wn.options.time.report_timestep = base_minute_step * 60
    wn.options.time.quality_timestep = base_minute_step * 60
    # 时间步长
    time_step = round(wn.options.time.hydraulic_timestep)
    # 创建时间戳
    time_stamp = pd.date_range(start_time, end_time, freq=str(time_step / 60) + "min")
    # 模拟周期
    wn.options.time.duration = len(
        pd.date_range(start_time_entire, end_time, freq=str(time_step / 60) + "min")) * time_step
    # 步长数
    step_num = int(wn.options.time.duration / time_step)

    if mode == 1:
        # 只存在 C DIM 泄漏
        pipes = pipe_C
    elif mode == 2:
        # 只存在 AB DIM 泄漏
        pipes = pipe_AB
    elif mode == 3:
        # 同时存在 AB DIM 和 C DIM 泄漏
        pipes = wn.pipe_name_list
    else:
        print("Error: Invalid mode. Please choose 1, 2, or 3.")
        sys.exit()

    day_stamp = pd.date_range(start_time, end_time, freq='1D')

    leak_node = {}
    leak_pipe = {}
    leak_degree = {}
    leak_area = {}
    leak_type = {}
    leak_starts = {}
    leak_ends = {}
    leak_peak_time = {}
    leak_param = {}

    for index, day in enumerate(day_stamp):
        ST = day
        ET = day + pd.Timedelta(days=1)
        if np.random.random() < leak_prob and ET < end_time:
            leak_start = ST + pd.Timedelta(minutes=np.random.randint(0, int(60 * 24 / base_minute_step)) * base_minute_step)
            leak_end = min(end_time, leak_start + pd.Timedelta(days=np.random.choice(np.arange(duration[0], duration[1]))))

            # 随机选一个管道
            candidate_pipe = wn.get_link(np.random.choice(pipes))

            conflict = False
            for i, p in leak_pipe.items():
                if p.name == candidate_pipe.name:
                    conflict = True
            if conflict:
                continue

            # 保存新的泄漏事件
            leak_starts[index] = leak_start
            leak_ends[index] = leak_end
            leak_pipe[index] = candidate_pipe
            leak_type[index] = np.random.choice(leak_type_choice)
            leak_degree[index] = np.random.randint(1, 2) / 10

    for index in leak_pipe.keys():
        leak_area[index] = math.pi * (leak_pipe[index].diameter / 2) ** 2 * leak_degree[index]  # 最大面积
        st = time_stamp.get_loc(leak_starts[index])
        et = time_stamp.get_loc(leak_ends[index])
        # Split pipe to add a leak
        pipe_id = leak_pipe[index].name
        node_leak = f'{pipe_id}_leaknode'
        if node_leak not in wn.node_name_list:
            wn = wntr.morph.split_pipe(wn, pipe_id, f'{pipe_id}_Bleak', node_leak)
        leak_node[index] = wn.get_node(node_leak)

        if 'incipient' in leak_type[index]:
            pt = np.random.choice(range(st, et))
            leak_peak_time[index] = time_stamp[pt]
            leak_magnitude = 0.75 * sqrt(2 / 1000) * 900.27 * leak_area[index]
            #  Q = C_d * A * (2gH)^0.5
            required_pressure = 100

            # incipient 泄漏
            leak_param[index] = 'demand'
            increment_leak_area = np.arange(0, leak_area[index], leak_area[index] / (pt - st + 1))
            increment_leak_magnitude = 0.75 * sqrt(2 / 1000) * 900.27 * increment_leak_area
            pattern_array = [0] * (st) + increment_leak_magnitude.tolist() + [leak_magnitude] * (et - pt + 1) + [0] * (
                        step_num - et)

            # basedemand
            leak_node[index].demand_timeseries_list[0]._base = 1
            pattern_name = f'{str(leak_node[index])}'
            wn.add_pattern(pattern_name, pattern_array)
            leak_node[index].demand_timeseries_list[0].pattern_name = pattern_name
            leak_node[index].required_pressure = required_pressure
            leak_node[index].minimum_pressure = 0
            pass

        else:
            # pass
            pt = st
            leak_param[index] = 'leak_demand'
            leak_peak_time[index] = time_stamp[pt]
            leak_node[index].required_pressure = 25

            leak_node[index].add_leak(wn, discharge_coeff=0.75,
                                      area=leak_area[index],
                                      start_time=st * time_step,
                                      end_time=et * time_step)
    print(" --------------------- ")
    print(f"泄漏数：{len(leak_node)}")
    print(f"leak_node: {leak_node}")
    print(f"leak_pipe: {leak_pipe}")
    print(f"leak_degree: {leak_degree}")
    print(f"leak_area: {leak_area}")
    print(f"leak_type: {leak_type}")
    print(f"leak_starts: {leak_starts}")
    print(f"leak_ends: {leak_ends}")
    print(f"leak_peak_time: {leak_peak_time}")
    print(f"leak_param: {leak_param}")
    print(f"pattern_name_list: {wn.pattern_name_list}")

    # Run wntr simulator
    print("开始仿真...")
    begin_time = time.time()
    wn.options.hydraulic.demand_model = Mode_Simulation
    sim = wntr.sim.WNTRSimulator(wn)
    results = sim.run_sim()
    if results.node["pressure"].empty:
        print("Negative pressures.")
        # Create leak XLS files

    # 1. 移除 pattern 或 base demand
    for index, node in leak_node.items():
        # 清除 demand pattern
        for ts in node.demand_timeseries_list:
            wn.remove_pattern(ts.pattern_name)
            ts.pattern_name = None
            ts._base = 0  # 基准需求设为 0

        # 清除 required_pressure 设置
        if hasattr(node, 'required_pressure'):
            node.required_pressure = 25
        if hasattr(node, 'minimum_pressure'):
            node.minimum_pressure = 0

    # 2. 移除 add_leak 泄漏（leak_demand 类型）
    for index, param in leak_param.items():
        if param == 'leak_demand':
            node = leak_node[index]
            # 将泄漏面积和流量系数清零
            node.remove_leak(wn)

    print("已清除所有泄漏和需求，节点和管道保留。")

    # Save the water network model to a file before using it in a simulation
    with open(f'{leakages_folder}/wn_{start_time.strftime("%y-%m-%d")}.pickle', 'wb') as f:
        pickle.dump(wn, f)
    # %%
    decimal_size = 2
    # %%
    if results:
        # Create CSV files
        for leak_i in leak_node.keys():
            if 'leaknode' in str(leak_node[leak_i]):
                NODEID = str(leak_node[leak_i]).split('_')[0]
            totals_info = {'Description': ['Leak Pipe', 'Leak Area', 'Leak Degree', 'Leak Type', 'Leak Start',
                                           'Leak End', 'Peak Time'],
                           'Value': [NODEID, str(leak_area[leak_i]), str(leak_degree[leak_i]),
                                     leak_type[leak_i],
                                     str(leak_starts[leak_i]), str(leak_ends[leak_i]), str(leak_peak_time[leak_i])]}

            leaks = results.node[leak_param[leak_i]][str(leak_node[leak_i])].values
            leaks = [elem * 3600 for elem in leaks]
            leaks = [round(elem, decimal_size) for elem in leaks]
            leaks = leaks[:len(time_stamp)]

            total_Leaks = {'Timestamp': time_stamp}
            total_Leaks[NODEID] = leaks
            # create_csv_file(leaks, time_stamp, 'Description', f'{leakages_folder}\\Leak_{str(leak_node[leak_i])}_demand.csv')
            df1 = pd.DataFrame(totals_info)
            df2 = pd.DataFrame(total_Leaks)
            file_path = f'{leakages_folder}\\Leak_{NODEID}.xlsx'

            # 使用 with 语句来确保自动关闭
            with pd.ExcelWriter(file_path, engine='xlsxwriter') as writer:
                df1.to_excel(writer, sheet_name='Info', index=False)
                df2.to_excel(writer, sheet_name='Demand (m3_h)', index=False)
                # 不需要手动调用 save 或 close，with 块结束时会自动保存并关闭

        # Create xlsx file with Measurements
        total_pressures = {'Timestamp': time_stamp}
        total_demands = {'Timestamp': time_stamp}
        total_flows = {'Timestamp': time_stamp}
        total_levels = {'Timestamp': time_stamp}
        total_leak_demand = {'Timestamp': time_stamp}
        for j in range(0, wn.num_nodes):
            node_id = wn.node_name_list[j]
            if node_id in pressure_sensors:
                pres = results.node['pressure'][node_id]
                pres = pres[:len(time_stamp)]
                pres = [round(elem, decimal_size) for elem in pres]
                total_pressures[node_id] = pres

            if node_id in amrs:
                dem = results.node['demand'][node_id]
                dem = dem[:len(time_stamp)]
                dem = [elem * 3600 * 1000 for elem in dem]  # CMH / L/s
                dem = [round(elem, decimal_size) for elem in dem]  # CMH / L/s
                total_demands[node_id] = dem

            if node_id in level_sensors:
                level_pres = results.node['pressure'][node_id]
                level_pres = level_pres[:len(time_stamp)]
                level_pres = [round(elem, decimal_size) for elem in level_pres]
                total_levels[node_id] = level_pres

        for leak_i in leak_node.keys():
            if 'leaknode' in str(leak_node[leak_i]):
                if 'incipient' in leak_type[leak_i]:
                    node_id = str(leak_node[leak_i])
                    leak_demand = results.node['demand'][node_id]
                    leak_demand = leak_demand[:len(time_stamp)]
                    leak_demand = [elem * 3600 * 1000 for elem in leak_demand]  # CMH / L/s
                    leak_demand = [round(elem, decimal_size) for elem in leak_demand]  # CMH / L/s
                    total_leak_demand[node_id] = leak_demand
                else:
                    node_id = str(leak_node[leak_i])
                    leak_demand = results.node['leak_demand'][node_id]
                    leak_demand = leak_demand[:len(time_stamp)]
                    leak_demand = [elem * 3600 * 1000 for elem in leak_demand]  # CMH / L/s
                    leak_demand = [round(elem, decimal_size) for elem in leak_demand]  # CMH / L/s
                    total_leak_demand[node_id] = leak_demand

        for j in range(0, wn.num_links):
            link_id = wn.link_name_list[j]

            if link_id not in flow_sensors:
                continue
            flows = results.link['flowrate'][link_id]
            flows = [elem * 3600 for elem in flows]
            flows = [round(elem, decimal_size) for elem in flows]
            flows = flows[:len(time_stamp)]
            total_flows[link_id] = flows

        # Create a Pandas dataframe from the data.
        df1 = pd.DataFrame(total_pressures)
        df2 = pd.DataFrame(total_demands)
        df3 = pd.DataFrame(total_flows)
        df4 = pd.DataFrame(total_levels)
        df5 = pd.DataFrame(total_leak_demand)
        # Create a Pandas Excel writer using XlsxWriter as the engine.
        writer = pd.ExcelWriter(os.path.join(leakages_folder, 'Measurements.xlsx'), engine='xlsxwriter')

        # Convert the dataframe to an XlsxWriter Excel object.
        # Pressures (m), Demands (m^3/h), Flows (m^3/h), Levels (m)
        df1.to_excel(writer, sheet_name='Pressures (m)', index=False)
        df2.to_excel(writer, sheet_name='Demands (L_h)', index=False)
        df3.to_excel(writer, sheet_name='Flows (m3_h)', index=False)
        df4.to_excel(writer, sheet_name='Levels (m)', index=False)
        df5.to_excel(writer, sheet_name='LeakDemands (L_h)', index=False)

        # Close the Pandas Excel writer and output the Excel file.
        writer.close()
        print('Results saved.')
    else:
        print('Results empty.')

    finish_time = time.time()
    print(f"仿真时间：{finish_time - begin_time}")