"""Check the archived AB pressure response against its fitted pump model."""

import pandas as pd
import pickle
from wdn_ld.leak_detection.methods.benchmark import DMA_AB_sensors
from wdn_ld.leak_detection.methods.dynamic_hydraulic_feature_correction.pump_response import predict_pump_model
from wdn_ld.leak_detection.methods.paths import prepared_input


def validate_ab_pump_response():
    with open(prepared_input("PUMP_AB_model.pickle"), "rb") as f:
        models_DMA_AB = pickle.load(f)

    models = models_DMA_AB

    pump_flow_df = pd.read_csv(prepared_input("pumps_diff_Q.csv"))
    pressure_df = pd.read_csv(prepared_input("sensors_diff_P.csv"))
    # 第一列重命名为时间
    pump_flow_df.rename(columns={pump_flow_df.columns[0]: "Timestamp"}, inplace=True)
    pressure_df.rename(columns={pressure_df.columns[0]: "Timestamp"}, inplace=True)
    # 时间列转换为时间类型
    pump_flow_df["Timestamp"] = pd.to_datetime(pump_flow_df["Timestamp"])
    pressure_df["Timestamp"] = pd.to_datetime(pressure_df["Timestamp"])
    pump_flow_df.set_index("Timestamp", inplace=True)
    pressure_df.set_index("Timestamp", inplace=True)

    pump_flow = pump_flow_df["PUMP_1"]
    pressure = pressure_df[DMA_AB_sensors]


    fix_pressure = pd.DataFrame(index=pressure.index, columns=pressure.columns)
    pre_error = pd.DataFrame(0, index=pressure.index, columns=pressure.columns)

    # 模型逐传感器预测
    for sensor, model in models.items():
        pre = predict_pump_model(model, pressure[sensor], pump_flow, q=48)
        pre_error.loc[pre_error.index[-len(pre):], sensor] = pre
        fix_pressure[sensor] = pressure[sensor] - pre_error[sensor]
        print(f"{sensor} 修正完成")
    return fix_pressure


if __name__ == "__main__":
    validate_ab_pump_response()
