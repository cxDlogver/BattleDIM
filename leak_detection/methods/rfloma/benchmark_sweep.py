
import itertools
import multiprocessing as mp
import os
import pickle
from copy import deepcopy
from wdn_ld.datasets.l_town.metadata import (DMA_AB_sensors, DMA_C_sensors,
                              leak_2018_data, leak_2019_data)
from wdn_ld.leak_detection.methods.paths import DETECTION, output_directory, prepared_input, pressure_filename
from wdn_ld.leak_detection.methods.rfloma.diagnostics import ConcurrentLeakDiagnostic as Main



with open(prepared_input(pressure_filename("ideal", 2018, "corrected")), "rb") as f:
    fix_pressure_2018 = pickle.load(f)
with open(prepared_input(pressure_filename("ideal", 2019, "corrected")), "rb") as f:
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


