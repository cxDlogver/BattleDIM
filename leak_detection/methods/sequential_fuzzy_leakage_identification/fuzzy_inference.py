"""Fuzzy rule base, multiscale pressure features and zone parameters."""

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt


class LeakageFIS:
    def __init__(self, thr_diff1_rate, thr_diff4_rate, thr_diff7_rate):
        self.th_diff1_rate = thr_diff1_rate
        self.th_diff4_rate = thr_diff4_rate
        self.th_diff7_rate = thr_diff7_rate
        # 置信度映射
        self.CONFIDENCE_MAP = {'Low': 0.5, 'High': 0.8}

        # 规则库示例（可按需扩展）
        # 格式: ((diff1, diff4, diff7), (state, confidence))
        self.RULES = [
            # === Leak Leak (渐进泄漏) ===
            (('PD', 'PD', 'PD'), ('Leak', 'High')),
            (('PD', 'PD', 'ND'), ('Leak', 'High')),
            (('PD', 'PD', 'Z'), ('Leak', 'High')),
            (('PD', 'ND', 'PD'), ('Leak', 'High')),
            (('PD', 'Z', 'PD'), ('Leak', 'High')),
            (('Z', 'PD', 'PD'), ('Leak', 'High')),
            # 低置信度
            (('Z', 'Z', 'PD'), ('Leak', 'Low')),
            (('Z', 'PD', 'Z'), ('Leak', 'Low')),
            (('PD', 'Z', 'Z'), ('Leak', 'Low')),
            (('PD', 'Z', 'ND'), ('Leak', 'Low')),
            (('PD', 'ND', 'Z'), ('Leak', 'Low')),
            (('PD', 'ND', 'ND'), ('Leak', 'Low')),
            (('Z', 'ND', 'PD'), ('Leak', 'Low')),
            (('Z', 'PD', 'ND'), ('Leak', 'Low')),


            # === End (泄漏结束) ===
            # 高置信度
            (('ND', 'ND', 'PD'), ('End', 'High')),
            (('ND', 'ND', 'Z'), ('End', 'High')),
            (('ND', 'ND', 'ND'), ('End', 'High')),
            (('ND', 'PD', 'ND'), ('End', 'High')),
            (('ND', 'Z', 'ND'), ('End', 'High')),
            # 低置信度
            (('ND', 'PD', 'PD'), ('End', 'Low')),
            (('ND', 'PD', 'Z'), ('End', 'Low')),
            (('ND', 'Z', 'Z'), ('End', 'Low')),
            (('ND', 'Z', 'PD'), ('End', 'Low')),

            # === Noise (噪音) ===
            # 高置信度
            (('Z', 'Z', 'Z'), ('Noise', 'High')),
            # 低置信度
            (('Z', 'Z', 'ND'), ('Noise', 'Low')),
            (('Z', 'ND', 'Z'), ('Noise', 'Low')),
            (('Z', 'ND', 'ND'), ('Noise', 'Low')),
        ]

    # 隶属函数定义
    def trapezoid(self, x, a, b, c, d):
        """梯形隶属函数"""
        return max(min((x - a) / (b - a), 1, (d - x) / (d - c)), 0) if b != a and d != c else 0

    def triangle(self, x, a, b, c):
        """三角隶属函数"""
        return max(min((x - a) / (b - a), (c - x) / (c - b)), 0) if b != a and c != b else 0

    def update_params(self, origin):
        self.TH_DIFF1 = self.th_diff1_rate * (origin + 0.1)
        self.TH_DIFF4 = self.th_diff4_rate * (origin + 0.1)
        self.TH_DIFF7 = self.th_diff7_rate * (origin + 0.1)

    # --- 隶属函数 ---
    def fuzzify_diff1(self, x):
        return {
            'ND': self.trapezoid(x, -1e6, -self.TH_DIFF1 * 2, -self.TH_DIFF1 * 1.5, -self.TH_DIFF1 * 0.5),
            'Z': self.triangle(x, -self.TH_DIFF1, 0, self.TH_DIFF1),
            'PD': self.trapezoid(x, self.TH_DIFF1 * 0.5, self.TH_DIFF1 * 1.5, self.TH_DIFF1 * 2, 1e6)
        }

    def fuzzify_diff4(self, x):
        return {
            'ND': self.trapezoid(x, -1e6, -self.TH_DIFF4 * 2, -self.TH_DIFF4, 0),
            'Z': self.triangle(x, -self.TH_DIFF4, 0, self.TH_DIFF4),
            'PD': self.trapezoid(x, 0, self.TH_DIFF4, self.TH_DIFF4 * 2, 1e6)
        }

    def fuzzify_diff7(self, x):
        return {
            'ND': self.trapezoid(x, -1e6, -self.TH_DIFF7 * 2, -self.TH_DIFF7, 0),
            'Z': self.triangle(x, -self.TH_DIFF7, 0, self.TH_DIFF7),
            'PD': self.trapezoid(x, 0, self.TH_DIFF7, self.TH_DIFF7 * 2, 1e6)
        }

    # --- 绘制隶属度函数 ---
    def plot_membership_functions(self):
        x1 = np.linspace(-self.TH_DIFF1 * 3, self.TH_DIFF1 * 3, 500)
        x4 = np.linspace(-self.TH_DIFF4 * 3, self.TH_DIFF4 * 3, 500)
        x7 = np.linspace(-self.TH_DIFF7 * 3, self.TH_DIFF7 * 3, 500)

        plt.figure(figsize=(15, 4))
        for k in ['ND', 'Z', 'PD']:
            plt.plot(x1, [self.fuzzify_diff1(v)[k] for v in x1], label=k)
        plt.title("Membership Functions - diff_1")
        plt.xlabel("diff_1")
        plt.ylabel("Membership degree")
        plt.grid(True)
        plt.legend()
        plt.show()

        plt.figure(figsize=(15, 4))
        for k in ['ND', 'Z', 'PD']:
            plt.plot(x4, [self.fuzzify_diff4(v)[k] for v in x4], label=k)
        plt.title("Membership Functions - diff_4")
        plt.xlabel("diff_4")
        plt.ylabel("Membership degree")
        plt.grid(True)
        plt.legend()
        plt.show()

        plt.figure(figsize=(15, 4))
        for k in ['ND', 'Z', 'PD']:
            plt.plot(x7, [self.fuzzify_diff7(v)[k] for v in x7], label=k)
        plt.title("Membership Functions - diff_7")
        plt.xlabel("diff_7")
        plt.ylabel("Membership degree")
        plt.grid(True)
        plt.legend()
        plt.show()

    # --- 单点评估 ---
    def evaluate_point(self, origin, diff1_val, diff4_val, diff7_val):
        self.update_params(origin)
        mu_diff1 = self.fuzzify_diff1(diff1_val)
        mu_diff4 = self.fuzzify_diff4(diff4_val)
        mu_diff7 = self.fuzzify_diff7(diff7_val)
        # print(mu_diff1, mu_diff4, mu_diff7)

        output_strength = {'Leak': 0, 'End': 0, 'Noise': 0}

        for conds, (state, conf_label) in self.RULES:
            d1, d4, d7 = conds
            strength = min(mu_diff1[d1], mu_diff4[d4], mu_diff7[d7]) * self.CONFIDENCE_MAP[conf_label]
            # print(d1,d4,d7, strength)
            output_strength[state] = max(output_strength[state], strength)

        final_state = max(output_strength, key=lambda k: output_strength[k])
        return final_state, output_strength

    # --- 批量时序处理 ---
    def evaluate_series(self, origin, df):
        results = []
        for _, row in df.iterrows():
            state, conf = self.evaluate_point(origin, row['diff_1'], row['diff_4'], row['diff_7'])
            results.append([origin, state, conf['Leak'], conf['End'], conf['Noise']])
        df_res = df.copy()
        df_res[['origin_data','State', 'Leak', 'End', 'Noise']] = results
        return df_res

        # --- 绘制置信度随时间变化 ---

    def plot_confidence_series(self, df_res):
        plt.figure(figsize=(15, 5))
        x = np.arange(len(df_res))
        for state in ['Leak', 'End', 'Noise']:
            plt.plot(x, df_res[state], label=state)
        plt.xlabel("Time Index")
        plt.ylabel("Confidence")
        plt.title("Leakage FIS Confidence Over Time")
        plt.grid(True)
        plt.legend()
        plt.show()


def compute_multiscale_features(y: pd.Series):
    """
    基于时间差分的多尺度特征提取
    :param y: 传感器原始时序数据
    :param short_win: 短期窗口大小
    :param long_win: 长期窗口大小
    :return: DataFrame(diff_1, diff_4, diff_7)
    """
    df = pd.DataFrame({'origin_data': y})
    df['diff_1'] = df['origin_data'].diff(1).fillna(df['origin_data'])
    df['diff_4'] = df['origin_data'].diff(4).fillna(df['origin_data'])
    df['diff_7'] = df['origin_data'].diff(7).fillna(df['origin_data'])
    return df


def init_fis_params(DMA = 'AB'):
    """
    初始化FIS参数
    """
    # DMAC 和 DMA AB 有两组参数
    if DMA == 'C':
        return {
            'leak_thresh': 0.80,
            'th_diff1': 1.00,
            'th_diff4': 0.10,
            'th_diff7': 0.20,
            'top_p': 0.05,
            'max_leak': 5,
            'lasso_threshold': 0.2,
            'lasso_lambda': 0.01,
        }
    else:
        return {
            'leak_thresh': 0.20,
            'th_diff1': 0.25,
            'th_diff4': 0.01,
            'th_diff7': 0.20,
            'top_p': 0.05,
            'max_leak': 5,
            'lasso_threshold': 0.2,
            'lasso_lambda': 0.01,
        }
