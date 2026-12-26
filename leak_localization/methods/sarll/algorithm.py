
from wdn_ld.leak_detection.methods.localization_evaluation.sparse_inversion import solve_sparse_weights_scaled
import numpy as np
import pandas as pd
from typing import Dict, Any, Tuple
from sklearn.preprocessing import StandardScaler

class TwoStageLeakLocator:
    """
    两阶段稀疏泄漏定位（簇级 → 管道级），内部封装：
      1) λ1 扫描，记录不同非零簇数 K 的最佳解（第一阶段）
      2) 对这些 K 做第二阶段管道级稀疏反演
      3) 根据 residual 改善率 < threshold 的规则自动选择最佳 K

    使用：
        locator = TwoStageLeakLocator(cluster_sens_df, pipe_cluster_df, sensor_sort)
        best_k, best_combination, best_residual, best_weights_sorted = locator.run(v)
    """

    def __init__(
        self,
        cluster_sens_df: pd.DataFrame,
        pipe_cluster_df: pd.DataFrame,
        sensor_sort: pd.DataFrame,
        algo_stage1: str = "lasso",
        algo_stage2: str = "sbl",
        lambda1_start: float = 0.1,
        lambda1_step: float = 0.001,
        lambda2: float = 0.0001,
        nonzero_thresh: float = 1e-6,
        max_iter: int = 5000,
        groups_stage1: Dict = None,
        groups_stage2: Dict = None,
        max_K: int = 6,           # 只记录 K = 1..max_K
        threshold: float = 0.05,  # 相对残差改善率阈值（5%）
        verbose: bool = True,
    ):
        self.cluster_sens_df = cluster_sens_df
        self.pipe_cluster_df = pipe_cluster_df
        self.sensor_sort = sensor_sort

        self.algo_stage1 = algo_stage1
        self.algo_stage2 = algo_stage2
        self.lambda1_start = lambda1_start
        self.lambda1_step = lambda1_step
        self.lambda2 = lambda2
        self.nonzero_thresh = nonzero_thresh
        self.max_iter = max_iter
        self.groups_stage1 = groups_stage1
        self.groups_stage2 = groups_stage2
        self.max_K = max_K
        self.threshold = threshold
        self.verbose = verbose

    # =============== 第一阶段：簇级反演（单次 λ1） =================
    def _solve_stage1_cluster(
        self,
        sensor_values: pd.Series,
        lambda1: float,
    ) -> Tuple[pd.Series, float, pd.Index, np.ndarray, pd.Index]:
        """
        只做第一阶段：簇级稀疏反演（给定 λ1）
        返回：
          cluster_leak   : 每个簇权重 (Series, index=cluster_id)
          residual1      : 残差
          active_clusters: 非零簇列表 (Index)
          y              : 标准化后的观测向量 (N,)
          sensors_common : 用到的传感器 ID (Index)
        """
        cluster_sens_df = self.cluster_sens_df

        # 对齐传感器
        sensors_common = sensor_values.index.intersection(cluster_sens_df.columns)
        if len(sensors_common) == 0:
            raise ValueError("sensor_values 与 cluster_sens_df 没有公共传感器，请检查。")

        v = sensor_values.loc[sensors_common].values.astype(float)

        # 标准化观测向量
        scaler_v = StandardScaler(with_std=True)
        y = scaler_v.fit_transform(v.reshape(-1, 1)).ravel()  # (N,)

        # 设计矩阵：Phi1: (N_sensors, N_clusters)
        Phi1 = cluster_sens_df.loc[:, sensors_common].to_numpy().T  # (N, K)
        cluster_ids = cluster_sens_df.index.to_numpy()

        # 调用你已有的稀疏求解器
        w_cluster, residual1 = solve_sparse_weights_scaled(
            v_scaled=y,
            M_scaled=Phi1,
            algorithm=self.algo_stage1,
            lambda_=lambda1,
            max_iter=self.max_iter,
            groups_local=self.groups_stage1,
        )

        cluster_leak = pd.Series(w_cluster, index=cluster_ids)
        active_clusters = cluster_leak[cluster_leak > self.nonzero_thresh].index

        return cluster_leak, residual1, active_clusters, y, sensors_common

    # =============== 第一阶段：λ1 扫描 =================
    def _search_lambda_stage1(self, sensor_values: pd.Series) -> Dict[int, Dict[str, Any]]:
        """
        λ1 从 lambda1_start 每次降低 lambda1_step：
          - 每次做簇级反演
          - 统计非零簇数 K
          - 对于 K in [1, max_K]，保存残差最小的结果
          - 当 K > max_K 时提前停止

        返回：
          best_stage1[K] = {
            'lambda1', 'cluster_leak', 'res1',
            'active_clusters', 'y', 'sensors_common'
          }
        """
        best_stage1: Dict[int, Dict[str, Any]] = {}
        lam = self.lambda1_start

        while lam > 0:
            cluster_leak, res1, active_clusters, y, sensors_common = self._solve_stage1_cluster(
                sensor_values=sensor_values,
                lambda1=lam,
            )

            K = len(active_clusters)

            if self.verbose:
                print(f"[Stage1] λ1={lam:.5f}, 残差1={res1:.5g}, 非零簇数 K={K}")

            # 只关心 K = 1..max_K
            if 1 <= K <= self.max_K:
                if (K not in best_stage1) or (res1 < best_stage1[K]["res1"]):
                    best_stage1[K] = {
                        "K": K,
                        "lambda1": lam,
                        "cluster_leak": cluster_leak.copy(),
                        "res1": res1,
                        "active_clusters": active_clusters.copy(),
                        "y": y.copy(),
                        "sensors_common": sensors_common.copy(),
                    }

            # 一旦非零簇数 > max_K，提前结束
            if K > self.max_K:
                if self.verbose:
                    print(f"[Stage1] 非零簇数达到 {K} (> {self.max_K})，停止 λ1 搜索。")
                break

            lam -= self.lambda1_step

        if self.verbose:
            print("\n[Stage1] 不同 K 下的最优簇级结果：")
            for K in range(1, self.max_K + 1):
                if K in best_stage1:
                    info = best_stage1[K]
                    print(f"K={K}: λ1={info['lambda1']:.5f}, res1={info['res1']:.5g}, 激活簇={list(info['active_clusters'])}")
                else:
                    print(f"K={K}: 无记录（这一类没出现）")

        return best_stage1

    # =============== 第二阶段：给定 active_clusters 做管道级反演 =================
    def _solve_stage2_pipes(
        self,
        y: np.ndarray,
        sensors_common: pd.Index,
        active_clusters: pd.Index,
    ) -> Tuple[pd.Series, float]:
        """
        第二阶段：在给定的 active_clusters 内做管道级稀疏反演。
        返回：
          pipe_leak : 所有管道的权重（Series, index=pipe_id）
          residual2 : 第二阶段残差
        """
        pipe_cluster_df = self.pipe_cluster_df
        sensor_sort = self.sensor_sort

        if "cluster" not in pipe_cluster_df.columns:
            raise ValueError("pipe_cluster_df 必须包含 'cluster' 列。")

        # 候选管道：属于 active_clusters 的这些簇
        is_candidate = pipe_cluster_df["cluster"].isin(active_clusters)
        candidate_pipes = pipe_cluster_df.index[is_candidate]
        if len(candidate_pipes) == 0:
            raise ValueError("active_clusters 中没有候选管道，请检查簇标签。")

        # 设计矩阵：Phi2: (N_sensors, N_candidate_pipes)
        sensors_common = pd.Index(sensors_common)
        M2_df = sensor_sort.loc[sensors_common, candidate_pipes]
        Phi2 = M2_df.to_numpy()

        # 再次调用统一求解器
        w_pipes_cand, residual2 = solve_sparse_weights_scaled(
            v_scaled=y,
            M_scaled=Phi2,
            algorithm=self.algo_stage2,
            lambda_=self.lambda2,
            max_iter=self.max_iter,
            groups_local=self.groups_stage2,
        )

        # 映射回全部管道
        all_pipe_ids = pipe_cluster_df.index
        pipe_leak = pd.Series(0.0, index=all_pipe_ids, dtype=float)
        pipe_leak.loc[candidate_pipes] = w_pipes_cand

        return pipe_leak, residual2

    # =============== 第二阶段：只对第一阶段保存的 K 做管道级反演 =================
    def _refine_stage2_on_best_cases(
        self,
        best_stage1: Dict[int, Dict[str, Any]],
    ) -> Dict[int, Dict[str, Any]]:
        """
        第二阶段：只对第一阶段保存的各个 K 最优簇解做管道级稀疏反演。

        返回：
          refined[K] = {
             'lambda1', 'lambda2',
             'cluster_leak', 'pipe_leak',
             'res1', 'res2',
             'active_clusters'
          }
        """
        refined: Dict[int, Dict[str, Any]] = {}

        for K, info in best_stage1.items():
            lam1 = info["lambda1"]
            cluster_leak = info["cluster_leak"]
            active_clusters = info["active_clusters"]
            y = info["y"]
            sensors_common = info["sensors_common"]

            if self.verbose:
                print(f"\n[Stage2] 处理 K={K}, λ1={lam1:.5f}, λ2={self.lambda2:.5f}, 激活簇={list(active_clusters)}")

            pipe_leak, res2 = self._solve_stage2_pipes(
                y=y,
                sensors_common=sensors_common,
                active_clusters=active_clusters,
            )

            refined[K] = {
                "K": K,
                "lambda1": lam1,
                "lambda2": self.lambda2,
                "cluster_leak": cluster_leak,
                "pipe_leak": pipe_leak,
                "res1": info["res1"],
                "res2": res2,
                "active_clusters": active_clusters,
            }

            if self.verbose:
                print(f"[Stage2] K={K}, res2={res2:.4g}, Top 泄漏管道：")
                top_leak = pipe_leak[pipe_leak > 0].sort_values(ascending=False).head(10)
                print(top_leak)

        return refined

    # =============== 第三步：根据 residual 改善率选最佳 K =================
    def _select_best_k(
        self,
        best_stage1: Dict[int, Dict[str, Any]],
    ) -> Tuple[int, float, pd.Index]:
        """
        根据“残差改善率小于阈值”规则选择最佳 K：

          - 记 res1(K) 为 K 簇时的第一阶段残差；
          - K 按从小到大排序，依次比较：
                improve = (res_prev - res_curr) / res_prev
            当 improve < threshold 时，
                认为上一档 K_prev 是最佳数量；
          - 若一直未触发阈值，则选最大的 K。

        返回：
          best_k          : 最佳的簇数量
          best_residual   : 对应的 res1
          best_combination: 对应的 active_clusters
        """
        if not best_stage1:
            raise ValueError("best_stage1 为空，说明第一阶段没有得到有效解。")

        Ks = sorted(best_stage1.keys())
        if len(Ks) == 1:
            k0 = Ks[0]
            info = best_stage1[k0]
            return k0, info["res1"], info["active_clusters"]

        best_k = Ks[-1]  # 默认选最大的 K
        for i in range(1, len(Ks)):
            k_prev = Ks[i - 1]
            k_curr = Ks[i]
            res_prev = best_stage1[k_prev]["res1"]
            res_curr = best_stage1[k_curr]["res1"]
            num_prev = best_stage1[k_prev]["K"]
            num_curr = best_stage1[k_curr]["K"]

            if res_prev <= 0:
                continue  # 极端情况防止除 0

            improve = (res_prev - res_curr) / res_prev

            if self.verbose:
                print(f"[SelectK] K {k_prev}→{k_curr}: res {res_prev:.4g}→{res_curr:.4g}, "
                      f"improve={improve*100:.2f}%")

            # 一旦改善率小于阈值，就认为上一档是“合理拐点”
            if improve < self.threshold * (num_curr - num_prev):
                best_k = k_prev
                break
        else:
            # 如果循环中从未出现 improve < threshold，则保持默认 best_k=Ks[-1]
            best_k = Ks[-1]

        info_best = best_stage1[best_k]
        return best_k, info_best["res1"], info_best["active_clusters"]

    # =============== 对外主接口 =================
    def run(
        self,
        sensor_values: pd.Series,
    ) -> Tuple[int, pd.Index, float, pd.Series]:
        """
        一次完整推理：

          1) λ1 扫描，得到 best_stage1[K]
          2) 对这些 K 做第二阶段管道级反演 refined[K]
          3) 根据残差改善率 < threshold 选出最佳 K
          4) 返回：
               best_k                : 最佳簇数量
               best_combination      : 该 K 下的簇类 (active_clusters)
               best_residual         : 第一阶段残差 res1
               best_weights_sorted   : 最终管道权重（全局管道，降序）

        """
        # 1. 第一阶段 λ1 扫描
        best_stage1 = self._search_lambda_stage1(sensor_values)

        if not best_stage1:
            raise ValueError("第一阶段未找到任何有效解（best_stage1 为空）。")

        # 2. 第二阶段对各 K 做管道级反演
        refined = self._refine_stage2_on_best_cases(best_stage1)

        # 3. 按残差改善率规则选最佳 K（只看第一阶段 residual）
        best_k, best_residual, best_combination = self._select_best_k(best_stage1)

        if best_k not in refined:
            raise RuntimeError(f"最佳 K={best_k} 在 refined 结果中不存在，请检查流程。")

        # 4. 取该 K 对应的最终管道权重
        pipe_leak = refined[best_k]["pipe_leak"]
        best_weights_sorted = pipe_leak[pipe_leak > 0].sort_values(ascending=False)

        if self.verbose:
            print(f"\n[Final] 选择最佳 K={best_k}, 第一阶段残差={best_residual:.4g}")
            print("[Final] 最终管道权重 Top20：")
            print(best_weights_sorted.head(20))

        return best_k, best_combination, best_residual, best_weights_sorted
