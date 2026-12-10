"""Learn and subtract pump-flow effects on the pressure deficit."""

import numpy as np
import pandas as pd
import pickle
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split
from wdn_ld.paths import prepared_input


def get_dataset(no_leak_dataset_file, leak_dataset_file):
    """
    获取数据集
    :return: 无泄漏数据集, 泄漏数据集, 差值数据集
    """
    with open(no_leak_dataset_file, "rb") as f:
        no_leak_dataset = pickle.load(f)
    with open(leak_dataset_file, "rb") as f:
        leak_dataset = pickle.load(f)
    train_dataset = {}
    for index in no_leak_dataset.keys():
        train_dataset[index] = no_leak_dataset[index].iloc[::3, :] - leak_dataset[index]
        train_dataset[index] = train_dataset[index].dropna()
    pump_flow = train_dataset['Flows (m3_h)'].loc[:, 'PUMP_1']
    pressure = train_dataset['Pressures (m)']
    return no_leak_dataset, leak_dataset, pump_flow, pressure


def train_pump_model(pressure, pump_flow, y=None, w=0, q=48,
                     size=0.9, n_estimators=200, random_state=42):
    """
    训练随机森林回归模型，用于预测泵流量-压力关系

    :param pressure: Series，压力数据
    :param pump_flow: Series，泵流量数据
    :param y: 可选，真实目标值（默认使用 pressure）
    :param w: 压力历史窗口长度
    :param q: 流量历史窗口长度
    :param size: 训练集占比，若=1则不划分测试集
    :param n_estimators: 随机森林树数量
    :param random_state: 随机种子
    :return: 训练好的模型
    """
    df = pd.DataFrame({'Y': y if y is not None else pressure})

    # 添加历史特征
    for i in range(q):
        df[f"pump_flow_{i}"] = pump_flow.shift(i)
    for j in range(w):
        df[f"pressure_{j}"] = pressure.shift(j)

    # 特征拼接
    feature_cols = [f"pump_flow_{i}" for i in range(q)] + [f"pressure_{j}" for j in range(w)]
    df = df.dropna().reset_index(drop=True)

    X = df[feature_cols].values
    Y = df["Y"].values

    # 数据划分
    if size < 1:
        X_train, X_test, Y_train, Y_test = train_test_split(X, Y, train_size=size, shuffle=False)
    else:
        X_train, Y_train = X, Y
        X_test, Y_test = None, None

    # 模型训练
    model = RandomForestRegressor(n_estimators=n_estimators, random_state=random_state)
    model.fit(X_train, Y_train)

    # 若有测试集，输出评估指标
    if size < 1:
        Y_pred = model.predict(X_test)
        mse = mean_squared_error(Y_test, Y_pred)
        rmse = np.sqrt(mse)
        mae = mean_absolute_error(Y_test, Y_pred)
        r2 = r2_score(Y_test, Y_pred)
        print(f"MSE: {mse:.4f}, RMSE: {rmse:.4f}, MAE: {mae:.4f}, R²: {r2:.4f}")

    return model


def predict_pump_model(model, pressure, pump_flow, y=None, w=0, q=48):
    """
    使用训练好的模型预测泵流量修正项
    """
    df = pd.DataFrame({'Y': y if y is not None else pressure})

    # 构造历史特征
    for i in range(q):
        df[f"pump_flow_{i}"] = pump_flow.shift(i)
    for j in range(w):
        df[f"pressure_{j}"] = pressure.shift(j)

    feature_cols = [f"pump_flow_{i}" for i in range(q)] + [f"pressure_{j}" for j in range(w)]
    df = df.dropna().reset_index(drop=True)

    X = df[feature_cols].values
    Y_pred = model.predict(X)
    return Y_pred


def evaluate_pump_model(models, leak_dataset=None, no_leak_dataset=None, filename=None, year=2018):
    """
    对泄漏数据进行模型评估并输出修正后的压力差
    :param models: dict[str, RandomForestRegressor] 各传感器模型
    :param filename: 泄漏数据 pickle 文件名
    :param dir: 数据目录
    :return: 修正压力、预测误差、原压力、泵流量
    """
    if leak_dataset is None:
        if filename:
            with open(prepared_input(f"{filename}.pickle"), 'rb') as f:
                leak_dataset = pickle.load(f)
        else:
            with open(prepared_input(f"leak_dataset_{year}.pickle"), 'rb') as f:
                leak_dataset = pickle.load(f)
    if no_leak_dataset is None:
        with open(prepared_input(f"no_leak_dataset_{year}.pickle"), 'rb') as f:
            no_leak_dataset = pickle.load(f)

    train_dataset = {}
    # 计算无泄漏与泄漏数据差值
    for key in no_leak_dataset.keys():
        if 'Timestamp' in no_leak_dataset[key].columns:
            no_leak_dataset[key].set_index('Timestamp', inplace=True)
        if 'Timestamp' in leak_dataset[key].columns:
            leak_dataset[key].set_index('Timestamp', inplace=True)
        no_leak_dataset[key].index = pd.to_datetime(no_leak_dataset[key].index)
        leak_dataset[key].index = pd.to_datetime(leak_dataset[key].index)
        train_dataset[key] = no_leak_dataset[key].iloc[::3, :] - leak_dataset[key].iloc[:, :]
        train_dataset[key] = train_dataset[key].dropna()

    pump_flow = train_dataset['Flows (m3_h)']['PUMP_1']
    pressure = train_dataset['Pressures (m)']
    fix_pressure = pd.DataFrame(index=pressure.index, columns=pressure.columns)
    pre_error = pd.DataFrame(0, index=pressure.index, columns=pressure.columns)
    # 模型逐传感器预测
    for sensor, model in models.items():
        pre = predict_pump_model(model, pressure[sensor], pump_flow, q=48)
        pre_error.loc[pre_error.index[-len(pre):], sensor] = pre
        fix_pressure[sensor] = pressure[sensor] - pre_error[sensor]
        # print(f"{sensor} 修正完成")

    return fix_pressure, pre_error, pressure, pump_flow
