from __future__ import print_function
import multiprocessing
from demandGenerator import genDem
import wntr
import numpy as np
import pickle
import os
import shutil
#import csv
import pandas
import time
#import sys

benchmark = os.getcwd()[:-17]+'Benchmarks\\'
#try:
#    os.makedirs(benchmark)
#except:
#    pass 

# demand-driven (DD) or pressure dependent demand (PDD) 
Mode_Simulation = 'PDD'#'PDD'

# Leak types
leak_time_profile = ["abrupt", "incipient"]
sim_step_minutes = 30

# Set duration in hours
durationHours = 24*365 # One Year
timeStamp = pandas.date_range("2017-01-01 00:00", "2017-12-31 23:55", freq=str(sim_step_minutes)+"min")

#timeStamp = pandas.date_range("2017-12-01 00:00", "2017-12-30 23:55", freq="24h")
#timeStamp = pandas.date_range("00:00", "23:55", freq="5min")
#timeStamp = pandas.date_range("2017-12-30 00:00", "2017-12-31 23:55", freq="24h")

labelScenarios = []
uncertainty_Topology = 'NO'
INP = "Hanoi_CMH"
  

# RUN SCENARIOS
def runScenarios(scNum):
    qunc = np.arange(0, 0.25, 0.05)

    print(["Run input file: ", INP])
    inp_file = 'networks/' + INP + '.inp'
    print("Scenarios: " + str(scNum))

    wn = wntr.network.WaterNetworkModel(inp_file)
    inp = os.path.basename(wn.name)[0:-4]
    netName = os.path.join(benchmark, inp)

    # Create folder with network name
    if scNum == 1:
        if os.path.exists(netName):
            shutil.rmtree(netName)
        os.makedirs(netName)
        shutil.copyfile(inp_file, os.path.join(netName, os.path.basename(wn.name)))

    # Set time parameters
    wn.options.time.duration = durationHours * 3600
    wn.options.time.hydraulic_timestep = 60 * sim_step_minutes
    wn.options.time.quality_timestep = 0
    wn.options.time.report_timestep = 60 * sim_step_minutes
    wn.options.time.pattern_timestep = 60 * sim_step_minutes

    results = {}

    # Save wn object
    with open('wn.pickle', 'wb') as f:
        pickle.dump(wn, f)

    # Create scenario folder
    labels = np.zeros(len(timeStamp))
    Sc = os.path.join(netName, 'Scenario-' + str(scNum))
    if os.path.exists(Sc):
        shutil.rmtree(Sc)
    os.makedirs(Sc)

    # Set base demands
    wn._patterns = {}
    tempbase_demand = wn.query_node_attribute('base_demand').values
    tmp = tempbase_demand * np.random.choice(qunc)
    ql = tempbase_demand - tmp
    qu = tempbase_demand + tmp
    qext_mtempbase_demand = ql + np.random.rand(len(tempbase_demand)) * (qu - ql)

    # 给节点设置随机需求模式
    for w, junction in enumerate(wn.junction_name_list):
        wn.get_node(junction).demand_timeseries_list[0].base_value = qext_mtempbase_demand[w]
        pattern_name = 'P_' + junction
        patts = genDem()
        wn.add_pattern(pattern_name, patts)
        wn.get_node(junction).demand_timeseries_list[0].pattern_name = pattern_name

    # 设置管道不确定性参数
    tempLengths = wn.query_link_attribute('length').values
    unc_Length = np.random.choice(qunc)
    ql = tempLengths * (1 - unc_Length)
    qu = tempLengths * (1 + unc_Length)
    lengths = ql + np.random.rand(len(tempLengths)) * (qu - ql)

    tempDiameters = wn.query_link_attribute('diameter').values
    unc_Diameter = np.random.choice(qunc)
    ql = tempDiameters * (1 - unc_Diameter)
    qu = tempDiameters * (1 + unc_Diameter)
    diameters = ql + np.random.rand(len(tempDiameters)) * (qu - ql)

    tempRoughness = wn.query_link_attribute('roughness').values
    unc_Roughness = np.random.choice(qunc)
    ql = tempRoughness * (1 - unc_Roughness)
    qu = tempRoughness * (1 + unc_Roughness)
    roughness = ql + np.random.rand(len(tempRoughness)) * (qu - ql)

    # 更新管道属性
    for w, link_name in enumerate(wn.link_name_list):
        wn.get_link(link_name).length = lengths[w]
        wn.get_link(link_name).diameter = diameters[w]
        wn.get_link(link_name).roughness = roughness[w]

    # Generate leaks
    LEAK_LIST_TANK_JUNCTIONS = wn.junction_name_list + wn.tank_name_list
    nmLeaksNode = int(round(np.random.uniform(0, 2)))

    leak_node = {}
    leak_diameter = {}
    leak_area = {}
    leak_type = {}
    time_of_failure = {}
    end_of_failure = {}
    leakStarts = {}
    leakEnds = {}
    leak_peak_time = {}

    for leak_i in range(nmLeaksNode):
        i = int(round(np.random.uniform(0, len(LEAK_LIST_TANK_JUNCTIONS) - 1)))
        leak_node[leak_i] = wn.get_node(LEAK_LIST_TANK_JUNCTIONS[i])
        time_of_failure[leak_i] = int(np.round(np.random.uniform(1, len(timeStamp))))
        end_of_failure[leak_i] = int(np.round(np.random.uniform(time_of_failure[leak_i], len(timeStamp))))
        labels[time_of_failure[leak_i]:end_of_failure[leak_i]] = 1
        leak_type[leak_i] = np.random.choice(leak_time_profile)

        if leak_type[leak_i] == 'incipient':
            maxHole = np.random.uniform(0.02, 0.2)
            ST = time_of_failure[leak_i]
            ET = end_of_failure[leak_i]
            MT = int(np.round(np.random.uniform(ST + 1, ET)))
            increment = maxHole / (MT - ST)
            leak_steps = np.arange(0, maxHole, increment)
            for leak_step, step_val in enumerate(leak_steps):
                leak_diameter[leak_step] = step_val
                leak_area[leak_step] = 3.14159 * (step_val / 2) ** 2
                leak_node[leak_step].add_leak(wn=wn,
                    area=leak_area[leak_step],
                    start_time=(ST + leak_step) * sim_step_minutes * 60,
                    end_time=(ST + leak_step + 1) * sim_step_minutes * 60
                )
        else:
            ST = time_of_failure[leak_i]
            ET = end_of_failure[leak_i]
            leak_diameter[leak_i] = np.random.uniform(0.02, 0.2)
            leak_area[leak_i] = 3.14159 * (leak_diameter[leak_i] / 2) ** 2
            leak_node[leak_i].add_leak(
                wn,
                area=leak_area[leak_i],
                start_time=ST * sim_step_minutes * 60,
                end_time=ET * sim_step_minutes * 60
            )

    # Save inp and run simulation
    wn.write_inpfile(os.path.join(Sc, inp + '_Scenario-' + str(scNum) + '.inp'))
    sim = wntr.sim.WNTRSimulator(wn, mode=Mode_Simulation)
    results = sim.run_sim()

    if not all(results.node['pressure', :, :] > 0):
        print("Negative pressures, scenario skipped")
        return -1

    # Save results
    def createFolder(path):
        if os.path.exists(path):
            shutil.rmtree(path)
        os.makedirs(path)

    if results:
        pressures_Folder = os.path.join(Sc, 'Pressures')
        dem_Folder = os.path.join(Sc, 'Demands')
        flows_Folder = os.path.join(Sc, 'Flows')
        leaks_Folder = os.path.join(Sc, 'Leaks')
        for folder in [pressures_Folder, dem_Folder, flows_Folder, leaks_Folder]:
            createFolder(folder)

        # Node results
        for j, node_name in enumerate(wn.node_name_list):
            pres = results.node['pressure', :, node_name][0:-1]
            pres = [round(p, 3) for p in pres]
            df_pres = pandas.DataFrame({'Value': pres}, index=timeStamp)
            df_pres.to_csv(os.path.join(pressures_Folder, 'Node_' + str(node_name) + '.csv'))

            dem = results.node['demand', :, node_name][0:-1]
            dem = [round(d * 3600, 3) for d in dem]
            df_dem = pandas.DataFrame({'Value': dem}, index=timeStamp)
            df_dem.to_csv(os.path.join(dem_Folder, 'Node_' + str(node_name) + '.csv'))

        # Link flows
        for j, link_name in enumerate(wn.link_name_list):
            flows = results.link['flowrate', :, link_name][0:-1]
            flows = [round(f * 3600, 3) for f in flows]
            df_flows = pandas.DataFrame({'Value': flows}, index=timeStamp)
            df_flows.to_csv(os.path.join(flows_Folder, 'Link_' + str(link_name) + '.csv'))

    return 1


if __name__ == '__main__':

    t = time.time()
    
    NumScenarios = 1
    scArray = range(1, NumScenarios+1)
    
    # numCores = multiprocessing.cpu_count()
    # p = multiprocessing.Pool(4)
    # p.map(runScenarios, range(1,NumScenarios))
    # p.close()
    # p.join()
    runScenarios(1)

    labelScenarios = []
    for i in scArray:
        if len(os.listdir(benchmark + INP +'\\Scenario-'+str(i)+'\\Leaks')):
            labelScenarios.append(1.0)
        else:
            labelScenarios.append(0.0)

    flabels2 = pandas.DataFrame(labelScenarios)
    flabels2['Scenario'] = scArray
    flabels2 = flabels2.set_index(['Scenario'])
    flabels2.columns.values[0]='Label'
    flabels2.to_csv(benchmark+ INP+'\Labels.csv')
    del flabels2, labelScenarios
    
    #scNum = 1
    #NumScenarios = 12
    #while scNum < NumScenarios+1:
    #    if runScenarios(scNum) ==1:
    #        scNum = scNum + 1
    #    else:
    #        print ('scenario warnings patts')
   
    print('Total Elapsed time is '+str(time.time() - t) + ' seconds.')

