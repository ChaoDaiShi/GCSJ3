"""Reproduce matched classification and area sensitivity checks for the local batch."""

import hashlib
import json
from pathlib import Path

import geopandas as gpd
import joblib
import numpy as np
import pandas as pd
import rasterio
from sklearn.base import clone
from sklearn.metrics import f1_score

from rs_urban.spatial import transition_polygons

ROOT = Path(__file__).resolve().parents[1]
RUN_ID = 'xindu-manual-20261123'
OUT = ROOT / 'outputs/optimized_classification' / RUN_ID
REPORT = ROOT / 'reports/optimized_classification' / RUN_ID
YEARS = (1992, 2021)
CLASSES = [1, 2, 3, 4]


def scores(truth, prediction, group):
    # truth、prediction 和 group 逐像元对齐。OA 是像元正确率，group_equal_oa 先求组内正确率再对组等权。
    # f1 依 CLASSES 的固定顺序记录逐类结果。
    correct = pd.Series(truth == prediction)
    return {
        'oa': float(correct.mean()),
        'group_equal_oa': float(correct.groupby(group).mean().mean()),
        'f1': f1_score(truth, prediction, labels=CLASSES, average=None).tolist(),
    }


def paired_range(truth, first, second, group):
    # first 和 second 是同一批样本的两套预测。delta 为正确标志之差，取值为 -1、0、1。
    comparison = pd.DataFrame({'delta': (truth == second).astype(int) - (truth == first).astype(int),
                               'group': group})
    by_group = comparison.groupby('group')['delta'].agg(['sum', 'count']).to_numpy()
    # 把整组作为重抽样单位，按原组数有放回抽 3000 次。每次汇总正确数之差与像元数后求 OA 差。
    # 返回经验分布的 2.5% 和 97.5% 分位，仅描述这批留出组上的变化幅度。
    picks = np.random.default_rng(42).integers(0, len(by_group), (3000, len(by_group)))
    totals = by_group[picks].sum(axis=1)
    return np.quantile(totals[:, 0] / totals[:, 1], [0.025, 0.975]).tolist()


def audit_year(year):
    run = OUT / f'{year}/30m'
    hold = REPORT / f'{year}/30m/holdout/holdout_pixels.csv'
    samples = pd.read_csv(hold)
    train = pd.read_csv(run / 'train_objects.csv')
    objects = pd.read_csv(run / 'object_features.csv').set_index('segment_id')
    fitted = joblib.load(run / 'stacking/model.joblib')
    all_features = list(fitted.feature_names_in_)
    # 前 18 个特征包含原始波段、指数与纹理，末四个是地形水文协变量。
    spectral = all_features[:18]
    if all_features[18:] != ['elevation_m', 'slope_deg', 'twi', 'river_distance_m']:
        raise ValueError('原模型的四个静态特征与预设消融不一致')
    fold_table = pd.read_csv(run / 'stacking/folds.csv')
    # cv 中保存对象行下标。先核对训练表顺序，再检查内部训练/验证和外部留出是否按组隔离。
    if not np.array_equal(fold_table.segment_id, train.segment_id):
        raise ValueError('空间折与对象训练表顺序不一致')
    for training, validation in fitted.cv:
        if set(train.group_id.iloc[training]) & set(train.group_id.iloc[validation]):
            raise ValueError('分类消融要求空间折训练和验证组互斥')
    if set(train.group_id) & set(samples.group_id):
        raise ValueError('对象训练和留出集存在空间重叠')
    with rasterio.open(run / 'segments.tif') as ds:
        selected = objects.loc[ds.read(1)[samples.row, samples.col]]
    with rasterio.open(run / 'stacking/probabilities.tif') as ds:
        probability = ds.read()
    pre = probability[:, samples.row, samples.col].argmax(axis=0) + 1
    np.testing.assert_array_equal(pre, fitted.predict(selected[all_features]))
    with rasterio.open(run / f'final/lulc_{year}_30m.tif') as ds:
        final = ds.read(1)[samples.row, samples.col]
        transform, crs = ds.transform, ds.crs
    # 克隆保留基模型种类、超参数、随机种子与空间折。复用同一批超像素，只减少四个输入特征。
    without_terrain = clone(fitted)
    without_terrain.fit(train[spectral], train.class_id)
    ablated = without_terrain.predict(selected[spectral])
    truth, groups = samples.class_id.to_numpy(), samples.group_id.to_numpy()
    base = scores(truth, ablated, groups)
    full = scores(truth, pre, groups)
    revised = scores(truth, final, groups)
    mask = np.all(probability >= 0, axis=0)
    # 只在四个概率波段都有有效值的位置取最大概率类别，其余写 0，与最终图的无效编码一致。
    pre_map = np.where(mask, probability.argmax(axis=0) + 1, 0).astype(np.uint8)
    return {
        # 三套预测依次对应 18 维、22 维、22 维加 CRF。后两项用来隔离后处理的影响。
        # terrain_oa_delta 与两项重抽样区间均为 OA 差值，乘 100 后可用百分点表示。
        'year': year, 'groups': len(np.unique(groups)), 'pixels': len(truth),
        'holdout_csv_sha256': hashlib.sha256(hold.read_bytes()).hexdigest(),
        'stacking_18': base, 'stacking_22': full, 'stacking_22_crf': revised,
        'terrain_oa_delta': full['oa'] - base['oa'],
        'terrain_group_resample_range': paired_range(truth, ablated, pre, groups),
        'crf_group_resample_range': paired_range(truth, pre, final, groups),
    }, pre_map, transform, crs


def main():
    audits, maps = [], []
    for year in YEARS:
        print(f'{year}: 在原空间折和留出上重训 18 维对象模型', flush=True)
        item, pixels, transform, crs = audit_year(year)
        audits.append(item)
        maps.append(pixels)
        print(item, flush=True)
    district = gpd.read_file(ROOT / 'data/processed/boundaries/xindu_2021.gpkg',
                            layer='study_area').to_crs(crs).geometry.union_all()
    frame = transition_polygons(*maps, (maps[0] > 0) & (maps[1] > 0), transform, crs, district)
    sums = frame.groupby('change_id').area_km2.sum()
    original = json.loads((REPORT / 'change_analysis/district_comparison.json').read_text(encoding='utf-8'))
    # 以同一行政边界裁剪并核对共同有效面积，再报告 CRF 前后的净增面积差。
    final = original['new_candidate'][0]
    pre = {'comparable_area_km2': float(sums.sum()), 'added_km2': float(sums[2]),
           'lost_km2': float(sums[3]), 'net_km2': float(sums[2] - sums[3])}
    if abs(pre['comparable_area_km2'] - final['comparable_area_km2']) > 1e-5:
        raise ValueError('CRF 面积对照的共同有效面积不一致')
    target = REPORT / 'method-sensitivity-20261125.json'
    target.write_text(json.dumps({
        'classification': audits, 'area': {
            'pre_crf': pre, 'post_crf': final, 'prior_delivery': original['prior_delivery'][0],
            'net_crf_delta_km2': final['net_km2'] - pre['net_km2'],
        }, 'method': '固定对象、训练折、地块留出和模型参数，先比较 CRF 前 18/22 维，再比较 22 维 CRF 前后。'
        '按组有放回重抽样 3000 次的范围只描述这批留出集的敏感性。',
    }, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    print(target, pre, flush=True)


if __name__ == '__main__':
    main()
