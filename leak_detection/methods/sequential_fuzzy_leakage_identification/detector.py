"""Apply sequential state inference and collect sensor alarms."""

import numpy as np
import pandas as pd
from wdn_ld.leak_detection.methods.sequential_fuzzy_leakage_identification.baseline_feedback import apply_baseline_feedback
from wdn_ld.leak_detection.methods.sequential_fuzzy_leakage_identification.fuzzy_inference import (
    LeakageFIS,
    compute_multiscale_features,
)


def run(fix_pressure, fis_param, sensors=None, *, tolerate_noise=True, return_feedback=False):
    """
    基于FIS的泄漏识别
    :param fix_pressure: 修正后的压力时序数据
    :param fis_param: FIS参数
    :param sensors: 传感器列表
    :return: fis_result, day_result_step, pressure_result
    fis_result: 模糊推理结果，每个传感器的状态结果
    day_result_step: 去除已有泄漏的中间状态
    pressure_result: 修正后的压力时序数据（去除已有泄漏的影响）
    """
    day_pressure = fix_pressure.resample('D').mean()
    fix_pressure_2 = fix_pressure.resample('D').mean()
    # fix_pressure_2.loc[:, :] -= (fix_pressure_2.loc[fix_pressure_2.index[0], :])
    # print(fix_pressure_2)
    pressure_result = pd.DataFrame(columns=fix_pressure_2.columns)
    fis_result = {col: pd.DataFrame() for col in fix_pressure_2.columns}
    correction_value = pd.DataFrame(0, index=fix_pressure_2.index, columns=fix_pressure_2.columns)

    noise_tolerance_days = 3  # 新增：Noise 容忍天数
    if sensors is None:
        print("未指定传感器. 请指定 DMA_AB_sensors 或 DMA_C_sensors.")
        return None

    leak_thresh = fis_param['leak_thresh']
    fis = LeakageFIS(
        fis_param['th_diff1'],
        fis_param['th_diff4'],
        fis_param['th_diff7'],
    )

    # 初始化状态存储

    def init_state_store():
        state_store = {}
        for col in fix_pressure_2.columns:
            state_store[col] = {
                'prev_state': None,
                'in_leak': False,
                'leak_start': None,
                'neg_cum': 0.0,
                'leak_cum': 0.0,
                'leak_days': 0,
                'recent_noise_days': 0,  # 新增：记录连续Noise天数
            }
        return state_store

    state_store = init_state_store()
    for current_day in fix_pressure_2.index:
        day_result = fix_pressure_2.loc[current_day]
        day_result = day_result.to_frame().T
        day_result.index = [current_day]

        def mark_leak(colname, at_dt, current_day):
            if at_dt not in fis_result[colname].index:
                placeholder = fis_result[colname].iloc[[-1]].copy()
                placeholder.index = [at_dt]
                fis_result[colname] = pd.concat([fis_result[colname], placeholder])
            fis_result[colname].at[at_dt, 'leak_flag'] = True
            fis_result[colname].at[current_day, 'detection_flag'] = True

        # --- 累积窗口结果 ---
        is_correction = False
        is_flag = None
        start_correction = fix_pressure_2.index.max()
        start_day = current_day - pd.Timedelta(days=7)
        recent_days = fix_pressure_2.loc[max(start_day, fix_pressure_2.index[0]):current_day + pd.Timedelta(days=1)]
        previous_day = max(current_day - pd.Timedelta(days=1), day_pressure.index[0])

        for col in sensors:
            y_recent = recent_days[col].fillna(method='ffill').fillna(0)
            features = compute_multiscale_features(y_recent)

            if current_day in features.index:
                today_fis = fis.evaluate_series(
                    day_pressure.loc[previous_day, col],
                    features.loc[[current_day], ['diff_1', 'diff_4', 'diff_7']],
                )

                if fis_result[col].empty:
                    fis_result[col] = today_fis.copy()
                    for fld in ['leak_cum', 'neg_cum' ,'leak_days', 'leak_flag', 'model_correction',
                                'detection_flag']:
                        fis_result[col][fld] = np.nan if fld not in ['leak_flag', 'model_correction'] else False
                else:
                    fis_result[col] = pd.concat(
                        [fis_result[col], today_fis[~today_fis.index.isin(fis_result[col].index)]])
                    for fld in ['leak_cum', 'neg_cum' ,'leak_days', 'leak_flag', 'model_correction',
                                'detection_flag']:
                        if fld not in fis_result[col].columns:
                            fis_result[col][fld] = np.nan if fld not in ['leak_flag', 'model_correction'] else False

                # === 状态机逻辑更新 ===
                s = state_store[col]
                curr = str(today_fis['State'].iloc[0]) if 'State' in today_fis.columns else None
                s['neg_cum'] = min(0, day_result.loc[current_day, col])
                if s['neg_cum'] < -leak_thresh:
                    is_correction = True
                    start_correction = min(start_correction, current_day)
                    is_flag = 'Neg'

                # === Leak 状态判定 ===
                if curr == 'Leak':
                    # 开始或持续渐进
                    if not s['in_leak']:
                        s['in_leak'] = True
                        s['leak_start'] = current_day
                        s['leak_cum'] = max(0, day_result.loc[current_day, col])
                        s['leak_days'] = 1
                    else:
                        # 突变结束（prev was Sudden）
                        s['leak_cum'] = max(0, s['leak_cum']+day_result.loc[current_day, col])
                        s['leak_days'] += 1
                    s['recent_noise_days'] = 0  # 重置噪声计数

                elif curr == 'Noise':
                    # 若已处于渐进状态且渐进天数>4
                    if tolerate_noise and s['in_leak'] and s['leak_days'] > 4:
                        s['recent_noise_days'] += 1
                        # 若噪声未连续3天以内，继续保持渐进状态
                        if s['recent_noise_days'] <= noise_tolerance_days:
                            s['leak_cum'] = max(0, s['leak_cum']+day_result.loc[current_day, col])
                            fis_result[col].at[current_day, 'State'] = 'Leak'
                        else:
                            # 超出容忍天数，认为渐进结束
                            # 若此前已满足阈值或天数，则标记模型校正区间
                            if (s['leak_cum'] < leak_thresh):
                                s.update({
                                    'in_leak': False,
                                    'leak_start': None,
                                    'leak_cum': 0.0,
                                    'leak_days': 0,
                                    'recent_noise_days': 0,
                                    'is_leak': False
                                })
                    else:
                        # 结束标志
                        if s['in_leak']:
                            if (s['leak_cum'] < leak_thresh):
                                s.update({
                                    'in_leak': False,
                                    'leak_start': None,
                                    'leak_cum': 0.0,
                                    'leak_days': 0,
                                    'recent_noise_days': 0,
                                    'is_leak': False
                                })
                elif curr == 'End':
                    # 状态为End 一定模型校正
                    is_correction = True
                    start_correction = min(start_correction, current_day)
                    is_flag = 'End'

                # 更新结果持久化
                fis_result[col].at[current_day, 'leak_cum'] = s['leak_cum']
                fis_result[col].at[current_day, 'leak_days'] = s['leak_days']

                # 在渐进状态下 达到 阈值 则直接标记并进行模型校正
                if (s['leak_cum'] >= leak_thresh):
                    mark_leak(col, s['leak_start'], current_day)
                    is_correction = True
                    start_correction = min(start_correction, s['leak_start'])
                    is_flag = 'Leak'

                s['prev_state'] = curr
        pressure_result = pd.concat([pressure_result, fix_pressure_2.loc[current_day].to_frame().T])
        if is_correction:
            apply_baseline_feedback(
                fix_pressure_2, correction_value, fis_result, sensors,
                start_correction, current_day, is_flag,
            )
            if is_flag == 'Leak':
                for col in state_store.keys():
                    s = state_store[col]
                    s.update({
                        'in_leak': False,
                        'leak_start': None,
                        'leak_cum': 0.0,
                        'recent_noise_days': 0,
                        'is_leak': False
                    })

    result = fis_result, fix_pressure_2, pressure_result
    return (*result, correction_value) if return_feedback else result


def collect_leak_detection_times(fis_result):
    leak_records = []
    detect_records = []

    for sensor, df in fis_result.items():
        if not isinstance(df.index, pd.DatetimeIndex):
            continue  # 跳过无时间索引的结果

        if 'leak_flag' in df.columns:
            leak_times = df.index[df['leak_flag'] == True]
            leak_records.extend([(t, sensor) for t in leak_times])

        if 'detection_flag' in df.columns:
            detect_times = df.index[df['detection_flag'] == True]
            detect_records.extend([(t, sensor) for t in detect_times])

    # 转换为DataFrame
    leak_df = pd.DataFrame(leak_records, columns=['time', 'sensor'])
    detect_df = pd.DataFrame(detect_records, columns=['time', 'sensor'])

    # 按时间聚合：每个时间点对应传感器列表
    leak_flag_times = (
        leak_df.groupby('time')['sensor']
        .apply(list)
        .reset_index()
        .rename(columns={'sensor': 'sensors'})
        .sort_values('time')
        .reset_index(drop=True)
    )

    detection_flag_times = (
        detect_df.groupby('time')['sensor']
        .apply(list)
        .reset_index()
        .rename(columns={'sensor': 'sensors'})
        .sort_values('time')
        .reset_index(drop=True)
    )

    sensor_leak_dict = {}
    for _, row in leak_flag_times.iterrows():
        t = row['time']
        for s in row['sensors']:
            sensor_leak_dict.setdefault(s, []).append(t)

    # 对每个传感器的时间列表进行排序
    for s in sensor_leak_dict:
        sensor_leak_dict[s] = sorted(sensor_leak_dict[s])

    # 增加列 max_leak_time
    max_leak_times = []
    for _, row in detection_flag_times.iterrows():
        det_time = row['time']
        sensors = row['sensors']
        max_times = []

        for s in sensors:
            if s in sensor_leak_dict:
                # 只保留小于等于当前 detection_time 的 leak_time
                valid_times = [t for t in sensor_leak_dict[s] if t <= det_time]
                if valid_times:
                    max_times.append(max(valid_times))

        if max_times:
            max_leak_times.append(max(max_times))
        else:
            max_leak_times.append(pd.NaT)

    detection_flag_times['max_leak_time'] = max_leak_times

    return leak_flag_times, detection_flag_times
