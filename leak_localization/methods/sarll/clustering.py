
import pickle
import wntr
from wdn_ld.leak_detection.methods.localization_evaluation.geometry import get_coordinate
from wdn_ld.leak_detection.methods.paths import NETWORKS, prepared_input, prepared_output
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from scipy.spatial.distance import squareform, cdist
from scipy.cluster.hierarchy import linkage, fcluster
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import eigsh
from sklearn.metrics.pairwise import cosine_similarity

class PipeClusterer:
    """
    管道敏感度聚类类：
      - 先用敏感度矩阵 + 坐标构造相似度 S
      - 支持三种聚类方法：SCHC / spectral / hard
      - 聚类后计算：
          * 簇内敏感度一致性指标（intra_dist 等）
          * 簇间敏感度差异指标（中心间距离、簇间平均距离）
          * 簇内最大距离指标
          * 加权误差（距离超过阈值才有惩罚项）

    主要接口：
      cluster(method=..., ...)         → 进行聚类并生成 pipe_cluster_df, cluster_sens_df
      evaluate(thr_intra, thr_inter)   → 计算各类指标和加权误差

    重要属性：
      self.pipe_cluster_df : index=pipe_id, column ["cluster"]
      self.cluster_sens_df : index=cluster_id, columns=传感器
      self.metrics         : 各种评估指标字典
    """

    def __init__(self,
                 sensor_sort: pd.DataFrame,
                 pipe_coords: pd.DataFrame,
                 d_thr: float = 300.0,
                 beta: float = 0.5):
        """
        参数
        ----
        sensor_sort : DataFrame, index=传感器, columns=管段
        pipe_coords : DataFrame, index=管段, columns=[x,y] 或 [x,y,z]
        d_thr       : 空间邻接阈值
        beta        : 几何权重在融合中的指数
        """
        self.sensor_sort_raw = sensor_sort
        self.pipe_coords_raw = pipe_coords
        self.d_thr = d_thr
        self.beta = beta

        # === 先构造相似度矩阵 S 等 ===
        (self.pipe_ids,
         self.S,
         self.d_geo,
         self.d_sens,
         self.mask,
         self.X_sens) = self._build_similarity_from_sens_and_coords(
            sensor_sort, pipe_coords, d_thr=d_thr, beta=beta
        )

        self.pipe_cluster_df = None
        self.cluster_sens_df = None
        self.labels = None
        self.metrics = {}

    # =======================
    # 0. 构造相似度矩阵
    # =======================
    @staticmethod
    def _build_similarity_from_sens_and_coords(sensor_sort, pipe_coords,
                                               d_thr=300.0, beta=0.8):
        # 对齐索引
        pipe_ids = sensor_sort.columns.intersection(pipe_coords.index)
        sensor_sort = sensor_sort.loc[:, pipe_ids]
        pipe_coords = pipe_coords.loc[pipe_ids]

        # 转 numpy
        X_sens = sensor_sort.astype(float).to_numpy().T   # (P, M)
        coords = pipe_coords.astype(float).to_numpy()     # (P, dim)
        P, M = X_sens.shape

        print(f"[INFO] pipes={P}, sensors={M}")
        print(f"[INFO] coords shape={coords.shape}")

        # 1) 敏感度相似度
        G_sens = X_sens @ X_sens.T
        sq_norm_s = np.diag(G_sens)
        d2_sens = sq_norm_s[:, None] + sq_norm_s[None, :] - 2.0 * G_sens
        d2_sens = np.maximum(d2_sens, 0.0)
        d_sens = np.sqrt(d2_sens)

        # sigma_s = np.median(d_sens[d_sens > 0])
        # if sigma_s <= 0:
        #     raise ValueError("sigma_s <= 0，说明敏感度特征几乎完全相同，检查数据。")
        # S_sens = np.exp(- d2_sens / (2 * sigma_s ** 2))
        # np.fill_diagonal(S_sens, 0.0)
        # 余弦相似度
        S_sens = cosine_similarity(X_sens)
        print("[INFO] S_sens constructed.")

        # 2) 几何距离权重
        G_geo = coords @ coords.T
        sq_norm_g = np.diag(G_geo)
        d2_geo = sq_norm_g[:, None] + sq_norm_g[None, :] - 2.0 * G_geo
        d2_geo = np.maximum(d2_geo, 0.0)
        d_geo = np.sqrt(d2_geo)

        mask = (d_geo <= d_thr) & (d_geo > 0)
        sigma_d = np.median(d_geo[d_geo > 0])
        if sigma_d <= 0:
            raise ValueError("sigma_d <= 0，说明管段坐标有问题。")

        W_geo = np.exp(- d2_geo / (2 * sigma_d ** 2))
        np.fill_diagonal(W_geo, 0.0)
        print("[INFO] W_geo constructed.")

        # 3) 融合 S
        S = S_sens * (W_geo ** beta)
        np.fill_diagonal(S, 0.0)
        print("[INFO] Final similarity S constructed.")
        print("     S shape:", S.shape,
              "nnz (abs>1e-6):", np.count_nonzero(np.abs(S) > 1e-6))

        return pipe_ids, S, d_geo, d_sens, mask, X_sens

    # =======================
    # 1. 谱聚类辅助
    # =======================
    @staticmethod
    def _build_laplacian_from_S(S, normalized=True):
        S = np.asarray(S, dtype=float)
        S = 0.5 * (S + S.T)
        d = S.sum(axis=1)
        D = np.diag(d)
        L = D - S
        if not normalized:
            return L, S, d

        d_safe = d.copy()
        d_safe[d_safe <= 0] = 1e-8
        D_sqrt_inv = np.diag(1.0 / np.sqrt(d_safe))
        L_sym = np.eye(S.shape[0]) - D_sqrt_inv @ S @ D_sqrt_inv
        return L_sym, S, d

    @staticmethod
    def _spectral_clustering_once(L_used, n_clusters, random_state=0):
        P = L_used.shape[0]
        k = n_clusters
        try:
            vals, vecs = eigsh(L_used, k=k, which='SM')
        except Exception:
            vals_all, vecs_all = np.linalg.eigh(L_used)
            idx = np.argsort(vals_all)[:k]
            vecs = vecs_all[:, idx]

        U = vecs
        U_norm = U / (np.linalg.norm(U, axis=1, keepdims=True) + 1e-8)
        km = KMeans(n_clusters=n_clusters, n_init=20, random_state=random_state)
        labels = km.fit_predict(U_norm)
        return labels

    # =======================
    # 2. SCHC 辅助
    # =======================
    @staticmethod
    def _schc_from_S_blocked(S, mask=None, s_thr=None, K=None, method="complete"):
        S = np.asarray(S, float)
        P = S.shape[0]
        assert S.shape[0] == S.shape[1], "S 必须是方阵"

        S_min, S_max = S.min(), S.max()
        if S_max > S_min:
            S_norm = (S - S_min) / (S_max - S_min)
        else:
            return np.zeros(P, dtype=int)

        np.fill_diagonal(S_norm, 1.0)
        D_all = 1.0 - S_norm
        np.fill_diagonal(D_all, 0.0)

        # 找连通块
        if mask is None:
            comp_labels = np.zeros(P, dtype=int)
            n_comp = 1
        else:
            mask = np.asarray(mask, bool)
            assert mask.shape == (P, P)
            adj = mask.astype(int)
            graph = csr_matrix(adj)
            n_comp, comp_labels = connected_components(graph, directed=False)

        labels = np.zeros(P, dtype=int)
        global_cluster_id = 0

        for comp_id in range(n_comp):
            idx = np.where(comp_labels == comp_id)[0]
            if len(idx) == 0:
                continue
            if len(idx) == 1:
                labels[idx[0]] = global_cluster_id
                global_cluster_id += 1
                continue

            D = D_all[np.ix_(idx, idx)]
            dist_vec = squareform(D, checks=False)
            Z = linkage(dist_vec, method=method)

            if s_thr is not None:
                distance_cut = 1.0 - s_thr
                sub_labels = fcluster(Z, t=distance_cut, criterion='distance')
            elif K is not None:
                K_sub = min(K, len(idx))
                sub_labels = fcluster(Z, t=K_sub, criterion='maxclust')
            else:
                raise ValueError("必须指定 s_thr 或 K 中之一")

            for u in np.unique(sub_labels):
                sub_idx = idx[sub_labels == u]
                labels[sub_idx] = global_cluster_id
                global_cluster_id += 1

        return labels

    # =======================
    # 3. 聚类主函数
    # =======================
    def cluster(self,
                method: str = "SCHC",
                K: int = 30,
                s_thr: float = None,
                random_state: int = 0):
        """
        对管道进行聚类，并计算簇代表敏感度向量。

        参数
        ----
        method       : 'SCHC' / 'spectral' / 'hard' / 'speri'
        K            : 谱聚类指定簇数（spectral 用），SCHC 时为最大簇数上限
        s_thr        : SCHC 内相似度阈值（决定树剪切），不为 None 时优先
        random_state : 谱聚类中 KMeans 的随机种子

        返回
        ----
        pipe_cluster_df : DataFrame, index=管段ID, col=["cluster"]
        cluster_sens_df : DataFrame, index=cluster_id, columns=传感器ID
        """
        method = method.lower()

        S = self.S
        mask = self.mask
        pipe_ids = self.pipe_ids
        X_sens = self.X_sens   # (P,M)
        sensor_ids = self.sensor_sort_raw.index
        if method == "kmeans":
            km = KMeans(
                n_clusters=K,
                n_init=20,
                max_iter=300,
                random_state=random_state,
            )
            labels = km.fit_predict(X_sens)
            centers = km.cluster_centers_  # (K, M)

            print(f"[INFO] Sensitivity KMeans clustering done, "
                  f"K={K}, inertia={km.inertia_:.4f}")
        elif method == "spectral":
            L_used, S_used, d = self._build_laplacian_from_S(S, normalized=True)
            labels = self._spectral_clustering_once(L_used, K, random_state=random_state)
            print(f"[INFO] Spectral clustering done, K={len(np.unique(labels))}")
        elif method == "schc":
            if s_thr is None:
                labels = self._schc_from_S_blocked(S, mask=mask, K=K)
            else:
                S2 = S.copy()
                S2[~mask] = 0
                labels = self._schc_from_S_blocked(S2, mask=mask, s_thr=s_thr)
            print(f"[INFO] SCHC clustering done, K={len(np.unique(labels))}")
        elif method == "hard":
            # 简单硬聚类：按敏感度最大传感器分组
            labels = self.sensor_sort_raw.idxmax(axis=0).loc[pipe_ids].values
            print(f"[INFO] Hard clustering done, K={len(np.unique(labels))}")
        else:
            raise ValueError(f"未知聚类方法: {method}")

        self.labels = labels

        # 生成 pipe_cluster_df
        pipe_cluster_df = pd.DataFrame({
            "pipe_id": pipe_ids,
            "cluster": labels
        })
        pipe_cluster_df = pipe_cluster_df.set_index("pipe_id")


        # 计算簇代表敏感度（簇内均值）
        uniq_clusters = np.unique(labels)
        K_eff = len(uniq_clusters)
        cluster_sens = np.zeros((K_eff, X_sens.shape[1]), dtype=float)

        for i, c in enumerate(uniq_clusters):
            idx = np.where(labels == c)[0]
            if len(idx) == 0:
                continue
            cluster_sens[i, :] = X_sens[idx, :].mean(axis=0)

        cluster_sens_df = pd.DataFrame(cluster_sens,
                                       index=uniq_clusters,
                                       columns=sensor_ids)
        cluster_sens_df.index.name = "cluster"

        print("[INFO] Cluster-level sensitivity vectors computed.")

        self.pipe_cluster_df = pipe_cluster_df
        self.cluster_sens_df = cluster_sens_df

        # --- Prepare link labels ---
        pipe_labels = {pipe_ids[i]: labels[i]
                       for i in range(len(labels))}

        # --- Generate cluster colors ---
        import matplotlib.cm as cm
        import matplotlib.colors as mcolors
        from matplotlib.colors import ListedColormap

        unique_clusters = np.unique(labels)
        K = len(unique_clusters)

        cmap = cm.get_cmap('tab20', K)
        cluster_colors = {cl: mcolors.to_hex(cmap(i))
                          for i, cl in enumerate(unique_clusters)}

        ordered_colors = [cluster_colors[cl] for cl in unique_clusters]
        link_cmap = ListedColormap(ordered_colors)

        # # --- Plot network ---
        # fig, ax = plt.subplots(figsize=(14, 10), dpi=150)
        #
        # wntr.graphics.plot_network(
        #     wn=wn,
        #     link_attribute=pipe_labels,
        #     link_cmap=link_cmap,
        #     link_width=3,
        #     node_size=10,
        #     node_alpha=0.6,
        #     add_colorbar=False,
        #     ax=ax,
        #     show_plot=False
        # )
        #
        # # --- Add legend ---
        # import matplotlib.patches as mpatches
        #
        # legend_elements = [
        #     mpatches.Patch(facecolor=cluster_colors[cl], edgecolor="k",
        #                    label=f"Cluster {cl}")
        #     for cl in unique_clusters
        # ]
        #
        # ax.legend(handles=legend_elements,
        #           title="Pipe Clusters",
        #           loc="upper right",
        #           fontsize=10,
        #           frameon=True,
        #           edgecolor="black")
        #
        # plt.tight_layout()
        # plt.show()


        return pipe_cluster_df, cluster_sens_df

    # =======================
    # 4. 评估指标 + 加权误差
    # =======================
    def evaluate(self,
                 d_thr: float = 400,
                 w_intra: float = 1.0,
                 w_inter: float = 1.0):
        """
        聚类完成后调用，计算：
          - 簇内敏感度一致性指标：
              * 每条管道到所属簇中心的距离 intra_dist（敏感度空间）
              * 按簇统计 mean/max/min 簇内距离
              * 簇内最大“直径距离”（几何坐标空间中任意两管道的最大距离）
          - 簇间敏感度差异指标：
              * 簇中心之间的欧氏距离矩阵 D_center（敏感度空间）
              * 管道级簇间平均敏感度距离 D_inter_mean
          - 管道→最近簇中心的一致性比例
          - 加权误差（只有“超阈值”的部分才惩罚）：
              * 簇内惩罚：intra_error  = mean( max(0, intra_dist - thr_intra) )
              * 簇间惩罚：inter_error  = mean( max(0, D_center_ij - thr_inter) ), i≠j
              * weighted_error = w_intra * intra_error + w_inter * inter_error
        """
        if self.pipe_cluster_df is None or self.cluster_sens_df is None:
            raise RuntimeError("请先调用 cluster() 再 evaluate()。")

        pipe_ids_ordered = self.pipe_cluster_df.index
        pipe_clusters = self.pipe_cluster_df["cluster"].to_numpy()

        # === 0) 构造敏感度矩阵 & 坐标矩阵（按 pipe_cluster_df 顺序对齐） ===
        X_pipe = self.sensor_sort_raw[pipe_ids_ordered].to_numpy().T  # (P, M) 敏感度
        coords_ord = self.pipe_coords_raw.loc[pipe_ids_ordered].to_numpy()  # (P, dim) 坐标

        # 簇中心（敏感度空间）
        cluster_ids_all = self.cluster_sens_df.index.to_numpy()
        cluster_centers_all = self.cluster_sens_df.to_numpy()         # (K, M)

        # === 1) 每条管道到自己簇中心距离（敏感度空间） ===
        cluster_centers_for_pipes = self.cluster_sens_df.loc[pipe_clusters].to_numpy()
        intra_dist = np.linalg.norm(X_pipe - cluster_centers_for_pipes, axis=1)  # (P,)

        intra_stats_global = {
            "mean": float(np.mean(intra_dist)),
            "median": float(np.median(intra_dist)),
            "max": float(np.max(intra_dist)),
            "min": float(np.min(intra_dist)),
        }

        # === 1.1 按簇统计 + 几何直径（坐标空间） ===
        uniq_clusters = np.unique(pipe_clusters)
        records = []
        diameter_records = []
        for c in uniq_clusters:
            idx = np.where(pipe_clusters == c)[0]
            d_c = intra_dist[idx]

            # --- 几何直径：簇内任意两管道坐标距离的最大值 ---
            coords_c = coords_ord[idx]            # (n_c, dim)
            if len(idx) > 1:
                pairwise_geo = cdist(coords_c, coords_c, metric="euclidean")
                diam_c = float(pairwise_geo.mean())
            else:
                diam_c = 0.0

            records.append({
                "cluster": c,
                "n_pipes": int(len(idx)),
                "mean_dist": float(d_c.mean()),
                "max_dist": float(d_c.max()),
                "min_dist": float(d_c.min())
            })
            diameter_records.append({
                "cluster": c,
                "n_pipes": int(len(idx)),
                "geo_diameter": diam_c      # 几何坐标直径
            })

        cluster_intra_dist_df = pd.DataFrame(records).set_index("cluster")
        cluster_diameter_df = pd.DataFrame(diameter_records).set_index("cluster")
        global_max_diameter = float(cluster_diameter_df["geo_diameter"].max())

        # 一个简单的“簇内敏感度一致性指数”：距离越小越好
        intra_consistency_index = 1.0 / (1.0 + intra_stats_global["mean"])

        # 一个简单的“簇内敏感度一致性指数”：直径越小越好
        intra_diameter_index = min(0.0, 1 - global_max_diameter / d_thr)

        # === 2) 最近簇中心一致性（敏感度空间） ===
        D_pipe_to_center = cdist(X_pipe, cluster_centers_all, metric="euclidean")
        nearest_center_idx = np.argmin(D_pipe_to_center, axis=1)
        nearest_center_label = cluster_ids_all[nearest_center_idx]

        # 当前管段所属簇 == 最近簇中心 → 视为“分类成功”
        is_consistent = (nearest_center_label == pipe_clusters)

        # 全局成功数量 & 成功率
        success_count_global = int(is_consistent.sum())     # ✅ 分类成功的管道数
        total_pipes = len(pipe_clusters)
        consistency_rate = float(success_count_global / total_pipes)

        # 按簇统计成功数量 & 成功率
        per_cluster_records = []
        for c in uniq_clusters:
            idx_c = np.where(pipe_clusters == c)[0]
            n_c = len(idx_c)
            if n_c == 0:
                continue
            success_c = int(is_consistent[idx_c].sum())
            per_cluster_records.append({
                "cluster": c,
                "n_pipes": n_c,
                "success_count": success_c,
                "success_rate": success_c / n_c,
            })
        cluster_consistency_df = pd.DataFrame(per_cluster_records).set_index("cluster")

        # === 3) 簇中心之间的敏感度差异 ===
        D_center = cdist(cluster_centers_all, cluster_centers_all, metric="euclidean")
        D_center_df = pd.DataFrame(D_center,
                                   index=cluster_ids_all,
                                   columns=cluster_ids_all)

        if D_center.shape[0] > 1:
            mask_offdiag_full = ~np.eye(D_center.shape[0], dtype=bool)
            D_off_full = D_center[mask_offdiag_full]
            inter_difference_index = float(D_off_full.mean())
        else:
            inter_difference_index = 0.0

        # === 4) 簇间管道级敏感度平均距离 ===
        K_eff = len(uniq_clusters)
        D_inter_mean = np.zeros((K_eff, K_eff))
        for i, ci in enumerate(uniq_clusters):
            idx_i = np.where(pipe_clusters == ci)[0]
            Xi = X_pipe[idx_i]
            for j, cj in enumerate(uniq_clusters):
                idx_j = np.where(pipe_clusters == cj)[0]
                Xj = X_pipe[idx_j]
                D_inter_mean[i, j] = cdist(Xi, Xj, metric="euclidean").mean()
        D_inter_mean_df = pd.DataFrame(D_inter_mean,
                                       index=uniq_clusters,
                                       columns=uniq_clusters)

        # === 5) 加权误差：只对“超阈值”的距离惩罚 ===
        # 5.1 簇内（敏感度）误差
        score = intra_consistency_index + intra_diameter_index + inter_difference_index

        self.metrics = {
            # --- 簇内敏感度一致性相关 ---
            "intra_dist": intra_dist,
            "intra_stats_global": intra_stats_global,
            "cluster_intra_dist_df": cluster_intra_dist_df,
            "intra_consistency_index": intra_consistency_index,

            # --- 几何直径相关 ---
            "cluster_diameter_df": cluster_diameter_df,    # 每簇几何直径
            "global_max_diameter": global_max_diameter,    # 全局最大直径
            "intra_diameter_index": intra_diameter_index,

            # --- 簇间敏感度差异相关 ---
            "D_center": D_center_df,
            "D_inter_mean": D_inter_mean_df,
            "inter_difference_index": inter_difference_index,

            # --- 硬划分一致性 ---
            "consistency_rate": consistency_rate,

            # --- 阈值 & 误差 ---
            "d_thr": d_thr,
            "w_intra": w_intra,
            "w_inter": w_inter,
            "score": score,
        }

        print("\n[INFO] 评估结果：")
        print("  簇内敏感度距离统计:", intra_stats_global)
        print("  全局最大几何直径 global_max_diameter =", global_max_diameter)
        print("  簇内敏感度一致性指数 intra_consistency_index =", intra_consistency_index)
        print("  簇间敏感度差异指数 inter_difference_index =", inter_difference_index)
        print("  全局成功数量 success_count_global =", success_count_global)
        print("  全局成功率 consistency_rate =", consistency_rate)
        print("  按簇统计成功数量 & 成功率：")
        print("  簇内距离指数 intra_diameter_index =", intra_diameter_index)
        print("  score =", score)

        return self.metrics

if __name__ == "__main__":

    # from cluser import PipeClusterer
    wn = wntr.network.WaterNetworkModel(f"{NETWORKS}/L-TOWN_v2_Model.inp")
    pipe_coords = get_coordinate(wn)

    with open(prepared_input("Sensitivity_Matrix.pickle"), "rb") as f:
        sensor_sort = pickle.load(f)

    best_score = float("-inf")
    best_k = None
    best_pipe_cluster_df = None
    best_cluster_sens_df = None

    for k in np.arange(30, 35):
        # 1. 初始化聚类器（自动构造 S）
        clusterer = PipeClusterer(
            sensor_sort=sensor_sort,
            pipe_coords=pipe_coords,
            d_thr=600.0,
            beta=0.1,
        )

        # 2. 选择方法聚类：SCHC / spectral / hard / speri
        pipe_cluster_df, cluster_sens_df = clusterer.cluster(
            method="spectral",
            s_thr=None,  # 或设 None + K=30 自行剪树
            K=k,
            random_state=0,
        )

        # 3. 评估：给定阈值 & 权重计算惩罚项
        metrics = clusterer.evaluate(
            d_thr=600,
            w_intra=1.0,
            w_inter=1.0,
        )
        score = round(metrics["score"], 4)
        if score > best_score:
            best_score = score
            best_k = k
            best_pipe_cluster_df = pipe_cluster_df
            best_cluster_sens_df = cluster_sens_df
        print(f"K={k}: score = {score}")

    print(f"Best K={best_k}: score = {best_score}")
    best_pipe_cluster_df.to_csv(prepared_output("pipe_clusters.csv"), index=True)
    best_cluster_sens_df.to_csv(prepared_output("cluster_sensitivity_vectors.csv"), index=True)

# import numpy as np
# import pandas as pd
# from scipy.spatial.distance import cdist
# import matplotlib.pyplot as plt
#
#
# class PipeClusterer:
#     """
#     基于“敏感度矩阵 + 余弦相似度”的管段聚类器（球面 K-Means，满足 n-cluster 自一致）。
#
#     设计目标：为稀疏回归提供一个“簇级字典”：
#       - 簇内敏感度向量几乎共线（误差小） → 同簇管段可用一个原子近似
#       - 簇间簇中心方向明显不同（互相干性低） → 稀疏回归更容易选对簇
#
#     特征：
#       - 聚类在归一化敏感度空间进行，度量为余弦相似度
#       - 所有敏感度向量和“聚类中心”均为单位向量（仅用于几何/角度评估）
#       - 分配规则：分配给余弦相似度最大的簇（最近中心，自一致）
#
#     注意：
#       - 用于“稀疏回归”的簇敏感度向量，不能仅用单位向量中心，
#         否则会丢失幅值信息，单泄漏验证会很差。
#       - 本实现额外构造了一个 raw 版本的簇向量：簇内原始敏感度列的均值。
#     """
#
#     def __init__(self,
#                  sensor_sort: pd.DataFrame,
#                  pipe_coords: pd.DataFrame,
#                  remove_first_pc: bool = True,
#         geo_thr: float = 400.0):
#         """
#         参数
#         ----
#         sensor_sort : DataFrame
#             行：传感器ID；列：管段ID；值：敏感度或相关特征
#         pipe_coords : DataFrame
#             行：管段ID；列：[x, y] 或 [x, y, z] 坐标，用于几何评估（可选）
#         geo_thr : float
#             几何直径参考长度，仅用于几何紧凑性的粗评估（不参与 score）
#         """
#         # 1) 对齐管段 ID：只保留两边都存在的管段
#         common_pipes = sensor_sort.columns.intersection(pipe_coords.index)
#         if len(common_pipes) == 0:
#             raise ValueError("sensor_sort.columns 与 pipe_coords.index 没有公共管段 ID！")
#
#         self.sensor_sort_raw = sensor_sort.loc[:, common_pipes].copy()
#         self.pipe_coords_raw = pipe_coords.loc[common_pipes].copy()
#         self.pipe_ids = common_pipes.to_list()
#         self.geo_thr = geo_thr
#
#         # 2) 构造敏感度特征矩阵 X_sens: (P, M)
#         #    P = 管段数，M = 传感器数
#         X_sens = self.sensor_sort_raw.astype(float).to_numpy().T  # (P, M)
#
#         # 3) L2 归一化到单位球（用于余弦相似度）
#         norms = np.linalg.norm(X_sens, axis=1, keepdims=True)
#         norms[norms == 0.0] = 1.0
#         X_norm = X_sens / norms
#
#         # === 关键：是否去掉全局主方向 ===
#         if remove_first_pc:
#             # PCA 的第一主成分（在管段空间上）
#             # 注意：这里直接用 SVD 求出第一主成分向量 u
#             U, S, Vt = np.linalg.svd(X_norm, full_matrices=False)
#             u = U[:, 0:1]  # (P,1)，第一个主方向（在“管段索引”空间）
#
#             # 去掉在 u 上的投影：X_deproj = X_norm - (u u^T) X_norm
#             proj = u @ (u.T @ X_norm)  # (P,M)
#             X_for_cluster = X_norm - proj
#         else:
#             X_for_cluster = X_norm
#
#         # 再归一化一次，避免数值问题
#         norms2 = np.linalg.norm(X_for_cluster, axis=1, keepdims=True)
#         norms2[norms2 == 0.0] = 1.0
#         X_for_cluster = X_for_cluster / norms2
#
#         self.X_sens = X_sens  # 原始敏感度
#         self.X_norm = X_norm  # 原始单位化（用于诊断）
#         self.X_cluster = X_for_cluster  # 实际用于聚类的特征
#         self.coords = self.pipe_coords_raw.astype(float).to_numpy()
#
#         # 聚类结果占位
#         self.pipe_cluster_df: pd.DataFrame | None = None
#         self.cluster_sens_cos_df: pd.DataFrame | None = None   # 单位向量簇中心（cos 用）
#         self.cluster_sens_raw_df: pd.DataFrame | None = None   # 原始敏感度均值（回归用）
#         self.labels: np.ndarray | None = None
#         self.metrics: dict = {}
#
#     # =======================
#     # 1. 球面 K-Means（余弦相似度）
#     # =======================
#     def cluster(self,
#                 n_clusters: int,
#                 random_state: int = 0,
#                 max_iter: int = 100,
#                 tol: float = 1e-4):
#         """
#         在“归一化敏感度空间”上进行球面 K-Means 聚类：
#           - 度量：余弦相似度
#           - 簇中心与样本均为单位向量
#           - 分配规则：分配给余弦相似度最大的簇（n-cluster 自一致）
#
#         同时构造两类簇向量：
#           1) cluster_sens_cos_df : 单位向量簇中心（用于角度/互相干性评估）
#           2) cluster_sens_raw_df : 簇内原始敏感度列的均值（用于稀疏回归字典）
#
#         参数
#         ----
#         n_clusters : int
#             期望簇数 K
#         random_state : int
#             随机种子
#         max_iter : int
#             最大迭代次数
#         tol : float
#             收敛阈值（中心变化小于该值则停止）
#
#         返回
#         ----
#         pipe_cluster_df : DataFrame
#             index = 管段ID, column = ["cluster"]（簇标签，从 0 到 K-1）
#         cluster_sens_cos_df : DataFrame
#             单位向量簇中心（列为传感器）
#         cluster_sens_raw_df : DataFrame
#             原始敏感度均值簇中心（列为传感器），建议在稀疏回归中使用
#         """
#         rng = np.random.default_rng(seed=random_state)
#
#         X = self.X_cluster
#         P, M = X.shape
#         sensor_ids = self.sensor_sort_raw.index
#
#         if n_clusters <= 0 or n_clusters > P:
#             raise ValueError("n_clusters 必须在 1..管段数 范围内。")
#
#         # === 1) 初始化簇中心：随机选 K 个样本（已经是单位向量）
#         init_indices = rng.choice(P, size=n_clusters, replace=False)
#         centers = X[init_indices].copy()    # (K, M)，单位向量
#
#         labels = np.zeros(P, dtype=int)
#         for it in range(max_iter):
#             # --- E 步：按“最大余弦相似度”分配簇 ---
#             sim_matrix = X @ centers.T      # (P, K)，因为都是单位向量 → cos
#             new_labels = np.argmax(sim_matrix, axis=1)
#
#             # 若标签完全不变，提前收敛
#             if it > 0 and np.array_equal(new_labels, labels):
#                 print(f"[INFO] spherical K-Means 收敛于第 {it} 次迭代（标签未变化）。")
#                 labels = new_labels
#                 break
#
#             labels = new_labels
#
#             # --- M 步：更新簇中心（簇内样本均值后再归一化） ---
#             new_centers = np.zeros_like(centers)
#             for k in range(n_clusters):
#                 idx_k = np.where(labels == k)[0]
#                 if len(idx_k) == 0:
#                     # 防止空簇：用一个随机样本重新初始化
#                     rand_idx = rng.integers(0, P)
#                     new_centers[k] = X[rand_idx]
#                 else:
#                     mean_vec = X[idx_k].mean(axis=0)
#                     norm = np.linalg.norm(mean_vec)
#                     if norm == 0.0:
#                         # 若均值恰好为 0 向量，用随机样本代替
#                         rand_idx = rng.integers(0, P)
#                         new_centers[k] = X[rand_idx]
#                     else:
#                         new_centers[k] = mean_vec / norm  # 单位化
#
#             # 检查中心是否收敛
#             center_shift = np.linalg.norm(new_centers - centers)
#             centers = new_centers
#
#             print(f"[INFO] iter={it}, center_shift={center_shift:.6f}")
#             if center_shift < tol:
#                 print(f"[INFO] spherical K-Means 收敛于第 {it} 次迭代（中心变化 {center_shift:.6g} < tol）。")
#                 break
#
#         # === 2) 构造输出结果（簇标签） ===
#         pipe_cluster_df = pd.DataFrame({
#             "pipe_id": self.pipe_ids,
#             "cluster": labels.astype(int),
#         }).set_index("pipe_id")
#
#         # === 3) 单位向量簇中心（cos 用） ===
#         cluster_ids = np.arange(n_clusters, dtype=int)
#         cluster_sens_cos_df = pd.DataFrame(
#             centers,
#             index=cluster_ids,
#             columns=sensor_ids
#         )
#         cluster_sens_cos_df.index.name = "cluster"
#
#         # === 4) 原始敏感度均值簇中心（回归字典用） ===
#         X_raw = self.X_sens  # (P, M)
#         cluster_sens_raw = np.zeros((n_clusters, M), dtype=float)
#         for k in range(n_clusters):
#             idx_k = np.where(labels == k)[0]
#             if len(idx_k) == 0:
#                 # 无样本簇，用 0 向量占位
#                 cluster_sens_raw[k, :] = 0.0
#             else:
#                 cluster_sens_raw[k, :] = X_raw[idx_k].mean(axis=0)
#
#         cluster_sens_raw_df = pd.DataFrame(
#             cluster_sens_raw,
#             index=cluster_ids,
#             columns=sensor_ids
#         )
#         cluster_sens_raw_df.index.name = "cluster"
#
#         self.labels = labels
#         self.pipe_cluster_df = pipe_cluster_df
#         self.cluster_sens_cos_df = cluster_sens_cos_df
#         self.cluster_sens_raw_df = cluster_sens_raw_df
#
#         print("[INFO] spherical K-Means clustering finished.")
#         return pipe_cluster_df, cluster_sens_cos_df, cluster_sens_raw_df
#
#     # =======================
#     # 2. 聚类效果评估（为稀疏回归设计字典）
#     # =======================
#     def evaluate(self,
#                  d_thr: float =300,
#                  w_intra: float = 1.0,
#                  w_inter: float = 1.0,
#                  angle_unit: str = "deg"):
#         """
#         聚类完成后调用，基于当前簇划分计算“对稀疏回归友好”的字典指标。
#
#         只用“归一化簇中心”（cluster_sens_cos_df）来算角度和互相干性，
#         不直接跟 raw 版本混用，避免尺度混乱。
#
#         返回的指标主要包括：
#           - 簇内 1 - cos 统计和每簇 max / mean 夹角
#           - 簇间最大互相干性 mu
#           - 几何直径（不参与 score，仅参考）
#           - 综合 score
#         """
#         if self.pipe_cluster_df is None or self.cluster_sens_cos_df is None:
#             raise RuntimeError("请先调用 cluster() 再 evaluate()。")
#
#         if d_thr is None:
#             d_thr = self.geo_thr
#
#         pipe_ids_ordered = self.pipe_cluster_df.index.to_list()
#         pipe_clusters = self.pipe_cluster_df["cluster"].to_numpy()  # (P,)
#
#         # === 0) 构造（归一化后的）敏感度矩阵 & 坐标矩阵，按当前顺序对齐 ===
#         X_pipe = self.sensor_sort_raw[pipe_ids_ordered].to_numpy().T  # (P, M)
#         norms = np.linalg.norm(X_pipe, axis=1, keepdims=True)
#         norms[norms == 0.0] = 1.0
#         X_pipe_norm = X_pipe / norms                                  # 单位向量 (P, M)
#
#         coords_ord = self.pipe_coords_raw.loc[pipe_ids_ordered].to_numpy()  # (P, dim)
#
#         # 簇中心（单位向量）
#         cluster_ids_all = self.cluster_sens_cos_df.index.to_numpy()
#         cluster_centers_all = self.cluster_sens_cos_df.to_numpy()        # (K, M)
#         center_norms = np.linalg.norm(cluster_centers_all, axis=1, keepdims=True)
#         center_norms[center_norms == 0.0] = 1.0
#         cluster_centers_all = cluster_centers_all / center_norms
#
#         # === 1) 簇内共线性：1 - cos 和角度 ===
#         centers_for_pipes = cluster_centers_all[pipe_clusters]        # (P, M)
#         cos_self = np.sum(X_pipe_norm * centers_for_pipes, axis=1)    # cos(x_i, center_{cluster(i)})
#         cos_self = np.clip(cos_self, -1.0, 1.0)
#         intra_dist = 1.0 - cos_self                                   # 1 - cos ∈ [0, 2]
#
#         intra_stats_global = {
#             "mean": float(np.mean(intra_dist)),
#             "median": float(np.median(intra_dist)),
#             "max": float(np.max(intra_dist)),
#             "min": float(np.min(intra_dist)),
#         }
#
#         # 簇内角度（单位：度或弧度）
#         angles_all = np.arccos(cos_self)  # 弧度
#         if angle_unit.lower() == "deg":
#             angle_factor = 180.0 / np.pi
#         else:
#             angle_factor = 1.0
#         angles_all_disp = angles_all * angle_factor
#
#         # 按簇统计最大/平均角度
#         uniq_clusters = np.unique(pipe_clusters)
#         angle_records = []
#         for c in uniq_clusters:
#             idx = np.where(pipe_clusters == c)[0]
#             angles_c = angles_all_disp[idx]
#             angle_records.append({
#                 "cluster": int(c),
#                 "n_pipes": int(len(idx)),
#                 "max_angle": float(angles_c.max()),
#                 "mean_angle": float(angles_c.mean()),
#             })
#         max_angle_per_cluster_df = pd.DataFrame(angle_records).set_index("cluster")
#
#         # 簇内一致性质量指标（越大越好）
#         intra_quality = 1.0 / (1.0 + intra_stats_global["mean"])
#
#         # === 2) 几何紧凑性（仅参考，不参与 score） ===
#         geo_records = []
#         for c in uniq_clusters:
#             idx = np.where(pipe_clusters == c)[0]
#             coords_c = coords_ord[idx]  # (n_c, dim)
#             if len(idx) > 1:
#                 pairwise_geo = cdist(coords_c, coords_c, metric="euclidean")
#                 diam_c = float(pairwise_geo.mean())
#             else:
#                 diam_c = 0.0
#             geo_records.append({
#                 "cluster": int(c),
#                 "n_pipes": int(len(idx)),
#                 "geo_diameter": diam_c,
#             })
#         cluster_geo_diameter_df = pd.DataFrame(geo_records).set_index("cluster")
#         global_max_geo_diameter = float(cluster_geo_diameter_df["geo_diameter"].max())
#
#         # === 3) 簇间互相干性：中心之间的余弦相似度 ===
#         cos_center = cluster_centers_all @ cluster_centers_all.T      # (K, K)
#         cos_center = np.clip(cos_center, -1.0, 1.0)
#         cos_center_df = pd.DataFrame(
#             cos_center,
#             index=cluster_ids_all,
#             columns=cluster_ids_all
#         )
#
#         if cos_center.shape[0] > 1:
#             mask_offdiag = ~np.eye(cos_center.shape[0], dtype=bool)
#             off_diag_vals = cos_center[mask_offdiag]
#             mu = float(np.max(np.abs(off_diag_vals)))  # 最大互相干性
#         else:
#             mu = 0.0
#
#         # 簇间互相干性的质量指标（越大越好）
#         inter_quality = 1.0 - mu
#
#         # === 4) 最近中心一致性（sanity check，用余弦） ===
#         sim_all = X_pipe_norm @ cluster_centers_all.T                 # (P, K)
#         nearest_center_idx = np.argmax(sim_all, axis=1)               # (P,)
#         nearest_center_label = cluster_ids_all[nearest_center_idx]
#         is_consistent = (nearest_center_label == pipe_clusters)
#         success_count_global = int(is_consistent.sum())
#         total_pipes = len(pipe_clusters)
#         consistency_rate = float(success_count_global / total_pipes)
#
#         # === 5) 综合打分（只用簇内共线性 + 簇间互相干性） ===
#         score = w_intra * intra_quality + w_inter * inter_quality
#
#         # === 6) 保存指标 ===
#         self.metrics = {
#             # 簇内共线性（余弦距离 & 角度）
#             "intra_dist": intra_dist,                         # 1 - cos
#             "intra_cos": cos_self,                            # cos 本身
#             "intra_stats_global": intra_stats_global,
#             "max_angle_per_cluster": max_angle_per_cluster_df,  # max / mean 角度
#
#             # 簇间互相干性
#             "cos_center": cos_center_df,
#             "mu": mu,                                         # 最大互相干性
#             "intra_quality": intra_quality,
#             "inter_quality": inter_quality,
#
#             # 几何紧凑性（参考）
#             "cluster_geo_diameter_df": cluster_geo_diameter_df,
#             "global_max_geo_diameter": global_max_geo_diameter,
#
#             # 最近中心一致性（理论上应为 1.0）
#             "success_count_global": success_count_global,
#             "consistency_rate": consistency_rate,
#
#             # 综合评分与参数
#             "score": score,
#             "d_thr": d_thr,
#             "w_intra": w_intra,
#             "w_inter": w_inter,
#             "angle_unit": angle_unit,
#         }
#
#         # === 7) 打印简要评估结果 ===
#         print("\n[INFO] 字典评估结果（面向稀疏回归）：")
#         print("  簇内 1 - cos 距离统计:", intra_stats_global)
#         print("  intra_quality（簇内共线性，越大越好） =", intra_quality)
#         print("  mu（簇间最大互相干性，越小越好）      =", mu)
#         print("  inter_quality（簇间可分性，越大越好） =", inter_quality)
#         print("  全局最近中心一致性 consistency_rate  =", consistency_rate)
#         print("  最大几何直径 global_max_geo_diameter =", global_max_geo_diameter)
#         print("  综合 score =", score)
#
#         return self.metrics
#
#     # =======================
#     # 3. 单泄漏验证（诊断用）
#     # =======================
#     def validate_single_leak(self,
#                              use_raw_center: bool = True,
#                              angle_unit: str = "deg"):
#         """
#         单泄漏验证（非常粗略，但能看聚类 + 字典设计是否合理）：
#
#         对每条管段 j：
#           - 令 y = h_j（原始敏感度列）
#           - 在簇级字典上做简单匹配：
#               * 若 use_raw_center=True ：用 raw 簇向量
#               * 否则：用 cos 簇中心
#           - 看 argmax 是否落在该管段所属簇
#
#         返回 overall_accuracy + 每簇 accuracy。
#         """
#         if self.pipe_cluster_df is None or self.cluster_sens_raw_df is None:
#             raise RuntimeError("请先调用 cluster() 再 validate_single_leak()。")
#
#         pipe_ids_ordered = self.pipe_cluster_df.index.to_list()
#         pipe_clusters = self.pipe_cluster_df["cluster"].to_numpy()  # (P,)
#
#         # 构造 y_j
#         H = self.sensor_sort_raw[pipe_ids_ordered].to_numpy()  # (M, P)
#         H = H.T                                               # (P, M)
#
#         if use_raw_center:
#             centers = self.cluster_sens_raw_df.to_numpy()     # (K, M)
#             desc = "raw 簇向量"
#         else:
#             centers = self.cluster_sens_cos_df.to_numpy()     # (K, M)
#             desc = "cos 簇中心"
#
#         # 统一做余弦匹配
#         H_norm = H / (np.linalg.norm(H, axis=1, keepdims=True) + 1e-12)
#         C_norm = centers / (np.linalg.norm(centers, axis=1, keepdims=True) + 1e-12)
#
#         sim = H_norm @ C_norm.T                               # (P, K)
#         pred_clusters = np.argmax(sim, axis=1)
#
#         correct = (pred_clusters == pipe_clusters)
#         overall_acc = float(correct.mean())
#
#         uniq_clusters = np.unique(pipe_clusters)
#         records = []
#         for c in uniq_clusters:
#             idx = np.where(pipe_clusters == c)[0]
#             n_c = len(idx)
#             if n_c == 0:
#                 acc_c = 0.0
#             else:
#                 acc_c = float(correct[idx].mean())
#             records.append({
#                 "cluster": int(c),
#                 "n_pipes": n_c,
#                 "acc": acc_c
#             })
#         per_cluster_acc_df = pd.DataFrame(records).set_index("cluster")
#
#         print(f"\n[INFO] 单泄漏验证（基于 {desc}）:")
#         print("  overall_accuracy =", overall_acc)
#         print("  per-cluster accuracy:")
#         print(per_cluster_acc_df)
#
#         return overall_acc, per_cluster_acc_df
#
#     # =======================
#     # 4. 聚类可视化（管网着色）
#     # =======================
#     def plot_clusters(self, wn, figsize=(14, 10), dpi=150):
#         """
#         基于 wntr 的网络绘图，将管段按簇编号着色。
#
#         参数
#         ----
#         wn : wntr.network.WaterNetworkModel
#             已加载的管网对象
#         figsize : tuple
#             matplotlib 图像大小
#         dpi : int
#             分辨率
#         """
#         if self.pipe_cluster_df is None:
#             raise RuntimeError("请先调用 cluster() 再 plot_clusters()。")
#
#         import matplotlib.pyplot as plt
#         import matplotlib.cm as cm
#         import matplotlib.colors as mcolors
#         from matplotlib.colors import ListedColormap
#         import matplotlib.patches as mpatches
#         import wntr
#
#         labels = self.pipe_cluster_df["cluster"].to_numpy()
#         pipe_ids = self.pipe_cluster_df.index.to_list()
#
#         # --- Prepare link labels ---
#         pipe_labels = {pipe_ids[i]: int(labels[i]) for i in range(len(labels))}
#
#         # --- Generate cluster colors ---
#         unique_clusters = np.unique(labels)
#         K = len(unique_clusters)
#
#         cmap = cm.get_cmap('tab20', K)
#         cluster_colors = {
#             int(cl): mcolors.to_hex(cmap(i))
#             for i, cl in enumerate(unique_clusters)
#         }
#         ordered_colors = [cluster_colors[int(cl)] for cl in unique_clusters]
#         link_cmap = ListedColormap(ordered_colors)
#
#         # --- Plot network ---
#         fig, ax = plt.subplots(figsize=figsize, dpi=dpi)
#
#         wntr.graphics.plot_network(
#             wn=wn,
#             link_attribute=pipe_labels,
#             link_cmap=link_cmap,
#             link_width=3,
#             node_size=10,
#             node_alpha=0.6,
#             add_colorbar=False,
#             ax=ax,
#             show_plot=False
#         )
#
#         # --- Add legend ---
#         legend_elements = [
#             mpatches.Patch(facecolor=cluster_colors[int(cl)], edgecolor="k",
#                            label=f"Cluster {int(cl)}")
#             for cl in unique_clusters
#         ]
#
#         ax.legend(handles=legend_elements,
#                   title="Pipe Clusters",
#                   loc="upper right",
#                   fontsize=10,
#                   frameon=True,
#                   edgecolor="black")
#
#         plt.tight_layout()
#         plt.show()
#
#     def debug_global_cos(self, max_pairs: int = 50000, bins: int = 50):
#         """
#         诊断敏感度矩阵的全局相似性结构：
#           - 随机抽样若干对管段，画余弦相似度的直方图
#           - 画簇中心间 cos 矩阵的热力图
#
#         如果直方图几乎都挤在 cos≈1 附近，说明 H 本身高度共线，
#         再怎么聚类都很难得到互相正交的簇。
#         """
#         if self.pipe_cluster_df is None or self.cluster_sens_cos_df is None:
#             raise RuntimeError("请先 cluster() 再调用 debug_global_cos()")
#
#         X = self.X_norm  # (P, M)，单位化后的敏感度向量
#         P = X.shape[0]
#
#         rng = np.random.default_rng(0)
#         # 随机抽样若干对 (i, j)
#         n_pairs = min(max_pairs, P * (P - 1) // 2)
#         idx_i = rng.integers(0, P, size=n_pairs)
#         idx_j = rng.integers(0, P, size=n_pairs)
#         # 避免 i == j
#         mask = idx_i != idx_j
#         idx_i = idx_i[mask]
#         idx_j = idx_j[mask]
#
#         cos_ij = np.sum(X[idx_i] * X[idx_j], axis=1)
#         cos_ij = np.clip(cos_ij, -1.0, 1.0)
#
#         plt.figure(figsize=(6, 4))
#         plt.hist(cos_ij, bins=bins, density=True)
#         plt.xlabel("cos between pipe sensitivities")
#         plt.ylabel("density")
#         plt.title("Random pairwise cosine of H columns")
#         plt.tight_layout()
#         plt.show()
#
#         # 簇中心 cos 热力图
#         centers = self.cluster_sens_cos_df.to_numpy()
#         centers /= (np.linalg.norm(centers, axis=1, keepdims=True) + 1e-12)
#         cos_center = centers @ centers.T
#
#         plt.figure(figsize=(5, 4))
#         plt.imshow(cos_center, vmin=-1, vmax=1, aspect="auto")
#         plt.colorbar(label="cos(center_i, center_j)")
#         plt.title("Cluster centers cosine matrix")
#         plt.tight_layout()
#         plt.show()
#
#
# # =======================
# # 5. 示例主程序
# # =======================
# if __name__ == "__main__":
#     import pickle
#     from wdn_ld.leak_detection.methods.localization_evaluation.geometry import NETWORKS, OBSERVATIONS, get_coordinate
#     import wntr
#
#     # 1. 加载管网与坐标
#     wn = wntr.network.WaterNetworkModel(f"{NETWORKS}/L-TOWN_v2_Model.inp")
#     pipe_coords = get_coordinate(wn)  # index=pipe_id, columns=[x, y]
#
#     # 2. 加载敏感度矩阵（传感器 × 管段）
#     with open(prepared_input("Sensitivity_Matrix.pickle"), "rb") as f:
#         sensor_sort = pickle.load(f)
#
#     # 3. 搜索最佳簇数 K（示例：尝试 30~34）
#     best_score = float("-inf")
#     best_k = None
#     best_clusterer = None
#
#     for k in range(30, 31):
#         print(f"\n===== K = {k} =====")
#         clusterer = PipeClusterer(
#             sensor_sort=sensor_sort,
#             pipe_coords=pipe_coords,
#             geo_thr=600.0,
#             remove_first_pc=True,
#         )
#         pipe_cluster_df, cos_df, raw_df = clusterer.cluster(n_clusters=k, random_state=0)
#
#         metrics = clusterer.evaluate(
#             d_thr=600.0,
#             w_intra=1.0,
#             w_inter=1.0,
#             angle_unit="deg",
#         )
#         print("mu =", metrics["mu"])
#         clusterer.debug_global_cos()
#
#         score = round(metrics["score"], 4)
#         print(f"[INFO] K={k}: score = {score}")
#
#         if score > best_score:
#             best_score = score
#             best_k = k
#             best_clusterer = clusterer
#
#         clusterer = best_clusterer  # 你挑出来的 best_k 对应的那个
#         clusterer.debug_global_cos()
#
#     print(f"\n[RESULT] Best K={best_k}, best_score={best_score:.4f}")
#
#     # 4. 对最佳 K 做单泄漏验证（用 raw 簇向量）
#     overall_acc, per_cluster_acc_df = best_clusterer.validate_single_leak(
#         use_raw_center=True,
#         angle_unit="deg",
#     )
#
#     # 5. 保存结果
#     best_clusterer.pipe_cluster_df.to_csv(prepared_output("pipe_clusters.csv"), index=True)
#     best_clusterer.cluster_sens_cos_df.to_csv(
#         prepared_input("cluster_sensitivity_vectors_cosine.csv"), index=True
#     )
#     best_clusterer.cluster_sens_raw_df.to_csv(
#         prepared_input("cluster_sensitivity_vectors_raw.csv"), index=True
#     )
#
#     # 6. 可视化簇划分
#     best_clusterer.plot_clusters(wn)
