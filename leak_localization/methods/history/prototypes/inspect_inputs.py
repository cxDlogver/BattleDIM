
import pandas as pd
import pickle
import wntr
import yaml
from wdn_ld.localization_evaluation.geometry import get_coordinate
from wdn_ld.paths import NETWORKS, SARLL_CONFIG, prepared_input
from wdn_ld.sarll.algorithm import TwoStageLeakLocator
import shutil
from math import sqrt
import time

conf_path = SARLL_CONFIG
# 导入管网配置
with open(conf_path, "r") as f:
    wn_config = yaml.safe_load(f)
inp_file = f"{NETWORKS}/L-TOWN_v2_Model_PumpAuto.inp"
wn = wntr.network.WaterNetworkModel(inp_file)

pipe_cluster_df = pd.read_csv(prepared_input("pipe_clusters.csv"), index_col=0)
cluster_sens_df = pd.read_csv(prepared_input("cluster_sensitivity_vectors.csv"), index_col=0)
with open(prepared_input("Sensitivity_Matrix.pickle"),'rb') as f:
    sensor_sort = pickle.load(f)
no_leak_dataset_file = prepared_input("no_leak_dataset_2018.pickle")
with open(no_leak_dataset_file, "rb") as f:
    no_leak_dataset = pickle.load(f)
no_leak_pressure = no_leak_dataset['Pressures (m)']
pipe_coords = get_coordinate(wn)

