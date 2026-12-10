
import pickle
from pathlib import Path
from wdn_ld.data_preprocessing.benchmark import DMA_AB_sensors
from wdn_ld.dynamic_hydraulic_feature_correction.pump_response import evaluate_pump_model
from wdn_ld.paths import prepared_input, prepared_output, simulation_input
from wdn_ld.rfloma.diagnostics import ConcurrentLeakDiagnostic as Main
import os

DATA_DIR = simulation_input("multiple_leak")

CACHE_PATH = prepared_input("MultipleLeak.pickle")
BATCH_SIZE = 100  # 每批任务数量，可根据内存调整

# =============== 加载泄漏数据集 ===============
if os.path.exists(CACHE_PATH):
    with open(CACHE_PATH, 'rb') as f:
        leak_datasets = pickle.load(f)
else:
    leak_datasets = {}
    for root, dirs, files in os.walk(DATA_DIR):
        for file in files:
            if file.endswith(".pickle"):
                filename = os.path.join(root, file)
                path = Path(filename)
                leak_num = path.parent.parent.name
                leak_id = path.parent.name
                with open(filename, 'rb') as f:
                    if leak_num not in leak_datasets:
                        leak_datasets[leak_num] = {}
                    leak_datasets[leak_num][leak_id] = pickle.load(f)
    with open(prepared_output("MultipleLeak.pickle"), 'wb') as f:
        pickle.dump(leak_datasets, f)

# =============== 加载模型和参数 ===============
leak_start_time = "2018-01-01 00:00"
leak_end_time = "2018-01-13 23:45"

with open(prepared_input("PUMP_AB_model.pickle"), "rb") as f:
    models_DMA_AB = pickle.load(f)
with open(prepared_input("PUMP_C_model.pickle"), "rb") as f:
    models_DMA_C = pickle.load(f)
models = {**models_DMA_AB, **models_DMA_C}



dataset = leak_datasets["3"]["102"]
for item in dataset.keys():
    dataset[item] = dataset[item].set_index('Timestamp')

leak_demands = dataset['LeakDemands (L_h)']
leak_pipes = list(leak_demands.columns)
leak_data = [
    [leak_pipes[i], leak_start_time, leak_end_time] for i in range(len(leak_pipes))
]

# 执行模型评估
fix_pressure, pre_error, leak_pressure, pump_flow = evaluate_pump_model(
    models, leak_dataset=dataset, year=2018
)

params = {
        'leak_thresh': 0.20,
        'th_diff1': 0.25,
        'th_diff4': 0.01,
        'th_diff7': 0.20,
        'top_p': 0.05,
        'max_leak': 5,
        'lasso_threshold': 0.1,
        'lasso_lambda': 0.09,
        'thresh_add': 0.0
    }

detection = Main(
    year=2018,
    fix_pressure=fix_pressure,
    fis_params=params,
    leak_data=leak_data,
    leak_demands=leak_demands,
    select_sensors=DMA_AB_sensors
)
detection.detection()
print(detection.leakage_center)

results = {
    'leak_data': leak_data,
    'detection': detection,
}

