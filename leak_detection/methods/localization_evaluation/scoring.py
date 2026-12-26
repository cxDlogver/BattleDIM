"""Match alarm centroids to active leakage events and compute the economic score."""

import numpy as np
import pandas as pd


def get_active_leaks(leak_info: pd.DataFrame, current_time: pd.Timestamp) -> pd.DataFrame:
    """
    给定当前时间，返回当前处于泄漏状态的泄漏事件（index=linkID）。
    """
    info = leak_info.copy()
    info["startTime"] = pd.to_datetime(info["startTime"])
    info["endTime"] = pd.to_datetime(info["endTime"])
    current_time += pd.Timedelta(minutes=60*24-1)
    mask = (info["startTime"] <= current_time) & (current_time <= info["endTime"])
    active = info.loc[mask].set_index("linkID")
    return active


def get_leakage_center(
    center_df: pd.DataFrame,
    pipe_coords: pd.DataFrame,
    leak_info: pd.DataFrame,
    distance_thresh: float = 300.0,
) -> pd.DataFrame:
    """
    已经有每个时刻的泄漏重心 (x_center, y_center)，
    参数
    ----
    center_df : DataFrame
        行索引为时间（DatetimeIndex 或可以转为 datetime 的字符串），
        至少包含列: 'x_center', 'y_center'。
    pipe_coords : DataFrame
        index 为管道 ID（与 leak_info['linkID'] 同一编号体系），
        列包含 'x', 'y'。
    leak_info : DataFrame
        泄漏事件信息，至少包含:
        ['linkID', 'x', 'y', 'startTime', 'endTime']。
    distance_thresh : float
        认为“重心覆盖到泄漏管道”的最大距离阈值。

    返回
    ----
    leakage_center : DataFrame
        index 为时间，列为:
        ['x_center', 'y_center', 'distance', 'pipe', 'min_pipe'] + 每条真实泄漏管道的列
    """

    results = []
    leak_names = leak_info["linkID"].tolist()

    # 方便按 linkID 取坐标
    leak_info_idx = leak_info.set_index("linkID")

    for time, row in center_df.iterrows():
        current_time = pd.to_datetime(time)

        x_center_final = row.get("x_center", np.nan)
        y_center_final = row.get("y_center", np.nan)

        # 如果该时刻没有重心（NaN），直接填空
        if pd.isna(x_center_final) or pd.isna(y_center_final):
            distances = pd.Series(np.nan, index=leak_names)
            results.append(
                [np.nan, np.nan, [], [], np.nan] + distances.tolist()
            )
            continue

        # 当前时刻的真实泄漏集合
        active_leaks = get_active_leaks(leak_info, current_time)

        if active_leaks.empty:
            # 没有真实泄漏，就把所有距离设为 inf
            distances = pd.Series(np.inf, index=leak_names)
        else:
            # 先按 linkID 对齐坐标
            leak_coords = leak_info_idx.loc[leak_names, ["x", "y"]]
            dx = leak_coords["x"].values - x_center_final
            dy = leak_coords["y"].values - y_center_final
            dvals = np.sqrt(dx**2 + dy**2)

            distances = pd.Series(dvals, index=leak_names)

            # 只有当前处于 active 的泄漏才认为“有效”，非 active 的距离设置为 inf
            inactive_mask = ~distances.index.isin(active_leaks.index)
            distances.loc[inactive_mask] = np.inf

        # 距离阈值内的真实泄漏及其 ID
        in_range = distances[distances < distance_thresh]
        in_range_ids = list(in_range.index)
        in_range_vals = list(in_range.values)

        # 找出距离重心最近的管道（用所有管道坐标去匹配）
        try:
            pipe_dx = pipe_coords["x"] - x_center_final
            pipe_dy = pipe_coords["y"] - y_center_final
            pipe_dist = np.sqrt(pipe_dx**2 + pipe_dy**2)
            min_pipe = pipe_dist.idxmin()
        except Exception:
            min_pipe = np.nan

        # 结果一行：
        # [x_center, y_center, 距离列表, 管道ID列表, 最近管道] + 各真实泄漏的距离
        results.append(
            [time, x_center_final, y_center_final,
             in_range_vals, in_range_ids, min_pipe] + distances.tolist()
        )

    columns = (
        ["time", "x_center", "y_center", "distance", "pipe", "min_pipe"]
        + [f"{name}" for name in leak_names]
    )
    leakage_center = pd.DataFrame(results, index=range(len(results)), columns=columns)
    return leakage_center


def generate_detection_correction(leakage_center, leak_info):
    """
    生成检测表格，包括 detection_time, start_time, pipe, distance
    """
    records = []

    # 先按 startTime 对 leak_info 排序
    leak_info_sorted = leak_info.sort_values("startTime").reset_index(drop=True)

    # 遍历 detection_flag_times 的每个时间点
    leak_info_remaining = leak_info_sorted.copy()
    for _, row in leakage_center.iterrows():
        det_time = row['time']
        lc_row = leakage_center.iloc[row.name]
        min_pipe = lc_row['pipe']
        min_distance = lc_row['distance']


        # 找出 min_pipe 对应的泄漏事件
        pipe_leaks = leak_info_remaining[leak_info_remaining['linkID'].isin(min_pipe)]
        # 默认误报
        start_time = pd.NaT

        if min_distance != []:
            for idx, leak in pipe_leaks.iterrows():
                # 当前 detection 在该泄漏事件时间段内
                if leak['startTime'] <= det_time+pd.Timedelta(minutes=60*24-1) <= leak['endTime']:
                    start_time = leak['startTime']
                    pipe = leak['linkID']
                    leak_info_remaining = leak_info_remaining.drop(idx)
                    records.append([det_time, start_time, pipe, lc_row[pipe]])
        else:
            records.append([det_time, start_time, np.nan, np.nan])

    # 构造结果表格
    detection_correction = pd.DataFrame(records, columns=['detection_time', 'start_time', 'pipe', 'distance'])
    return detection_correction, leak_info_remaining


def calculate_economic_value(
    detection_correction: pd.DataFrame,
    leakage_center: pd.DataFrame,
    leak_info: pd.DataFrame,
    leak_demands: pd.DataFrame,
    unit_price: float = 0.8,
    unit_volume: float = 28432.0,
    repair_unit_cost: float = 500.0,
):
    """
    计算纠错表格的经济值（加入时间类型统一转换，避免 str 与 Timestamp 混用报错）

    参数
    ----
    detection_correction : DataFrame
        必须包含列 ['detection_time', 'pipe', 'distance']（pipe 可能为 NaN）
    leakage_center : DataFrame
        用于估算维护成本（按时间步数量统计）
    leak_info : DataFrame
        至少包含 ['linkID', 'startTime', 'endTime']，
        startTime / endTime 将会被统一转为 datetime
    leak_demands : DataFrame
        泄漏流量序列：
        - 如果存在 'Timestamp' 列，则使用该列作为时间索引
        - 否则使用现有 index，并统一转为 datetime
        列名形如 'xxx_leaknode' 或 'pipeID'

    其他参数
    --------
    unit_price : float
        单位水价（默认 0.8）
    unit_volume : float
        单位体积经济权重（默认 28432）
    repair_unit_cost : float
        每个时间步的维护成本（默认 500）

    返回
    ----
    dict，包含：
        perfect, S, cost_w, cost_r, tp, fp, total
    """

    # -------- 1. 时间列统一转为 datetime --------
    leak_demands = leak_demands.copy()

    if "Timestamp" in leak_demands.columns:
        leak_demands["Timestamp"] = pd.to_datetime(leak_demands["Timestamp"])
        leak_demands = leak_demands.set_index("Timestamp")
    else:
        leak_demands.index = pd.to_datetime(leak_demands.index)

    leak_info = leak_info.copy()
    leak_info["startTime"] = pd.to_datetime(leak_info["startTime"])
    leak_info["endTime"] = pd.to_datetime(leak_info["endTime"])

    detection_correction = detection_correction.copy()
    detection_correction["detection_time"] = pd.to_datetime(
        detection_correction["detection_time"]
    )

    # -------- 2. 统计量：tp / fp / total --------
    leak_num = len(leak_demands.columns)          # 你当前逻辑：以泄漏流量列数为“总数”
    detection_num = len(detection_correction.dropna(subset=["pipe"]))
    error_num = len(detection_correction) - detection_num

    tp = detection_num
    fp = error_num
    total = leak_num

    # -------- 3. 计算漏水收益 cost_w --------
    cost_w = 0.0

    for idx in detection_correction.index:
        pipe = detection_correction.loc[idx, "pipe"]

        # pipe 为 NaN → 视为误报，不计收益
        if pd.isna(pipe):
            continue

        detection_time = detection_correction.loc[idx, "detection_time"]

        # 查找该 pipe 对应的泄漏时间段
        info_rows = leak_info[leak_info["linkID"] == pipe]
        if info_rows.empty:
            # 找不到该管道对应的泄漏事件，跳过
            # print(f"在 leak_info 中未找到管道 {pipe} 的泄漏记录")
            continue

        end_time = info_rows["endTime"].iloc[0]

        # 如果 detection_time 在该泄漏事件结束之后，也不计收益
        if detection_time > end_time:
            continue

        # 根据列名匹配泄漏流量
        col_leaknode = f"{pipe}_leaknode"
        col_plain = f"{pipe}"

        if col_leaknode in leak_demands.columns:
            col_name = col_leaknode
        elif col_plain in leak_demands.columns:
            col_name = col_plain
        else:
            print(f"管道 {pipe} 没有对应的泄漏节点或流量数据")
            continue

        # 防御性处理：截断时间范围到 leak_demands 的索引范围
        t_min, t_max = leak_demands.index.min(), leak_demands.index.max()
        t_start = max(detection_time, t_min)
        t_end = min(end_time, t_max)

        if t_start > t_end:
            # 时间窗口与流量数据没有交集
            continue

        # 该管道在整个周期内的总泄漏量（用于归一化）
        total_leak = leak_demands[col_name].sum()
        if total_leak <= 0:
            continue

        # 检测之后到结束的泄漏量占比
        leak_segment = leak_demands.loc[t_start:t_end, col_name].sum()
        contrib = (leak_segment / total_leak) * unit_volume

        cost_w += contrib

    # 单位水价
    cost_w *= unit_price

    # -------- 4. 维护成本 cost_r --------
    # 这里沿用你的逻辑：每个时间步一个固定维护成本
    cost_r = repair_unit_cost * len(leakage_center.index)

    # 综合指标
    S = cost_w - cost_r

    # -------- 5. 理想收益 perfect --------
    perfect = 0.0
    for col in leak_demands.columns:
        total_leak = leak_demands[col].sum()
        if total_leak <= 0:
            continue
        # 全部被“完美利用”的情况
        contrib = (total_leak / total_leak) * unit_volume * unit_price
        perfect += contrib

    return {
        "perfect": perfect,
        "S": S,
        "cost_w": cost_w,
        "cost_r": cost_r,
        "tp": tp,
        "fp": fp,
        "total": total,
    }
