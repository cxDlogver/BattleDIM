
import itertools
import multiprocessing as mp
import os
import pickle
from copy import deepcopy
from wdn_ld.data_preprocessing.benchmark import DMA_AB_sensors, DMA_C_sensors
from wdn_ld.paths import DETECTION, output_directory, prepared_input
from wdn_ld.rfloma.diagnostics import ConcurrentLeakDiagnostic as Main
leak_2019_data = [
    ["p257", "2019-01-01 00:00", "2019-12-31 23:55"],
    ["p427", "2019-01-01 00:00", "2019-12-31 23:55"],
    ["p810", "2019-01-01 00:00", "2019-12-31 23:55"],
    ["p654", "2019-01-01 00:00", "2019-12-31 23:55"],
    ["p523", "2019-01-15 23:00", "2019-02-01 09:50"],
    ["p827", "2019-01-24 18:30", "2019-02-07 09:05"],
    ["p280", "2019-02-10 13:05", "2019-12-31 23:55"],
    ["p653", "2019-03-03 13:10", "2019-05-05 12:10"],
    ["p710", "2019-03-24 14:15", "2019-12-31 23:55"],
    ["p514", "2019-04-02 20:40", "2019-05-23 14:55"],
    ["p331", "2019-04-20 10:10", "2019-12-31 23:55"],
    ["p193", "2019-05-19 10:40", "2019-12-31 23:55"],
    ["p277", "2019-05-30 21:55", "2019-12-31 23:55"],
    ["p142", "2019-06-12 19:55", "2019-07-17 09:25"],
    ["p680", "2019-07-10 08:45", "2019-12-31 23:55"],
    ["p586", "2019-07-26 14:40", "2019-09-16 03:20"],
    ["p721", "2019-08-02 03:00", "2019-12-31 23:55"],
    ["p800", "2019-08-16 14:00", "2019-10-01 16:35"],
    ["p123", "2019-09-13 20:05", "2019-12-31 23:55"],
    ["p455", "2019-10-03 14:00", "2019-12-31 23:55"],
    ["p762", "2019-10-09 10:15", "2019-12-31 23:55"],
    ["p426", "2019-10-25 13:25", "2019-12-31 23:55"],
    ["p879", "2019-11-20 11:55", "2019-12-31 23:55"],
]

leak_2018_data = [
    ["p257", "2018-01-08 13:30", "2018-12-31 23:55"],
    ["p461", "2018-01-23 04:25", "2018-04-02 11:40"],
    ["p232", "2018-01-31 02:35", "2018-02-10 09:20"],
    ["p427", "2018-02-13 08:25", "2018-12-31 23:55"],
    ["p673", "2018-03-05 15:45", "2018-03-23 10:25"],
    ["p810", "2018-07-28 03:05", "2018-12-31 23:55"],
    ["p628", "2018-05-02 14:55", "2018-05-29 21:20"],
    ["p538", "2018-05-18 08:35", "2018-06-02 06:05"],
    ["p866", "2018-06-01 09:05", "2018-06-12 03:00"],
    ["p31", "2018-06-28 10:35", "2018-08-12 17:30"],
    ["p654", "2018-07-05 03:40", "2018-12-31 23:55"],
    ["p183", "2018-08-07 02:35", "2018-09-01 17:10"],
    ["p158", "2018-10-06 02:35", "2018-10-23 13:35"],
    ["p369", "2018-10-26 02:05", "2018-11-08 20:25"],
]

with open(prepared_input("fix_pressure_2018.pickle"), "rb") as f:
    fix_pressure_2018 = pickle.load(f)
with open(prepared_input("fix_pressure_2019.pickle"), "rb") as f:
    fix_pressure_2019 = pickle.load(f)


def calculate_result(fis_params, id):
    detection_2018_AB = Main(year=2018,
                             fix_pressure=fix_pressure_2018,
                             fis_params=fis_params['AB'],
                             leak_data=leak_2018_data,
                             select_sensors=DMA_AB_sensors)
    detection_2018_AB.detection()
    detection_2018_C = Main(year=2018,
                            fix_pressure=fix_pressure_2018,
                            fis_params=fis_params['C'],
                            leak_data=leak_2018_data,
                            select_sensors=DMA_C_sensors)
    detection_2018_C.detection()
    detection_2019_AB = Main(year=2019,
                             fix_pressure=fix_pressure_2019,
                             fis_params=fis_params['AB'],
                             leak_data=leak_2019_data,
                             select_sensors=DMA_AB_sensors)
    detection_2019_AB.detection()
    detection_2019_C = Main(year=2019,
                            fix_pressure=fix_pressure_2019,
                            fis_params=fis_params['C'],
                            leak_data=leak_2019_data,
                            select_sensors=DMA_C_sensors)
    detection_2019_C.detection()

    result_2018 = {col: detection_2018_AB.result[col] + detection_2018_C.result[col] for col in detection_2018_AB.result.keys()}
    result_2018['total'] = 14
    result_2018['perfect'] = detection_2018_AB.result['perfect']
    # %%
    result_2019 = {col: detection_2019_AB.result[col] + detection_2019_C.result[col] for col in detection_2019_AB.result.keys()}
    result_2019['total'] = 23
    result_2019['perfect'] = detection_2019_AB.result['perfect']

    result = {
        '2018': result_2018,
        '2019': result_2019,
    }

    solution = {
        'fis_params': fis_params,
        'detection_2018_AB': detection_2018_AB,
        'detection_2018_C': detection_2018_C,
        'detection_2019_AB': detection_2019_AB,
        'detection_2019_C': detection_2019_C,
        'result': result
    }

    with open(output_directory(DETECTION, "battledim_sweep") / f"solution_{id+120}.pickle",'wb') as f:
        pickle.dump(solution,f)

def worker(params, id):
    """单个参数组合的计算任务"""
    fis_params = deepcopy(params)
    try:
        print(f"正在处理, id={id} 参数: λ={fis_params['AB']['lasso_lambda']}, "
              f"阈值={fis_params['AB']['lasso_threshold']}, thresh_add={fis_params['AB']['leak_thresh']}")
        result = calculate_result(fis_params, id)
        # 你也可以在这里保存结果到文件，例如：
        # save_path = f"./results/{area}_λ{fis_params[area]['lasso_lambda']}_th{fis_params[area]['lasso_threshold']}.pkl"
        # with open(save_path, "wb") as f:
        #     pickle.dump(result, f)
        return (fis_params['AB']['lasso_lambda'], fis_params['AB']['lasso_threshold'], result)
    except Exception as e:
        print(f" 参数 {fis_params['AB']} 出错: {e}")
        return None


if __name__ == "__main__":
    # === 原始参数 ===
    base_params = {
        'C': {
            'leak_thresh': 0.80,
            'th_diff1': 1.00,
            'th_diff4': 0.10,
            'th_diff7': 0.20,
            'top_p': 0.05,
            'max_leak': 5,
            'lasso_threshold': 0.2,
            'lasso_lambda': 0.01,
            'thresh_add': 0.0
        },
        'AB': {
            'leak_thresh': 0.20,
            'th_diff1': 0.25,
            'th_diff4': 0.01,
            'th_diff7': 0.20,
            'top_p': 0.05,
            'max_leak': 5,
            'lasso_threshold': 0.2,
            'lasso_lambda': 0.01,
            'thresh_add': 0.0
        },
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
        for area in ['AB', 'C']:
            params[area]['lasso_threshold'] = thresh
            params[area]['lasso_lambda'] = lam
            params[area]['leak_thresh'] += add
            params[area]['thresh_add'] = add
        tasks.append((params, idx))

    # === 设置进程池 ===
    num_workers = min(3, os.cpu_count())  # 可自动限制CPU数
    print(f"启动 {num_workers} 个并行进程运行 {len(tasks)} 个任务...")

    with mp.Pool(num_workers) as pool:
        results = pool.starmap(worker, tasks)

    # === 汇总结果 ===
    valid_results = [r for r in results if r is not None]
    print(f" 共完成 {len(valid_results)} 组参数组合。")


