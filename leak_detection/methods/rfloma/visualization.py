"""Plotting styles and helpers for experiments and notebooks."""

import matplotlib.pyplot as plt


def draw_plot(data, title=""):
    """
    绘制时间序列数据曲线
    :param data: pandas Series 或 DataFrame，表示待绘制的数据
    :param title: 图标题
    """
    data.plot(figsize=(12, 6), title=title)
    plt.xlabel("Timestamp")
    plt.ylabel('Value')
    plt.grid(True)
    plt.show()


colors = ['tab:blue', 'tab:orange', 'tab:green', 'tab:red', 'tab:purple', 'tab:brown', 'tab:pink', 'tab:gray', 'tab:olive', 'tab:cyan']


hexs = [
    '#1f77b4', '#ff7f0e', '#2ca02c', '#d62728', '#9467bd',
    '#8c564b', '#e377c2', '#7f7f7f', '#bcbd22', '#17becf'
]
