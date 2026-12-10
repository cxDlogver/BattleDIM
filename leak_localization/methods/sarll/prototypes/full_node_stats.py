# 测试 《s12, Bertsimas & Van Parys (2020),
# Sparse High-Dimensional Regression: Exact Scalable Algorithms and Phase Transitions》

import os
import pickle
from wdn_ld.paths import simulation_input

dir_path = simulation_input("full_node_incipient")
pressures = {}
for root, dirs, files in os.walk(dir_path):
    for file in files:
        if file.endswith(".pickle"):
            filename = os.path.join(root, file)
            with open(filename, "rb") as f:
                df = pickle.load(f)
            pressure = df['Pressures (m)'].mean(axis=0)
            pressures[os.path.basename(root).split("_")[0]] = pressure

