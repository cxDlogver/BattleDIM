import random
import pickle
import numpy as np
import pandas as pd
import multiprocessing
from wdn_ld.leak_detection.methods.paths import DETECTION, output_directory, prepared_input, pressure_filename
from deap import base, creator, tools, algorithms
from wdn_ld.datasets.l_town.metadata import DMA_C_sensors, leak_2018_data, leak_2019_data
from wdn_ld.leak_detection.methods.rfloma.diagnostics import ConcurrentLeakDiagnostic
from wdn_ld.leak_detection.methods.sequential_fuzzy_leakage_identification.fuzzy_inference import init_fis_params
from multiprocessing import Pool

# ======================
# 1️⃣ 参数搜索空间定义
# ======================
param_bounds = {
    'leak_thresh': (0.1, 3.0),
    'th_diff1': (0.05, 1.0),
    'th_diff4': (0.01, 0.5),
    'th_diff7': (0.01, 0.5),
}
param_keys = list(param_bounds.keys())

# ======================
# 2️⃣ 创建遗传算法基础结构
# ======================
if 'FitnessMin' not in dir(creator):
    creator.create("FitnessMin", base.Fitness, weights=(-1.0,))
if 'Individual' not in dir(creator):
    creator.create("Individual", list, fitness=creator.FitnessMin)

toolbox = base.Toolbox()
# 为每个参数注册随机初始化函数
for key in param_keys:
    low, high = param_bounds[key]
    toolbox.register(f"attr_{key}", random.uniform, low, high)

# 个体与种群定义
toolbox.register(
    "individual", tools.initCycle, creator.Individual,
    tuple(getattr(toolbox, f"attr_{k}") for k in param_keys),
    n=1
)
toolbox.register("population", tools.initRepeat, list, toolbox.individual)
toolbox.register("mate", tools.cxBlend, alpha=0.4)
toolbox.register("mutate", tools.mutGaussian, mu=0, sigma=0.05, indpb=0.2)
toolbox.register("select", tools.selTournament, tournsize=3)

# ======================
# 3️⃣ 全局变量共享区（供多进程使用）
# ======================
global_fix_pressure_2018 = None
global_fix_pressure_2019 = None
global_select_sensors = None
global_year = None


def init_worker(fix_pressure_2018_, fix_pressure_2019_, select_sensors_):
    """子进程初始化函数：缓存大对象，避免重复pickle传输"""
    global global_fix_pressure_2018, global_fix_pressure_2019, global_select_sensors
    global_fix_pressure_2018 = fix_pressure_2018_
    global_fix_pressure_2019 = fix_pressure_2019_
    global_select_sensors = select_sensors_
    # global_year = year_


# ======================
# 4️⃣ 适应度函数（必须定义在顶层，支持pickle）
# ======================
def fitness_function(individual):
    """计算个体的适应度（目标函数：最小化 -S）"""
    dma = "C" if global_select_sensors == DMA_C_sensors else "AB"
    fis_params = init_fis_params(dma)
    fis_params.update(zip(param_keys, individual))
    try:
        detector_2018 = ConcurrentLeakDiagnostic(
            year=2018,
            select_sensors=global_select_sensors,
            fix_pressure=global_fix_pressure_2018,
            fis_params=fis_params,
            leak_data=leak_2018_data,
        )
        detector_2019 = ConcurrentLeakDiagnostic(
            year=2019,
            select_sensors=global_select_sensors,
            fix_pressure=global_fix_pressure_2019,
            fis_params=fis_params,
            leak_data=leak_2019_data,
        )
        detector_2018.detection()
        detector_2019.detection()
        S_2018 = float(detector_2018.result['S'])  # 经济指标
        S_2019 = float(detector_2019.result['S'])  # 经济指标
        S = (S_2018 + S_2019)
        # S = S_2019
        # 确保 S 是标量
        if hasattr(S, 'values'):  # 如果是 pandas Series/DataFrame
            S = float(S.values[0])
        else:
            S = float(S)
        return (S * -1,)  # DEAP 约定：元组形式返回
    except Exception as e:
        print(f"[Error in fitness] {e}")
        return (999999,)


# ======================
# 5️⃣ 遗传算法主流程
# ======================
def optimize_fis_params_ga(
    fix_pressure_2018, fix_pressure_2019, select_sensors,
    pop_size=10, n_gen=15, cx_prob=0.6, mut_prob=0.3,
    save_path=None
):
    """使用遗传算法优化模糊检测系统参数，并在每轮保存结果"""

    n_jobs = max(1, 10)
    print(f"启动 {n_jobs} 个并行进程")

    pool = multiprocessing.Pool(
        processes=n_jobs,
        initializer=init_worker,
        initargs=(fix_pressure_2018, fix_pressure_2019, select_sensors)
    )

    toolbox.register("evaluate", fitness_function)
    toolbox.register("map", pool.map)

    pop = toolbox.population(n=pop_size)
    hof = tools.HallOfFame(1)
    stats = tools.Statistics(lambda ind: ind.fitness.values)
    stats.register("avg", np.mean)
    stats.register("min", np.min)
    stats.register("max", np.max)

    results = []

    print(f"开始优化（遗传算法）：种群={pop_size}, 迭代={n_gen}")
    for gen in range(1, n_gen + 1):
        # 执行一代遗传操作
        offspring = algorithms.varAnd(pop, toolbox, cx_prob, mut_prob)

        invalid_ind = [ind for ind in offspring if not ind.fitness.valid]
        fitnesses = toolbox.map(toolbox.evaluate, invalid_ind)
        for ind, fit in zip(invalid_ind, fitnesses):
            ind.fitness.values = fit

        pop = toolbox.select(pop + offspring, pop_size)

        # record = stats.compile(pop)
        hof.update(pop)
        best_ind = hof[0]
        best_params = {k: v for k, v in zip(param_keys, best_ind)}
        best_S = -best_ind.fitness.values[0]

        # 保存当前代结果
        results.append({
            'generation': gen,
            **best_params,
            'best_S': best_S,
            # 'avg': record['avg'],
            # 'min': record['min'],
            # 'max': record['max']
        })
        pd.DataFrame(results).to_csv(save_path or output_directory(DETECTION, "parameter_optimization") / "ga_result.csv", index=False)
        print(f"第 {gen} 代完成，当前最优 S = {best_S:.4f}")

    pool.close()
    pool.join()

    print("\n最优参数:", best_params)
    print(f"最优经济指标 S = {best_S:.4f}")

    return best_params, best_S, results


# ======================
# 6️⃣ 粒子群优化算法（PSO）
# ======================
def optimize_fis_params_pso(
    fix_pressure, select_sensors, year,
    pop_size=20, n_gen=20, w=0.7, c1=1.5, c2=1.5,
    save_path=None
):
    """使用粒子群算法（PSO）优化模糊检测系统参数，并在每轮保存结果"""
    global global_fix_pressure, global_select_sensors, global_year
    global_fix_pressure = fix_pressure
    global_select_sensors = select_sensors
    global_year = year

    bounds = np.array([param_bounds[k] for k in param_keys])
    dim = len(param_keys)
    X = np.random.uniform(bounds[:, 0], bounds[:, 1], (pop_size, dim))  # 粒子位置
    V = np.zeros_like(X)  # 粒子速度

    n_jobs = max(1, 5)
    print(f"启动 {n_jobs} 个并行进程进行 PSO 优化")
    pool = Pool(processes=n_jobs, initializer=init_worker,
                initargs=(fix_pressure, select_sensors, year))

    fitness_values = pool.map(fitness_function, X)
    fitness_values = np.array([f[0] for f in fitness_values])

    P_best = X.copy()
    P_best_val = fitness_values.copy()
    G_best_idx = np.argmin(fitness_values)
    G_best = X[G_best_idx].copy()
    G_best_val = fitness_values[G_best_idx]

    results = []

    print(f"开始优化（PSO）：种群={pop_size}, 迭代={n_gen}")
    for g in range(1, n_gen + 1):
        r1, r2 = np.random.rand(pop_size, dim), np.random.rand(pop_size, dim)

        # 更新速度与位置
        V = w * V + c1 * r1 * (P_best - X) + c2 * r2 * (G_best - X)
        X = X + V

        # 边界约束
        for i in range(dim):
            X[:, i] = np.clip(X[:, i], bounds[i, 0], bounds[i, 1])

        # 计算新适应度
        fitness_values = pool.map(fitness_function, X)
        fitness_values = np.array([f[0] for f in fitness_values])

        # 更新个体最优与全局最优
        mask = fitness_values < P_best_val
        P_best[mask] = X[mask]
        P_best_val[mask] = fitness_values[mask]

        best_idx = np.argmin(fitness_values)
        if fitness_values[best_idx] < G_best_val:
            G_best_val = fitness_values[best_idx]
            G_best = X[best_idx].copy()

        best_params = {k: v for k, v in zip(param_keys, G_best)}
        best_S = -G_best_val

        results.append({
            'generation': g,
            **best_params,
            'best_S': best_S
        })
        pd.DataFrame(results).to_csv(save_path or output_directory(DETECTION, "parameter_optimization") / "pso_result.csv", index=False)
        print(f"第 {g} 代完成，当前最优 S = {best_S:.4f}")

    pool.close()
    pool.join()

    print("\nPSO 最优参数:", best_params)
    print(f"PSO 最优经济指标 S = {best_S:.4f}")

    return best_params, best_S, results


# ======================
# 7️⃣ 主程序入口
# ======================
if __name__ == "__main__":
    with open(prepared_input(pressure_filename("ideal", 2018, "corrected")), "rb") as f:
        fix_pressure_2018 = pickle.load(f)
    with open(prepared_input(pressure_filename("ideal", 2019, "corrected")), "rb") as f:
        fix_pressure_2019 = pickle.load(f)

    select_sensors = DMA_C_sensors


    # 启动优化
    best_params_ga, best_S_ga, log_ga = optimize_fis_params_ga(
        fix_pressure_2018, fix_pressure_2019, select_sensors,
        pop_size=10, n_gen=50, save_path=None
    )

    # best_params_pso, best_S_pso, log_pso = optimize_fis_params_pso(
    #     fix_pressure, select_sensors, year,
    #     pop_size=10, n_gen=10, save_path=None
    # )
