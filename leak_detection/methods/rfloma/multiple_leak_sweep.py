
import itertools
import multiprocessing as mp
from copy import deepcopy
from wdn_ld.leak_detection.methods.benchmark import DMA_AB_sensors
from wdn_ld.leak_detection.methods.dynamic_hydraulic_feature_correction.pump_response import evaluate_pump_model
from wdn_ld.leak_detection.methods.paths import (
    LOCALIZATION,
    historical_outputs,
    output_directory,
    prepared_input,
    prepared_output,
    simulation_input,
)
from wdn_ld.leak_detection.methods.rfloma.diagnostics import ConcurrentLeakDiagnostic as Main
import os
import pickle
from pathlib import Path

import pandas as pd
from tqdm import tqdm

def multiple_leak_result(params, each_num=200, RESULT_DIR=None):
    # =============== 配置部分 ===============
    DATA_DIR = simulation_input("multiple_leak")
    if RESULT_DIR is None:
        RESULT_DIR = output_directory(LOCALIZATION, "multiple_leak_sweep")
    CACHE_PATH = prepared_input("MultipleLeak.pickle")
    BATCH_SIZE = 100  # 每批任务数量，可根据内存调整
    os.makedirs(RESULT_DIR, exist_ok=True)

    # =============== 加载泄漏数据集 ===============
    if os.path.exists(CACHE_PATH):
        with open(CACHE_PATH, 'rb') as f:
            leak_datasets = pickle.load(f)
    else:
        leak_datasets = {}
        for root, dirs, files in os.walk(DATA_DIR):
            for file in files:
                if file.endswith(".pickle"):
                    filename = os.path.join(root, file)
                    path = Path(filename)
                    leak_num = path.parent.parent.name
                    leak_id = path.parent.name
                    with open(filename, 'rb') as f:
                        if leak_num not in leak_datasets:
                            leak_datasets[leak_num] = {}
                        leak_datasets[leak_num][leak_id] = pickle.load(f)
        with open(prepared_output("MultipleLeak.pickle"), 'wb') as f:
            pickle.dump(leak_datasets, f)

    # =============== 加载模型和参数 ===============
    leak_start_time = "2018-01-01 00:00"
    leak_end_time = "2018-01-13 23:45"

    with open(prepared_input("PUMP_AB_model.pickle"), "rb") as f:
        models_DMA_AB = pickle.load(f)
    with open(prepared_input("PUMP_C_model.pickle"), "rb") as f:
        models_DMA_C = pickle.load(f)
    models = {**models_DMA_AB, **models_DMA_C}

    # =============== 构建任务列表 ===============
    tasks = []
    for leak_num in leak_datasets.keys():
        i = 0
        for leak_id in leak_datasets[leak_num].keys():
            result_path = f"{RESULT_DIR}/{leak_num}_{leak_id}.pickle"
            i += 1
            if os.path.exists(result_path):
                continue  # 已完成任务跳过
            tasks.append((leak_num, leak_id))
            if i >= each_num:
                break

    print(f"共 {len(tasks)} 个待执行任务")

    # =============== 分批执行 ===============
    total_batches = (len(tasks) + BATCH_SIZE - 1) // BATCH_SIZE
    for batch_i in range(total_batches):
        start = batch_i * BATCH_SIZE
        end = min(start + BATCH_SIZE, len(tasks))
        batch_tasks = tasks[start:end]
        print(f"\n 执行第 {batch_i + 1}/{total_batches} 批任务 ({len(batch_tasks)} 个)...")

        for leak_num, leak_id in tqdm(batch_tasks, desc=f"Batch {batch_i + 1}"):
            try:
                dataset = leak_datasets[leak_num][leak_id]
                for item in dataset.keys():
                    dataset[item] = dataset[item].set_index('Timestamp')

                leak_demands = dataset['LeakDemands (L_h)']
                leak_pipes = list(leak_demands.columns)
                leak_data = [
                    [leak_pipes[i], leak_start_time, leak_end_time] for i in range(len(leak_pipes))
                ]

                # 执行模型评估
                fix_pressure, pre_error, leak_pressure, pump_flow = evaluate_pump_model(
                    models, leak_dataset=dataset, year=2018
                )

                detection = Main(
                    year=2018,
                    fix_pressure=fix_pressure,
                    fis_params=params,
                    leak_data=leak_data,
                    leak_demands=leak_demands,
                    select_sensors=DMA_AB_sensors
                )
                detection.detection()

                results = {
                    'leak_data': leak_data,
                    'detection': detection,
                }
                result_path = f"{RESULT_DIR}/{leak_num}_{leak_id}.pickle"
                with open(result_path, 'wb') as f:
                    pickle.dump(results, f)

            except Exception as e:
                print(f"出错: {leak_num}-{leak_id}: {e}")

        print(f"第 {batch_i + 1}/{total_batches} 批完成\n")

# 统计结果
def multiple_leak_statistics(RESULT_DIR=None):
    if RESULT_DIR is None:
        RESULT_DIR = historical_outputs(LOCALIZATION, "multiple_leak_sweep")
    file_list = os.listdir(RESULT_DIR)
    leak_stat_df_dict = {}
    for file in file_list:
        if not file.endswith(".pickle"):
            continue
        leak_num, leak_id = file.split(".")[0].split("_")
        leak_num = int(leak_num)
        leak_id = int(leak_id)
        if leak_num not in leak_stat_df_dict:
            leak_stat_df_dict[leak_num] = {}
        result_path = f"{RESULT_DIR}/{leak_num}_{leak_id}.pickle"
        with open(result_path, 'rb') as f:
            results = pickle.load(f)
        leak_stat_df_dict[leak_num][leak_id] = {
            'S': results['detection'].result['S'],
            'tp': results['detection'].result['tp'],
            'fp': results['detection'].result['fp'],
            'total': results['detection'].result['total'],
            'num': len(results['detection'].leakage_center.index),
            'tpr': results['detection'].result['tp'] / results['detection'].result['total'],
            'fpr': 0 if results['detection'].result['fp'] == 0 else results['detection'].result['fp'] / len(results['detection'].leakage_center.index),
            'success': 1 if results['detection'].result['tp'] == results['detection'].result['total'] else 0,
        }
    for leak_num in leak_stat_df_dict.keys():
        stat_df = pd.DataFrame(leak_stat_df_dict[leak_num]).T
        # 新增一行计算综合值
        summary = pd.Series({
            'S': stat_df['S'].mean(),
            'tp': stat_df['tp'].sum(),
            'fp': stat_df['fp'].sum(),
            'total': stat_df['total'].sum(),
            'num': stat_df['num'].sum(),
            'tpr': stat_df['tpr'].mean(),
            'fpr': stat_df['fp'].sum() / stat_df['num'].sum(),
            'success': stat_df['success'].sum() / len(stat_df.index),
        })
        stat_df.loc['summary'] = summary
        leak_stat_df_dict[leak_num] = stat_df
    return leak_stat_df_dict

def worker(params, id):
    """单个参数组合的计算任务"""
    fis_params = deepcopy(params)
    print(f"正在处理, id={id} 参数: λ={fis_params['lasso_lambda']}, "
              f"阈值={fis_params['lasso_threshold']}, thresh_add={fis_params['thresh_add']}")
    multiple_leak_result(params, 50, output_directory(LOCALIZATION, "multiple_leak_sweep") / f"{fis_params['lasso_lambda']}_{fis_params['lasso_threshold']}_{fis_params['thresh_add']}")
    print(f"id={id} 处理完成")



if __name__ == "__main__":
    # SOLUTION_FILE = prepared_input("battledim_results/solution_24.pickle")
    # with open(SOLUTION_FILE, 'rb') as f:
    #     solution = pickle.load(f)
    # params = solution['fis_params']['AB']
    # multiple_leak_result(params)

    base_params = {
        'leak_thresh': 0.20,
        'th_diff1': 0.25,
        'th_diff4': 0.01,
        'th_diff7': 0.20,
        'top_p': 0.05,
        'max_leak': 5,
        'lasso_threshold': 0.2,
        'lasso_lambda': 0.01,
        'thresh_add': 0.0
    }

    # === 搜索范围 ===
    lasso_thresholds = [0.1, 0.15, 0.2, 0.25]
    lasso_lambdas = [0.01, 0.02, 0.03, 0.04, 0.05, 0.06, 0.07, 0.08, 0.09, 0.10]
    # lasso_lambdas = [0.11, 0.12, 0.13, 0.14, 0.15, 0.16, 0.17, 0.18, 0.19, 0.20]
    thresh_add = [0, 0.1, 0.2]

    # === 构造所有组合 ===
    all_combinations = list(itertools.product(lasso_thresholds, lasso_lambdas, thresh_add))


    # === 准备任务列表 ===
    tasks = []
    for idx, (thresh, lam, add) in enumerate(all_combinations):
        params = deepcopy(base_params)
        params['lasso_threshold'] = thresh
        params['lasso_lambda'] = lam
        params['leak_thresh'] += add
        params['thresh_add'] = add
        tasks.append((params, idx))

    # === 设置进程池 ===
    num_workers = min(3, 5)  # 可自动限制CPU数
    print(f"启动 {num_workers} 个并行进程运行 {len(tasks)} 个任务...")

    with mp.Pool(num_workers) as pool:
        results = pool.starmap(worker, tasks)
    # params = deepcopy(base_params)
    # params['lasso_threshold'] = 0.1
    # params['lasso_lambda'] = 0.01
    # params['leak_thresh'] += 0.0
    # params['thresh_add'] = 0.0
    # worker(params, 0)
