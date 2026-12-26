"""Match sensor pressure to pipe templates and estimate a leakage centroid."""

import numpy as np
import pandas as pd
import pickle
from pathlib import Path
from typing import Dict, Iterable, Optional, Tuple, Union
from wdn_ld.leak_detection.methods.paths import prepared_input


def compute_leak_probability(
    sensor_values: pd.Series,
    n_s: int = 1,
    k: int = 10,
    tau_s: float = 0.995,
    eps: float = 1e-8,
    matrix_path: Optional[Union[str, Path]] = None,
):
    """
    候选管道概率划分：局部硬划分 + 全局软相似度

    参数
    ----
    sensor_values : pd.Series
        当前时刻所有传感器的修正压降观测值 v(t)，
        index 为传感器 ID（需能与敏感度矩阵行索引对应）。
    n_s : int
        局部硬划分时，Top-n_s 高响应传感器数量。
    k : int
        软相似度时，观测与模板各自取 Top-k 传感器。
    tau_s : float
        相似度阈值 τ_s，用于筛选候选管道。
    eps : float
        数值稳定项。
    matrix_path : str
        敏感度矩阵（或旧 membership 矩阵）pickle 文件路径，
        形状为 [n_sensors, n_pipes]，行：传感器，列：管道。

    返回
    ----
    pi : pd.Series
        最终泄漏概率分布 π_j(t)，index 为管道 ID。
    H : pd.Series
        局部硬划分指标 H_j(t) ∈ {0,1}。
    S : pd.Series
        软相似度 S_j(t)（未做候选截断前的原始相似度）。
    """
    matcher = PipeResponseMatcher(matrix_path, k=k)
    return matcher.match(sensor_values, n_s=n_s, tau_s=tau_s, eps=eps)


class PipeResponseMatcher:
    """Match alarm pressure against a fixed pipe–sensor template."""

    def __init__(self, matrix_path=None, *, k=10):
        path = matrix_path if matrix_path is not None else prepared_input("sensor_sort.pickle")
        with open(path, "rb") as f:
            matrix = pickle.load(f).astype(float)
        self.sensor_index = matrix.index
        self.pipe_index = matrix.columns
        self.sensor_positions = {sensor: i for i, sensor in enumerate(matrix.index)}
        self.profiles = matrix.to_numpy().T
        self.strongest = [profile.idxmax() for _, profile in matrix.items()]
        self.top_sensors = [set(profile.nlargest(k).index) for _, profile in matrix.items()]
        self.k = k

    def match(self, sensor_values, *, n_s=1, tau_s=0.995, eps=1e-8):
        common_sensors = self.sensor_index.intersection(sensor_values.index)
        if common_sensors.empty:
            raise ValueError("观测值与管段模板没有共同的传感器。")

        observed = sensor_values.loc[common_sensors].astype(float)
        common = set(common_sensors)
        top_hard = set(observed.nlargest(n_s).index) & common
        top_observed = set(observed.nlargest(self.k).index)
        hard = pd.Series([sensor in top_hard for sensor in self.strongest],
                         index=self.pipe_index, dtype=float)

        # Use the same sensor subset and dot product as the original single-alarm evaluator.
        observed_values = observed.reindex(self.sensor_index).to_numpy()
        similarities = []
        for profile, top_template in zip(self.profiles, self.top_sensors):
            subset = (top_observed | top_template) & common
            if not subset:
                similarities.append(0.0)
                continue
            positions = [self.sensor_positions[sensor] for sensor in subset]
            v_sub, m_sub = observed_values[positions], profile[positions]
            denominator = float(np.linalg.norm(v_sub) * np.linalg.norm(m_sub) + eps)
            similarity = float(np.dot(v_sub, m_sub)) / denominator
            similarities.append(0.0 if similarity < 0 else similarity)

        soft = pd.Series(similarities, index=self.pipe_index)
        probabilities = soft.where((soft > tau_s) | (hard > 0), 0.0)
        return probabilities / (probabilities.sum() + eps), hard, soft


def compute_leakage_center_single(
    pi: pd.Series,
    pipe_coords: Union[pd.DataFrame, Dict],
    eta_c: float = 0.05,
    delta_d: float = 300.0,
) -> Tuple[Optional[np.ndarray], Iterable]:
    """
    在给定泄漏概率分布 π_j(t) 和管道坐标的前提下，计算“泄漏重心”。

    参数
    ----
    pi : pd.Series
        泄漏概率分布 π_j(t)，index 为管道 ID，值 ∈ [0,1]，建议已归一化。
    pipe_coords : DataFrame 或 dict
        管道几何中心坐标：
        - 若为 DataFrame：index 为管道 ID，列名为 'x','y' 或 'X','Y'；
        - 若为 dict：键为管道 ID，值为 (x, y) 元组。
    eta_c : float
        累积概率阈值 η_c，用于选取高置信管道子集（0~1）。
    delta_d : float
        聚集性阈值 δ_d，控制重心周围最大欧氏距离上限（单位与坐标一致）。

    返回
    ----
    center : np.ndarray or None
        泄漏重心坐标 [x_center, y_center]；若无法计算则为 None。
    selected_pipes : list
        参与重心计算的管道 ID 列表（贪心筛选后的 S）。
    """

    # 1) 预处理：只保留有坐标的管道
    if isinstance(pipe_coords, pd.DataFrame):
        # 兼容 'x','y' 或 'X','Y'
        if {"x", "y"}.issubset(pipe_coords.columns):
            coord_df = pipe_coords[["x", "y"]]
        elif {"X", "Y"}.issubset(pipe_coords.columns):
            coord_df = pipe_coords[["X", "Y"]].rename(columns={"X": "x", "Y": "y"})
        else:
            raise ValueError("pipe_coords DataFrame 中未找到 'x','y' 或 'X','Y' 列")
    else:
        # dict -> DataFrame
        coord_df = pd.DataFrame.from_dict(pipe_coords, orient="index", columns=["x", "y"])

    # 对齐：只保留同时在 pi 和 coord_df 中存在的管道
    common_pipes = coord_df.index.intersection(pi.index)
    if len(common_pipes) == 0:
        return None, []

    pi = pi.loc[common_pipes].astype(float)
    coord_df = coord_df.loc[common_pipes].astype(float)

    # 若所有概率几乎为 0，则无法可靠定位
    if pi.sum() <= 0:
        return None, []

    # 2) 按概率从大到小排序
    pi_sorted = pi.sort_values(ascending=False)
    pipes_sorted = pi_sorted.index.tolist()
    probs_sorted = pi_sorted.values

    # 3) 高置信子集 \hat{C}(t)：累积概率 <= eta_c 的前缀
    cum_prob = 0.0
    high_conf_pipes = []
    for pid, p_val in zip(pipes_sorted, probs_sorted):
        if cum_prob + p_val <= eta_c:
            high_conf_pipes.append(pid)
            cum_prob += p_val
        else:
            break

    # 如果 eta_c 很小或概率很集中，可能只选到 1 条
    if not high_conf_pipes:
        # 回退：至少选取概率最大的 1 条管道
        high_conf_pipes = [pipes_sorted[0]]

    # 4) 贪心聚类：在高置信集合内构造空间聚集子集 S
    # 初始化 S 为概率最大的一条管道
    S = [pipes_sorted[0]]
    coords_S = coord_df.loc[S].values
    probs_S = pi.loc[S].values

    # 依次尝试将 high_conf_pipes \ S 中的管道加入
    for pid in high_conf_pipes:
        if pid in S:
            continue

        # 尝试加入后的新集合 S'
        S_candidate = S + [pid]
        coords_candidate = coord_df.loc[S_candidate].values
        probs_candidate = pi.loc[S_candidate].values

        # 加权重心 C_{S ∪ {ℓ}}(t)
        weight_sum = probs_candidate.sum()
        center_candidate = np.sum(coords_candidate * probs_candidate[:, None], axis=0) / weight_sum

        # 计算所有管道到新重心的最大距离
        dists = np.linalg.norm(coords_candidate - center_candidate[None, :], axis=1)
        if dists.max() <= delta_d:
            # 满足聚集性约束：接纳该管道
            S = S_candidate
            coords_S = coords_candidate
            probs_S = probs_candidate
        # 否则跳过该管道

    # 5) 最终重心（基于 S）
    if len(S) == 0:
        return None, []

    weight_sum = probs_S.sum()
    center = np.sum(coords_S * probs_S[:, None], axis=0) / (weight_sum if weight_sum > 0 else 1.0)

    return center, S
