"""Prepare a fixed experimental holdout from the delivered manual polygons."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import geopandas as gpd
import numpy as np
import pandas as pd
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
import shapely

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from rs_urban.config import load_context


def prepare(ctx, run_id):
    # ctx 提供数据与报告根目录，run_id 用于保存本次实验冻结的划分。
    years = (1992, 2021)
    paths = {year: ctx.data / 'samples' / 'optimized_classification' / str(year) / 'labels.gpkg'
             for year in years}
    for path in paths.values():
        if path.exists():
            raise FileExistsError(path)
    frames = []
    excluded = []
    clipped = []
    for year in years:
        path = ctx.data / 'samples' / str(year) / 'labels.gpkg'
        frame = gpd.read_file(path, layer='labels').to_crs(32648)
        # 投影到米制坐标系后，以平方米登记不同类别 ROI 之间需要从双方剔除的重叠面积。
        # original 保留同一期处理前的几何，所有相交计算都基于它，避免处理顺序影响结果。
        excluded.extend(frame.loc[~frame.is_valid, 'sample_id'].tolist())
        frame = frame[frame.is_valid & ~frame.is_empty].copy().reset_index(drop=True)
        original = frame.geometry.to_numpy().copy()
        tree = shapely.STRtree(original)
        for i, geom in enumerate(original):
            conflicting = [j for j in tree.query(geom, predicate='intersects')
                           if frame.at[j, 'class_id'] != frame.at[i, 'class_id']]
            overlap = [geom.intersection(original[j]) for j in conflicting]
            overlap = [part for part in overlap if part.area > 0]
            if overlap:
                frame.at[i, 'geometry'] = geom.difference(shapely.union_all(overlap))
                clipped.append({'roi': frame.at[i, 'sample_id'],
                                'excluded_area_m2': geom.area - frame.at[i, 'geometry'].area})
        if frame.is_empty.any() or not frame.is_valid.all():
            raise ValueError(f'Overlap exclusion left an invalid or empty ROI in {year}')
        frame['source_group_id'] = frame['group_id']  # 交付时原有的分组编号，用于追溯。
        frame['roi_id'] = frame['sample_id']  # 人工标注多边形的标识。
        frame['source_id'] = f'delivered-manual-{year}'  # 该期人工标注的来源标识。
        frames.append(frame)

    combined = gpd.GeoDataFrame(pd.concat(frames, ignore_index=True), crs=32648)
    shapes = combined.geometry.to_numpy()
    # 两期 ROI 一起建图，相距不超过 30 米就连边。通过多个邻近 ROI 间接相连也归入同一空间组。
    left, right = shapely.STRtree(shapes).query(shapes, predicate='dwithin', distance=30)
    adjacency = coo_matrix((np.ones(len(left)), (left, right)), shape=(len(shapes), len(shapes)))
    _, labels = connected_components(adjacency.tocsr(), directed=False)
    combined['group_id'] = [f'global_{label:03d}' for label in labels]
    group_names = sorted(combined.group_id.unique())
    holdout_constraints = []
    target = []
    for year in years:
        for code in (1, 2, 3, 4):
            # 每一行约束对应一年一类，标记该层涉及哪些空间组，并定下约 30%、至少 2 组的目标。
            observed = set(combined.loc[(combined.year == year) & (combined.class_id == code), 'group_id'])
            holdout_constraints.append([name in observed for name in group_names])
            target.append(max(2, round(0.30 * len(observed))))
    # 每个空间组对应一个二元变量。取 1 时整组留出，取 0 时整组训练。
    # 只依据组间邻近关系和年×类的覆盖选定划分，随机种子决定多个可行方案中的选择。
    rng = np.random.default_rng(42)
    chosen = milp(rng.random(len(group_names)), integrality=np.ones(len(group_names)),
                  bounds=Bounds(0, 1), constraints=LinearConstraint(holdout_constraints, target, target))
    if not chosen.success:
        raise ValueError(chosen.message)
    groups = {name: 'holdout' if value > 0.5 else 'train' for name, value in zip(group_names, chosen.x)}
    combined['split'] = combined['group_id'].map(groups)
    if not np.array_equal(combined.iloc[left].split.to_numpy(), combined.iloc[right].split.to_numpy()):
        raise ValueError('Neighbouring ROIs entered different splits')

    out = ctx.reports / 'optimized_classification' / run_id / 'samples'
    out.mkdir(parents=True, exist_ok=True)
    split_path = out / 'split.json'
    split_path.write_text(json.dumps({
        # groups 是组号到用途的映射，geometry_group_radius_m 是空间分组半径。
        # per_year_class_holdout_groups 依年、依类别记录每个分层预定留出的组数。
        'sample_version': 'delivery-manual-20261123', 'split_id': 'cross-year-30m-spatial-20261123',
        'seed': 42, 'groups': groups, 'geometry_group_radius_m': 30,
        'invalid_roi_excluded': excluded, 'ambiguous_overlap_removed': clipped,
        'per_year_class_holdout_groups': target,
    }, ensure_ascii=False, indent=2), encoding='utf-8')
    for year, path in paths.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        combined[combined.year == year].to_file(path, layer='labels', driver='GPKG')
    print(split_path)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-id', required=True)
    parser.add_argument('--config', type=Path, required=True)
    args = parser.parse_args()
    prepare(load_context(args.config, Path('.env')), args.run_id)
