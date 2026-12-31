"""从原始人工地块生成供多模型共享的空间分组副本。"""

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

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'src'))
from rs_urban.config import load_context


def prepare(ctx, run_id):
    """在副本中剔除无效几何和异类重叠，关联跨年的相邻地块并保存训练与留出归属。"""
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
        excluded.extend(frame.loc[~frame.is_valid, 'sample_id'].tolist())
        frame = frame[frame.is_valid & ~frame.is_empty].copy().reset_index(drop=True)
        original = frame.geometry.to_numpy().copy()
        # 始终用处理前的几何计算交叠，避免前一个地块的裁剪改变后续冲突范围。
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
        frame['source_group_id'] = frame['group_id']
        frame['roi_id'] = frame['sample_id']
        frame['source_id'] = f'delivered-manual-{year}'
        frames.append(frame)

    combined = gpd.GeoDataFrame(pd.concat(frames, ignore_index=True), crs=32648)
    shapes = combined.geometry.to_numpy()
    left, right = shapely.STRtree(shapes).query(shapes, predicate='dwithin', distance=30)
    adjacency = coo_matrix((np.ones(len(left)), (left, right)), shape=(len(shapes), len(shapes)))
    _, labels = connected_components(adjacency.tocsr(), directed=False)
    combined['group_id'] = [f'global_{label:03d}' for label in labels]
    group_names = sorted(combined.group_id.unique())
    holdout_constraints = []
    target = []
    for year in years:
        for code in (1, 2, 3, 4):
            observed = set(combined.loc[(combined.year == year) & (combined.class_id == code), 'group_id'])
            holdout_constraints.append([name in observed for name in group_names])
            target.append(max(2, round(0.30 * len(observed))))
    rng = np.random.default_rng(42)
    chosen = milp(rng.random(len(group_names)), integrality=np.ones(len(group_names)),
                  bounds=Bounds(0, 1), constraints=LinearConstraint(holdout_constraints, target, target))
    if not chosen.success:
        raise ValueError(chosen.message)
    # 同一组只获得一种归属，跨年对应地块不会一侧训练、一侧验证。
    groups = {name: 'holdout' if value > 0.5 else 'train' for name, value in zip(group_names, chosen.x)}
    combined['split'] = combined['group_id'].map(groups)
    if not np.array_equal(combined.iloc[left].split.to_numpy(), combined.iloc[right].split.to_numpy()):
        raise ValueError('Neighbouring ROIs entered different splits')

    out = ctx.reports / 'optimized_classification' / run_id / 'samples'
    out.mkdir(parents=True, exist_ok=True)
    split_path = out / 'split.json'
    split_path.write_text(json.dumps({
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
