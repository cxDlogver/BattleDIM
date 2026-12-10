from wdn_ld.detection import *
from wdn_ld.sarll.algorithm import TwoStageLeakLocator
import shutil
from math import sqrt
import time

conf_path = CONFIG_ROOT / "sarll_daily.yalm"
# 导入管网配置
with open(conf_path, "r") as f:
    wn_config = yaml.safe_load(f)
inp_file = f"{DATA_PATH}/L-TOWN_v2_Model.inp"
wn = wntr.network.WaterNetworkModel(inp_file)

pipe_cluster_df = pd.read_csv(processed_input("pipe_clusters.csv"), index_col=0)
cluster_sens_df = pd.read_csv(processed_input("cluster_sensitivity_vectors.csv"), index_col=0)
with open(processed_input("Sensitivity_Matrix.pickle"),'rb') as f:
    sensor_sort = pickle.load(f)
no_leak_dataset_file = processed_input("no_leak_dataset_2018.pickle")
with open(no_leak_dataset_file, "rb") as f:
    no_leak_dataset = pickle.load(f)
no_leak_pressure = no_leak_dataset['Pressures (m)']
pipe_coords = get_coordinate(wn)

