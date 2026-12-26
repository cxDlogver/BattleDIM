"""Evaluate sparse multi-source candidates for localization diagnostics and SARLL."""

import itertools
import numpy as np
import pandas as pd
import pickle
from collections import defaultdict
from pathlib import Path
from sklearn.linear_model import ElasticNet, Lasso
from sklearn.preprocessing import StandardScaler
from typing import Optional, Union
from wdn_ld.leak_detection.methods.benchmark import DMA_AB_sensors
from wdn_ld.leak_detection.methods.localization_evaluation.scoring import get_active_leaks
from wdn_ld.leak_detection.methods.paths import prepared_input


def group_lasso_admm_scaled(
    v_scaled: np.ndarray,
    M_scaled: np.ndarray,
    groups_local: dict,
    lam: float = 0.1,
    rho: float = 1.0,
    max_iter: int = 200,
    tol: float = 1e-4,
):
    N, P = M_scaled.shape
    H = M_scaled
    Ht = H.T
    HtH = Ht @ H
    A = HtH + rho * np.eye(P)
    A_inv = np.linalg.inv(A)

    Hty = Ht @ v_scaled
    x = np.zeros(P)
    z = np.zeros(P)
    u = np.zeros(P)

    for it in range(max_iter):
        rhs = Hty + rho * (z - u)
        x_new = A_inv @ rhs

        z_new = np.zeros_like(z)
        for g_id, idx in groups_local.items():
            v_g = x_new[idx] + u[idx]
            norm_v = np.linalg.norm(v_g, 2)
            if norm_v <= lam / rho:
                z_new[idx] = 0.0
            else:
                factor = 1.0 - (lam / (rho * norm_v))
                z_new[idx] = factor * v_g

        u_new = u + (x_new - z_new)

        r_norm = np.linalg.norm(x_new - z_new)
        x, z, u = x_new, z_new, u_new
        if r_norm < tol:
            break

    v_hat_scaled = H @ z
    residual = np.linalg.norm(v_scaled - v_hat_scaled)
    return z, residual


def solve_sparse_weights_scaled(
    v_scaled: np.ndarray,
    M_scaled: np.ndarray,
    algorithm: str = "lasso",
    lambda_: float = 0.1,
    max_iter: int = 200,
    groups_local: dict = None,   # Group Lasso 需要的 group 映射
):
    """
    稀疏求解器（在“已标准化空间”中工作）：
        给定 v_scaled, M_scaled，求解 v_scaled ≈ M_scaled @ w

    支持算法：
        "ls" / "least_squares" : 最小二乘 (不加正则)
        "ridge"                : L2 正则（岭回归）
        "lasso"                : L1 正则
        "elastic_net"/"enet"   : L1 + L2 弹性网络
        "sbl"                  : ARD-SBL
        "group_lasso"          : Group Lasso (group-wise L2)

    参数
    ----
    v_scaled : (N_sensors,)
    M_scaled : (N_sensors, N_pipes)
    lambda_  : 对 LASSO / Ridge / Elastic Net / Group Lasso 为正则系数
    groups_local : dict 或 None
        algorithm="group_lasso" 时必须提供:
            group_id -> 局部管道索引数组

    返回
    ----
    w : (N_pipes,)
        归一化后的非负权重（可视作相对泄漏概率）
    residual : float
        残差范数 ||v_scaled - M_scaled @ w||
    """
    algo = algorithm.lower()
    y = v_scaled
    Phi = M_scaled  # (N, D)
    N, D = Phi.shape

    # --------- 0) 纯最小二乘 LS ---------
    if algo in ("ls", "least_squares"):
        # 最小二乘：min ||y - Phi w||_2^2
        # 用 lstsq 防止病态
        w_raw, *_ = np.linalg.lstsq(Phi, y, rcond=None)
        v_hat_scaled = Phi @ w_raw
        residual = np.linalg.norm(y - v_hat_scaled)
        w = np.abs(w_raw)

    # --------- 0.5) Ridge（L2 正则）---------
    elif algo == "ridge":
        # min ||y - Phi w||_2^2 + lambda * ||w||_2^2
        A = Phi.T @ Phi + lambda_ * np.eye(D)
        b = Phi.T @ y
        w_raw = np.linalg.solve(A, b)
        v_hat_scaled = Phi @ w_raw
        residual = np.linalg.norm(y - v_hat_scaled)
        w = np.abs(w_raw)

    # --------- 0.75) Elastic Net（L1+L2）---------
    elif algo in ("elastic_net", "enet"):
        # 目标：min 0.5||y - Phi w||^2 + lambda*(alpha||w||_1 + (1-alpha)/2 ||w||_2^2)
        # 这里将 lambda_ 作为整体正则强度，alpha 固定为 0.5（L1:L2 各一半）
        model = ElasticNet(
            alpha=lambda_,
            l1_ratio=0.5,      # L1:L2 比例，后续需要可以外部再做成参数
            fit_intercept=False,
            max_iter=10000
        )
        model.fit(Phi, y)
        v_hat_scaled = model.predict(Phi)
        residual = np.linalg.norm(y - v_hat_scaled)
        w = np.abs(model.coef_)

    # --------- 1) LASSO 情况 ---------
    elif algo == "lasso":
        model = Lasso(alpha=lambda_, positive=False, max_iter=10000)
        model.fit(Phi, y)
        v_hat_scaled = model.predict(Phi)
        residual = np.linalg.norm(y - v_hat_scaled)
        w = np.abs(model.coef_)

    # --------- 2) SBL 情况（简单 ARD-SBL 实现） ---------
    elif algo == "sbl":
        gamma = np.ones(D)   # 各管道先验方差 γ_i
        sigma2 = 1.0         # 噪声方差

        for it in range(max_iter):
            Gamma = np.diag(gamma)
            S_inv = sigma2 * np.eye(N) + Phi @ Gamma @ Phi.T
            S = np.linalg.inv(S_inv)

            Sigma = Gamma - Gamma @ Phi.T @ S @ Phi @ Gamma
            mu = (1.0 / sigma2) * Sigma @ Phi.T @ y

            gamma_new = mu**2 + np.diag(Sigma)
            gamma_new = np.maximum(gamma_new, 1e-12)

            if np.linalg.norm(gamma_new - gamma) < 1e-4 * np.linalg.norm(gamma):
                gamma = gamma_new
                break
            gamma = gamma_new

        v_hat_scaled = Phi @ mu
        residual = np.linalg.norm(y - v_hat_scaled)
        w = np.abs(mu)

    # --------- 3) Group Lasso 情况 ---------
    elif algo == "group_lasso":
        if groups_local is None:
            raise ValueError("algorithm='group_lasso' 时必须提供 groups_local")
        w_raw, residual = group_lasso_admm_scaled(
            v_scaled=y,
            M_scaled=Phi,
            groups_local=groups_local,
            lam=lambda_,
            rho=1.0,
            max_iter=max_iter,
            tol=1e-4,
        )
        w = np.abs(w_raw)

    else:
        raise ValueError(f"Unknown algorithm: {algorithm}")

    # 归一化成“概率权重”
    if w.sum() > 0:
        w = w / w.sum()
    return w, residual


def leak_probability_cluster(
    sensor_values: pd.Series,
    p: int = 10,
    sensors: list = None,
    lambda_: float = 0.1,
    leak_count: int = 1,
    algorithm: str = "lasso",
    membership_path: Optional[Union[str, Path]] = None,
    clusters = None,
    cluster_map = None
):
    # === 1. 加载敏感度矩阵 ===
    if membership_path is None:
        membership_path = prepared_input("Sensitivity_Matrix.pickle")
    with open(membership_path, "rb") as f:
        membership = pickle.load(f)   # index=传感器, columns=管道

    # 对齐传感器
    if sensors is not None:
        sensor_values = sensor_values.loc[sensors]
        membership = membership.loc[sensors]

    # === 4. 标准化 ===
    v = sensor_values.values.astype(float)
    scaler_v = StandardScaler(with_std=True)
    v_scaled = scaler_v.fit_transform(v.reshape(-1, 1)).ravel()

    M_full = membership.values.astype(float)
    scaler_M = StandardScaler(with_std=True)
    M_full_scaled = scaler_M.fit_transform(M_full)

    baseline_residual = np.linalg.norm(v_scaled)
    zero_weights = pd.Series(0.0, index=membership.columns)  # 所有管道

    if leak_count == 0:
        return [], baseline_residual, zero_weights

    # === 5. 内部求解函数（几乎不用动） ===
    def compute_residual_and_weights(candidate_pipes, combo_clusters):
        if len(candidate_pipes) == 0:
            return baseline_residual, zero_weights.copy()

        pipe_idx = [membership.columns.get_loc(p) for p in candidate_pipes]
        M_scaled = M_full_scaled[:, pipe_idx]

        groups_local = None
        if algorithm.lower() == "group_lasso":
            pipe_to_local = {pipe: i for i, pipe in enumerate(candidate_pipes)}
            groups_local = {}
            for c in combo_clusters:
                pipes_c = cluster_map.get(c, [])
                local_idx = [
                    pipe_to_local[p] for p in pipes_c if p in pipe_to_local
                ]
                if len(local_idx) > 0:
                    groups_local[c] = np.array(local_idx, dtype=int)
            if not groups_local:
                return baseline_residual, zero_weights.copy()

        w_sub, residual = solve_sparse_weights_scaled(
            v_scaled=v_scaled,
            M_scaled=M_scaled,
            algorithm=algorithm,
            lambda_=lambda_,
            max_iter=200,
            groups_local=groups_local,
        )

        weights = zero_weights.copy()
        weights.loc[candidate_pipes] = w_sub
        return residual, weights

    # === 6. 枚举 k 个“区域”组合 ===
    best_residual = baseline_residual
    best_combination = []
    best_weights = zero_weights.copy()

    for combo in itertools.combinations(clusters, leak_count):
        candidate_pipes = []
        for c in combo:
            candidate_pipes += cluster_map.get(c, [])

        residual, weights = compute_residual_and_weights(candidate_pipes, combo)

        if residual < best_residual:
            best_residual = residual
            best_combination = list(combo)
            best_weights = weights

    return best_combination, best_residual, best_weights.sort_values(ascending=False)


def compute_leakage_center(
    max_leak,
    times,
    pipe_coords: pd.DataFrame,
    best_k_series: pd.Series,
    best_weights_df: pd.DataFrame,
    leak_info: pd.DataFrame,
    pipe_cluster_df: pd.DataFrame,
    threshold: float = 300.0,
):
    """
    基于管道聚类结果（pipe_cluster_df['cluster']）计算每个时刻的泄漏重心，
    并统计重心与真实泄漏管段之间的距离。

    参数
    ----
    max_leak : int
        最大泄漏点数（用于重心结果 DataFrame 的行数）
    times : list / Index
        时间序列
    pipe_coords : DataFrame
        管道坐标，index=pipe_id, columns=['x','y'] 或类似二维坐标
    best_k_series : Series
        每个时间对应的最优泄漏点数 K_opt，index=times
    best_weights_df : DataFrame
        每个时间对应的管道泄漏权重 w，columns=times, index=pipe_id
    leak_info : DataFrame
        真实泄漏信息，至少包含 ['linkID','x','y']，以及可选的激活状态信息
    pipe_cluster_df : DataFrame
        管道聚类结果，index=pipe_id，必须包含 'cluster' 列
    threshold : float
        统计“阈值内泄漏管道”的距离阈值

    返回
    ----
    leak_distance_df : DataFrame
        每个时间、每个泄漏中心与真实泄漏管段之间的距离信息。
    """

    # === 0) 基本检查 ===
    if "cluster" not in pipe_cluster_df.columns:
        raise ValueError("pipe_cluster_df 必须包含 'cluster' 列。")

    # 将每条管道的簇标签取出来，index=pipe_id, value=cluster_id
    pipe_clusters = pipe_cluster_df["cluster"]

    # === 1) 存重心的 DataFrame：行=最多 max_leak 个中心，列=时间 ===
    leak_centers_df = pd.DataFrame(index=range(max_leak), columns=times, dtype=object)

    # === 2) 遍历每个时间，计算泄漏重心 ===
    for t in times:
        k_opt = int(best_k_series[t])           # 该时刻的“最优泄漏点数”
        weights = best_weights_df[t].fillna(0.) # 该时刻所有管道的泄漏权重 w (Series, index=pipe_id)

        positive_mask = weights > 0
        pipes_pos = weights[positive_mask].index.tolist()

        if len(pipes_pos) > 0:
            X = pipe_coords.loc[pipes_pos].values  # 候选泄漏管道的坐标
            w = weights[positive_mask].values      # 对应权重
        else:
            X = np.empty((0, 2))
            w = np.array([])

        centers = []

        # ---- 情况1：K_opt <= 1，直接算一个整体加权重心 ----
        if k_opt <= 1:
            if w.sum() > 0:
                center = np.average(X, axis=0, weights=w)
            else:
                # 没有任何正权重，就用所有管道坐标的整体均值兜底
                center = pipe_coords.mean(axis=0).values
            centers.append(center.tolist())

        # ---- 情况2：K_opt >= 2，按簇聚合再算加权重心 ----
        else:
            # 先按 cluster 分组：cluster_id -> [pipe_id,...]
            cluster_groups = defaultdict(list)
            for pipe in pipes_pos:
                if pipe in pipe_clusters.index:
                    cluster_groups[pipe_clusters.loc[pipe]].append(pipe)
                # 若不在 cluster_df 里，可以选择忽略或给 warning

            # 计算每个簇的加权重心
            cluster_centers = {}
            for cluster_id, pipes_in_cluster in cluster_groups.items():
                pipes_w = weights[pipes_in_cluster]
                coords = pipe_coords.loc[pipes_in_cluster].values
                if pipes_w.sum() > 0:
                    c = np.average(coords, axis=0, weights=pipes_w.values)
                else:
                    c = coords.mean(axis=0)
                cluster_centers[cluster_id] = c.tolist()

            # 根据簇内权重总和，选权重最大的 k_opt 个簇
            if len(cluster_centers) > 0:
                cluster_weights = {
                    c: weights[cluster_groups[c]].sum() for c in cluster_centers.keys()
                }
                # 排序取 top k_opt
                top_clusters = sorted(cluster_weights.items(), key=lambda x: -x[1])[:k_opt]
                centers = [cluster_centers[c_id] for c_id, _ in top_clusters]
            else:
                centers = []

            # 如果簇数 < k_opt，用权重最大的单管道位置补足
            if len(centers) < k_opt and len(w) > 0:
                needed = k_opt - len(centers)
                top_idx = np.argsort(-w)[:needed]
                for idx in top_idx:
                    centers.append(X[idx].tolist())

        # 将重心写入 leak_centers_df
        for i, c in enumerate(centers):
            leak_centers_df.at[i, t] = c

    # === 3) 计算每个时间的泄漏中心到真实泄漏管段的距离 ===
    leak_names = leak_info["linkID"].tolist()
    all_leaks_coords = leak_info.set_index("linkID")[["x", "y"]]

    records = []

    for t in times:
        centers = leak_centers_df.loc[:, t].dropna().tolist()  # list of [x, y]
        active_leaks = get_active_leaks(leak_info, t)          # 当前时间活跃泄漏（外部函数）

        for i, c in enumerate(centers):
            c = np.array(c)
            distance_list = []
            pipe_list = []
            per_pipe_dist = {}

            for lid, row in all_leaks_coords.iterrows():
                pipe_coord = row.values
                if lid in active_leaks.index:
                    d = np.linalg.norm(pipe_coord - c)
                else:
                    d = np.inf
                per_pipe_dist[lid] = d
                if d <= threshold:
                    distance_list.append(d)
                    pipe_list.append(lid)

            record = {
                "time": t,
                "center_id": i + 1,
                "x_center": c[0],
                "y_center": c[1],
                "distance": distance_list,
                "pipe": pipe_list,
            }
            # 每个真实泄漏管段单独一列
            for lid in leak_names:
                record[lid] = per_pipe_dist.get(lid, np.inf)

            records.append(record)

    leak_distance_df = pd.DataFrame(records)
    return leak_distance_df


def defuzzify_leak_probability_cluster(sensor_values: pd.Series,
                                       p: int = 10,
                                       sensors: list = DMA_AB_sensors,
                                       lambda_: float = 0.1,
                                       leak_count: int = 1):
    """
    基于稀疏回归和聚类优化的泄漏概率计算（支持任意 leak_count=k）

    参数：
        sensor_values : pd.Series 当前时刻传感器值
        DMA_AB_sensors: list 当前区域传感器列表
        p : int, top-p 传感器
        lambda_ : float, LASSO 正则系数
        leak_count : int, 假设泄漏数量 k

    返回：
        best_combination : list 最优聚类编号组合
        best_residual : float 最小残差
        result : pd.Series 每条管道概率（非候选管道为0）
    """
    # === 1. 加载管道隶属度模板 ===
    with open(prepared_input("sensor_sort.pickle"), "rb") as f:
        membership = pickle.load(f)  # DataFrame: 行=传感器，列=管道

    # === 2. 对齐传感器集合 ===
    sensor_values = sensor_values.loc[sensors]

    # === 3. 选出 top-p 传感器 ===
    top_p_sensors = list(set(sensor_values.nlargest(min(p, len(sensors))).index) & set(sensors))

    # === 4. 生成每条管道对应的聚类（取最大隶属传感器为聚类） ===
    pipe_clusters = pd.Series(index=membership.columns)
    for pipe in membership.columns:
        pipe_clusters.loc[pipe] = membership[pipe].idxmax()

    membership = membership.loc[sensors]
    # === 5. 聚类到管道映射 ===
    clusters = top_p_sensors
    cluster_map = {c: pipe_clusters[pipe_clusters==c].index.tolist() for c in clusters}

    # === 6. LASSO 残差函数 ===
    def lasso_residual(candidate_pipes):
        if len(candidate_pipes) == 0:
            return np.inf, pd.Series(0.0, index=pipe_clusters.index)
        v = sensor_values.values
        M = membership[candidate_pipes].values
        scaler_v = StandardScaler(with_std=True)
        scaler_M = StandardScaler(with_std=True)
        v_scaled = scaler_v.fit_transform(v.reshape(-1,1)).ravel()
        M_scaled = scaler_M.fit_transform(M)
        model = Lasso(alpha=lambda_, positive=False, max_iter=10000)
        model.fit(M_scaled, v_scaled)
        residual = np.linalg.norm(v_scaled - model.predict(M_scaled))
        w = np.abs(model.coef_)
        if w.sum() > 0:
            w /= w.sum()
        weights = pd.Series(0.0, index=pipe_clusters.index)
        weights.loc[candidate_pipes] = w
        return residual, weights

    # === 7. 遍历 k 个聚类组合 ===
    best_residual = np.inf
    best_combination = None
    best_weights = None

    for combo in itertools.combinations(clusters, leak_count):
        # 合并候选管道
        candidate_pipes = []
        for c in combo:
            candidate_pipes += cluster_map.get(c, [])
        residual, w = lasso_residual(candidate_pipes)
        if residual < best_residual:
            best_residual = residual
            best_combination = list(combo)
            best_weights = w

    # === 8. 返回结果 ===
    if best_weights is None:
        best_weights = pd.Series(0.0, index=pipe_clusters.index)
    return best_combination, [best_residual], best_weights.sort_values(ascending=False)
