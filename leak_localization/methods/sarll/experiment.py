
import numpy as np
import os
import pandas as pd
import pickle
import wntr
from pathlib import Path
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
    output_directory,
    prepared_input,
    prepared_output,
    simulation_input,
)

def read_multiple_leak_pressures():
    if os.path.exists(prepared_input("multiple_leak_pressures.pickle")):
        with open(prepared_input("multiple_leak_pressures.pickle"), "rb") as f:
            multiple_leak_pressures = pickle.load(f)
        with open(prepared_input("multiple_leak_demands.pickle"), "rb") as f:
            multiple_leak_demands = pickle.load(f)
        return multiple_leak_pressures, multiple_leak_demands

    DATA_DIR = simulation_input("multiple_leak")
    no_leak_dataset_file = prepared_input("no_leak_dataset_2018.pickle")
    with open(no_leak_dataset_file, "rb") as f:
        no_leak_dataset = pickle.load(f)
    no_leak_pressure = no_leak_dataset['Pressures (m)']

    multiple_leak_pressures = {
        'abrupt': {},
        'incipient': {},
    }
    multiple_leak_demands = {
        'abrupt': {},
        'incipient': {},
    }
    for root, dirs, files in os.walk(DATA_DIR):
        for file in files:
            if file.endswith(".pickle"):
                filename = os.path.join(root, file)
                path = Path(filename)
                leak_num = path.parent.parent.name.split("_")[0]
                if path.parent.parent.name.endswith('abrupt'):
                    leak_type = 'abrupt'
                else:
                    leak_type = 'incipient'
                leak_id = path.parent.name
                with open(filename, 'rb') as f:
                    if leak_num not in multiple_leak_pressures[leak_type]:
                        multiple_leak_pressures[leak_type][leak_num] = {}
                    if leak_num not in multiple_leak_demands[leak_type]:
                        multiple_leak_demands[leak_type][leak_num] = {}
                    leak_dataset = pickle.load(f)
                    for item in leak_dataset:
                        leak_dataset[item].set_index("Timestamp", inplace=True)
                        leak_dataset[item].index = pd.to_datetime(leak_dataset[item].index)
                    pressure = (no_leak_pressure - leak_dataset['Pressures (m)']).dropna()
                    demand = leak_dataset['LeakDemands (L_h)']
                    multiple_leak_pressures[leak_type][leak_num][leak_id] = pressure
                    multiple_leak_demands[leak_type][leak_num][leak_id] = demand

    with open(prepared_output("multiple_leak_pressures.pickle"), "wb") as f:
        pickle.dump(multiple_leak_pressures, f)
    with open(prepared_output("multiple_leak_demands.pickle"), "wb") as f:
        pickle.dump(multiple_leak_demands, f)
    return multiple_leak_pressures, multiple_leak_demands


def simulate(params, pipe_coords):
    # ==============================
    # 阈值网格：0.01 ~ 0.20（20 组）
    # ==============================
    threshold_list = [i / 100.0 for i in range(1, 21)]  # [0.01, 0.02, ..., 0.20]

    # 统一时间窗口（若不同工况时间不同可以改成从 pressure.index 自动取）
    leak_start_time = "2018-01-01 00:00"
    leak_end_time = "2018-01-15 23:45"

    # 结果：按 threshold 分类保存
    # all_results[thr][leak_type][leaknum_str][scen_id] = result_dict
    all_results = {thr: {} for thr in threshold_list}

    for leak_type, type_dict in multiple_leak_pressures.items():
        # 从3开始
        for leaknum_str, scen_dict in type_dict.items():
            if int(leaknum_str) < params.get("min_leaks", 3):
                continue
            max_leak = params['max_leak']
            leak_range = list(range(1, max_leak + 1))

            for scen_id, pressure in scen_dict.items():
                print("=" * 50)
                print(f"[INFO] Processing: type={leak_type}, leaknum={leaknum_str}, id={scen_id}")

                # ------------- 1) 压力数据重采样 -------------
                pressure_detection = pressure.resample('D').mean()
                times = pressure_detection.index[0:1]

                # ------------- 2) 对应需求 & 泄漏管道信息 -------------
                leak_demands = multiple_leak_demands[leak_type][leaknum_str][scen_id]
                leak_pipes = list(leak_demands.columns)

                leak_data = [
                    [leak_pipes[i], leak_start_time, leak_end_time]
                    for i in range(len(leak_pipes))
                ]
                print("true cluster:", pipe_cluster_df.loc[leak_pipes, "cluster"].tolist())

                # --- 为该场景准备存放 k=1..max_leak 的反演结果 ---
                residual_df = pd.DataFrame(index=times, columns=leak_range, dtype=float)
                weights_df = pd.DataFrame(
                    index=pipe_coords.index,
                    columns=pd.MultiIndex.from_product([times, leak_range]),
                    dtype=float
                )
                combination_df = pd.DataFrame(index=times, columns=leak_range, dtype=object)

                # ------------- 3) 稀疏回归：算完所有 k（与 threshold 无关） -------------
                max_p = 10

                for t in times:
                    # 当前时间的传感器观测
                    v = pressure_detection.mean(axis=0)

                    # --- 选簇逻辑 ---
                    pipe_max_sensor = sensor_sort.idxmax(axis=0)  # Series(index=pipe, value=最敏感传感器)
                    p_eff = min(max_p, len(v))
                    top_p_sensors = list(v.nlargest(p_eff).index)

                    selected_clusters = []
                    cluster_map = {}
                    targer_cluster = list(set(pipe_cluster_df.loc[leak_pipes, "cluster"].tolist()))

                    for c, group in pipe_cluster_df.groupby("cluster"):
                        pipes_c = [pipe for pipe in group.index if pipe in sensor_sort.columns]
                        if not pipes_c:
                            continue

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

                    selected_num = min(max_p - len(leak_pipes), len(selected_clusters))
                    clusters = targer_cluster + list(
                        np.random.choice(selected_clusters, selected_num, replace=False)
                    )
                    print("choose clusters:", clusters)

                    # --- 对每个 k=1..max_leak 做一次反演 ---
                    for k in leak_range:
                        combo, residual, weights = leak_probability_cluster(
                            sensor_values=v,
                            p=max_p,
                            sensors=DMA_AB_sensors + DMA_C_sensors,
                            lambda_=params['lambda_'],
                            leak_count=k,
                            algorithm=params['algorithm'],
                            clusters=clusters,
                            cluster_map=cluster_map,
                        )

                        # residual 统一成 float
                        if isinstance(residual, (list, tuple, np.ndarray)):
                            residual_val = float(residual[0])
                        else:
                            residual_val = float(residual)

                        residual_df.at[t, k] = residual_val
                        weights_df.loc[:, (t, k)] = (
                            weights.reindex(pipe_coords.index)
                            .fillna(0.0)
                            .astype(float)
                        )
                        combination_df.at[t, k] = combo

                print("[DEBUG] residuals for this scenario:", residual_df.iloc[0].tolist())

                # --- 4) 真实泄漏信息 leak_info ---
                leak_events = pd.DataFrame(leak_data, columns=["linkID", "startTime", "endTime"])
                leak_info = leak_events.join(pipe_coords, on="linkID")
                leak_info["startTime"] = pd.to_datetime(leak_info["startTime"]).dt.normalize()
                leak_info["endTime"] = pd.to_datetime(leak_info["endTime"]).dt.normalize()

                # ------------- 5) 对每一个 threshold 独立做“选 k + 评价” -------------
                print("[RESULT]")
                for thr in threshold_list:
                    # 5.1 选 k
                    best_k_series = pd.Series(index=times, dtype=int)
                    best_weights_df = pd.DataFrame(index=pipe_coords.index, columns=times, dtype=float)
                    best_combination_series = pd.Series(index=times, dtype=object)

                    for t in times:
                        res_row = residual_df.loc[t].fillna(np.inf)
                        chosen_k = max_leak

                        for k in range(2, max_leak + 1):
                            prev, curr = res_row[k - 1], res_row[k]
                            if not np.isfinite(prev) or not np.isfinite(curr):
                                continue
                            rel_drop = (prev - curr) / prev if prev != 0 else 0.0
                            if rel_drop < thr:
                                chosen_k = k - 1
                                break

                        best_k_series[t] = chosen_k
                        best_weights_df.loc[:, t] = weights_df.loc[:, (t, chosen_k)]
                        best_combination_series[t] = combination_df.at[t, chosen_k]

                    # 5.2 计算泄漏中心 & 修正度 & 经济价值（对这个 threshold）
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
                        "threshold": thr,
                        "residual_df": residual_df,          # 如不需要可删
                        "weights_df": weights_df,            # 如不需要可删
                        "combination_df": combination_df,    # 如不需要可删
                    }

                    all_results[thr].setdefault(leak_type, {})
                    all_results[thr][leak_type].setdefault(leaknum_str, {})
                    all_results[thr][leak_type][leaknum_str][scen_id] = result
                    print(best_combination_series)
                    print(f"thr={thr}, tp={economic_value['tp']}, fp={economic_value['fp']}, total={economic_value['total']}, num={len(leakage_center)}")

    print("[INFO] 全部工况计算完成（所有 threshold 已记录）")

    # ==============================
    # 6) 统计指标：同样按 threshold 分类
    # leak_stat_df_dict[thr][leak_num] = DataFrame
    # ==============================
    leak_stat_df_dict = {thr: {} for thr in threshold_list}

    for thr in threshold_list:
        for leak_type in all_results[thr].keys():
            for leak_num_str in all_results[thr][leak_type].keys():
                leak_num = int(leak_num_str)
                if leak_num not in leak_stat_df_dict[thr]:
                    leak_stat_df_dict[thr][leak_num] = {}

                for leak_id in all_results[thr][leak_type][leak_num_str].keys():
                    results = all_results[thr][leak_type][leak_num_str][leak_id]

                    ev = results['economic_value']
                    dc = results['detection_correction']

                    leak_stat_df_dict[thr][leak_num][leak_id + f"_{leak_type}"] = {
                        'type': leak_type,
                        'S': ev['S'],
                        'tp': ev['tp'],
                        'fp': ev['fp'],
                        'total': ev['total'],
                        'num': dc.shape[0],
                        'tpr': ev['tp'] / ev['total'] if ev['total'] > 0 else 0.0,
                        'fpr': 0 if ev['fp'] == 0 else ev['fp'] / dc.shape[0],
                        'success': 1 if ev['tp'] == ev['total'] else 0,
                    }

        # 把每个 leak_num 的记录转成 DataFrame 并加 summary 行
        for leak_num, rec_dict in leak_stat_df_dict[thr].items():
            stat_df = pd.DataFrame(rec_dict).T

            summary = pd.Series({
                'type': 'summary',
                'S': stat_df['S'].mean(),
                'tp': stat_df['tp'].sum(),
                'fp': stat_df['fp'].sum(),
                'total': stat_df['total'].sum(),
                'num': stat_df['num'].sum(),
                'tpr': stat_df['tpr'].mean(),
                'fpr': 0 if stat_df['fp'].sum() == 0 else stat_df['fp'].sum() / stat_df['num'].sum(),
                'success': stat_df['success'].sum() / len(stat_df.index) if len(stat_df.index) > 0 else 0.0,
            })
            stat_df.loc['summary'] = summary
            leak_stat_df_dict[thr][leak_num] = stat_df

    # ==============================
    # 7) 保存：一个文件里包含所有 threshold 的统计结果
    # ==============================
    stats_file = os.path.join(
        RESULT_PATH,
        f"multiple_leaks_stats_{params['algorithm']}.pkl"
    )
    with open(stats_file, "wb") as f:
        pickle.dump(leak_stat_df_dict, f)
    print(f"[SAVE] 所有 threshold 的统计结果已保存到: {stats_file}")

    # 如需要保存详细 all_results 也可以单独再存一份：
    detail_file = os.path.join(
        RESULT_PATH,
        f"multiple_leaks_{params['algorithm']}.pkl"
    )
    with open(detail_file, "wb") as f:
        pickle.dump(all_results, f)
    print(f"[SAVE] 所有 threshold 的详细结果已保存到: {detail_file}")

    # ======================================================
    # 8) CSV 输出：每个 threshold + 每个 leak_num 一份 CSV
    #    再输出一个全局 summary 文件
    # ======================================================

    csv_root = os.path.join(RESULT_PATH, "csv_export")
    os.makedirs(csv_root, exist_ok=True)

    summary_rows = []   # 用于汇总所有 threshold 的 summary 行

    for thr in leak_stat_df_dict.keys():
        thr_dir = os.path.join(csv_root, f"threshold_{thr:.2f}")
        os.makedirs(thr_dir, exist_ok=True)

        print(f"[CSV] Saving CSV for threshold={thr:.2f} → {thr_dir}")

        for leak_num, stat_df in leak_stat_df_dict[thr].items():
            csv_file = os.path.join(thr_dir, f"leakNum_{leak_num}.csv")

            # 保存每个 leak_num 的 DataFrame（包含 summary 行）
            stat_df.to_csv(csv_file, encoding="utf-8-sig")
            print(f"   [OK] leakNum={leak_num} saved to {csv_file}")

            # 把 summary 行加入全局 summary
            summary = stat_df.loc["summary"].copy()
            summary["threshold"] = thr
            summary["leak_num"] = leak_num
            summary_rows.append(summary)

    # ------------------------------------------------------
    # 生成全局 summary（所有 threshold × 所有 leak_num）
    # ------------------------------------------------------
    summary_all_df = pd.DataFrame(summary_rows)

    summary_all_csv = os.path.join(csv_root, "summary_all_thresholds.csv")
    summary_all_df.to_csv(summary_all_csv, index=False, encoding="utf-8-sig")

    print(f"[CSV] Global summary saved to {summary_all_csv}")
    print("[INFO] CSV 导出全部完成")


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(description="Run the SARLL leakage sweep.")
    parser.add_argument("--lambda", dest="lasso_lambda", type=float, default=0.05)
    parser.add_argument("--min-leaks", type=int, choices=range(1, 6), default=3)
    args = parser.parse_args(argv)
    global RESULT_PATH, pipe_cluster_df, cluster_sens_df, sensor_sort
    global multiple_leak_pressures, multiple_leak_demands
    lambda_ = args.lasso_lambda
    RESULT_PATH = output_directory(LOCALIZATION, "sarll", f"lambda_{lambda_}")
    os.makedirs(RESULT_PATH, exist_ok=True)
    pipe_cluster_df = pd.read_csv(prepared_input("pipe_clusters.csv"), index_col=0)
    cluster_sens_df = pd.read_csv(prepared_input("cluster_sensitivity_vectors.csv"), index_col=0)
    with open(prepared_input("Sensitivity_Matrix.pickle"),'rb') as f:
        sensor_sort = pickle.load(f)

    multiple_leak_pressures, multiple_leak_demands = read_multiple_leak_pressures()

    wn = wntr.network.WaterNetworkModel(f"{NETWORKS}/L-TOWN_v2_Model_PumpAuto.inp")
    pipe_coords = get_coordinate(wn)

    params = {
        'algorithm': 'lasso',
        'lambda_': lambda_,
        'max_leak': 5,
        'min_leaks': args.min_leaks,
    }

    simulate(params, pipe_coords)


if __name__ == "__main__":
    main()
