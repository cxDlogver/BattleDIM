"""Extract reference coordinates from a hydraulic model."""

import pandas as pd


def get_coordinate(wn, pipe_name_list=None):
    """获取指定管道的坐标（取中点）"""
    if pipe_name_list is None:
        pipe_name_list = wn.pipe_name_list
    coords = pd.DataFrame(index=pipe_name_list, columns=['x', 'y'], dtype=float)
    for name in pipe_name_list:
        link = wn.get_link(name)
        start_node = wn.get_node(link.start_node)
        end_node = wn.get_node(link.end_node)
        coords.loc[name, 'x'] = (start_node.coordinates[0] + end_node.coordinates[0]) / 2
        coords.loc[name, 'y'] = (start_node.coordinates[1] + end_node.coordinates[1]) / 2
    return coords


def get_coordinate_node(wn, node_name_list=None):
    """获取指定节点的坐标"""
    if node_name_list is None:
        node_name_list = wn.node_name_list
    coords = pd.DataFrame(index=node_name_list, columns=['x', 'y'], dtype=float)
    for name in node_name_list:
        node = wn.get_node(name)
        coords.loc[name, 'x'] = node.coordinates[0]
        coords.loc[name, 'y'] = node.coordinates[1]
    return coords
